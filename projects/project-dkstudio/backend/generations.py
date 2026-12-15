"""Durable, single-consumer film jobs. No open transaction during model calls."""
import hashlib
import json
import logging
import math
import os
import threading
import time
from contextlib import asynccontextmanager

import psycopg
from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb

import engine
from database import connect
from filmmaker import complete_plan
from films import Request, Create, inputs, insert_film, require

router = APIRouter(prefix="/api/generations", tags=["Regieaufträge"])
log = logging.getLogger(__name__)
FIELDS = """id,project,state,phase,completed,total,film_id,error,calls,measured,input_tokens,
           output_tokens,model,created_at,updated_at,request->>'title' AS title,
           CASE WHEN measured=calls THEN cost_usd END AS cost_usd,
           round(elapsed+coalesce(extract(epoch from (now()-started_at)),0)) AS seconds"""
FINISH = """elapsed=elapsed+coalesce(extract(epoch from (now()-started_at)),0),
            started_at=NULL, updated_at=now()"""


@router.get("")
def latest(project: int):
    with connect() as db:
        return db.execute(f"SELECT {FIELDS} FROM film_jobs WHERE project=%s ORDER BY id DESC LIMIT 1",
                          (project,)).fetchone()


@router.get("/{job}")
def status(job: int):
    with connect() as db:
        return require(db.execute(f"SELECT {FIELDS} FROM film_jobs WHERE id=%s", (job,)).fetchone())


def check_ai():
    if not engine.available():
        raise HTTPException(503, "KI nicht eingerichtet. DKHub-Konfiguration prüfen.")


@router.post("", status_code=202)
def start(data: Request):
    check_ai()
    project = data.projects[0]
    with connect() as db:
        for i in sorted(set(data.projects)):
            require(db.execute("SELECT id FROM ideas WHERE id=%s FOR SHARE", (i,)).fetchone())
        row = db.execute(f"""INSERT INTO film_jobs(project,request) VALUES (%s,%s)
                             ON CONFLICT DO NOTHING RETURNING {FIELDS}""",
                         (project, Jsonb(data.model_dump()))).fetchone()
        if not row:
            raise HTTPException(409, "Für diese Idee läuft bereits eine Generierung.")
        return row


@router.post("/{job}/resume", status_code=202)
def resume(job: int):
    check_ai()
    try:
        with connect() as db:
            row = db.execute(f"""UPDATE film_jobs SET state='queued',error=NULL,updated_at=now()
                                 WHERE id=%s AND state='failed' RETURNING {FIELDS}""",(job,)).fetchone()
            if row:
                return row
    except psycopg.errors.UniqueViolation:
        pass
    raise HTTPException(409, "Auftrag läuft bereits oder ist abgeschlossen.")


def budget_for(phase, model):
    key = "DKSTUDIO_TOKENS_" + phase.split("_")[0].upper()
    try:
        return max(512, min(32000, int(os.getenv(key, model.output_budget))))
    except ValueError:
        return model.output_budget


def estimate(usage):
    try:
        rates = [float(os.environ["DKSTUDIO_USD_PER_MILLION_"+k]) for k in ("INPUT","OUTPUT")]
        if all(math.isfinite(x) and x >= 0 for x in rates):
            return (rates[0]*usage["input_tokens"] + rates[1]*usage["output_tokens"])/1_000_000
    except (ValueError, KeyError):
        pass
    return None


class Runner:
    def __init__(self, db, job):
        self.db = db
        self.id = job["id"]
        self.checkpoints = job["checkpoints"]
        self.current = None
        self.last = None
        self.feedback = {}

    def update(self, clause, *params):
        self.db.execute("UPDATE film_jobs SET updated_at=now(),"+clause+" WHERE id=%s", (*params,self.id))

    def progress(self, phase, completed=0, total=0):
        self.current = phase
        self.update("phase=%s,completed=%s,total=%s",phase,completed,total)

    def meter(self, model, usage):
        if usage is None:
            self.update("calls=calls+1,model=%s",model)
        elif all(isinstance(usage.get(k),int) for k in ("input_tokens","output_tokens")):
            self.update("""measured=measured+1,input_tokens=input_tokens+%s,output_tokens=output_tokens+%s,
                         cost_usd=coalesce(cost_usd,0)+%s""",usage["input_tokens"],usage["output_tokens"],estimate(usage))

    def checkpoint(self, key, value):
        self.checkpoints[key] = value
        self.update("checkpoints=checkpoints || %s",Jsonb({key:value}))

    def call(self, key, prompt, context, model):
        digest = hashlib.sha256(json.dumps([prompt,context],ensure_ascii=False,sort_keys=True).encode()).hexdigest()
        self.last = key
        saved = self.checkpoints.get(key)
        if saved and saved["hash"] == digest:
            return model.model_validate(saved["result"])
        if key in self.feedback:
            prompt += "\nKorrigiere im neuen Durchgang diesen Prüfhinweis: "+self.feedback[key]
        for attempt in range(2):
            try:
                result = engine.complete(prompt,context,model,meter=self.meter,budget=budget_for(key,model))
                self.checkpoint(key,dict(hash=digest,result=result.model_dump()))
                return result
            except HTTPException as error:
                if attempt or error.status_code not in (429,502,504) or "Tokenbudget" in error.detail:
                    raise
                time.sleep(2 if error.status_code != 429 else 5)
                prompt += "\nAntworte kurz und vollständig in den verlangten Feldlängen."

    def generate(self, data):
        self.progress("analysis")
        contexts = []
        with self.db.transaction():
            sources,revisions = inputs(self.db,data.projects,data.brief,contexts)
        for attempt in range(2):
            try:
                board, analysis = complete_plan(data.title,data.target,sources,contexts,data.brief,
                                                call=self.call,progress=self.progress)
                break
            except HTTPException as exc:
                if not str(exc.detail).startswith("KI-Plan unvollständig.") or not self.last:
                    raise
                # Only discard the invalid model output. Unchanged earlier phases are reused.
                self.checkpoint(self.last,None)
                if attempt:
                    raise
                self.feedback[self.last] = exc.detail
        self.progress("saving")
        payload = Create(board=board,analysis=analysis,revisions=revisions,projects=data.projects,brief=data.brief,ai=True)
        with self.db.transaction():
            if inputs(self.db,data.projects,data.brief)[1] != revisions:
                raise HTTPException(409,"Projekt während der Planung geändert. Mit aktuellem Stand fortsetzen.")
            film = insert_film(self.db,payload,sources,revisions)
            self.db.execute(f"""UPDATE film_jobs SET state='done',phase='done',film_id=%s,
                                checkpoints='{{}}', {FINISH} WHERE id=%s""",(film,self.id))


def process_one():
    with connect() as db:
        db.autocommit = True
        # Session lock is released on disconnect, including a container restart.
        if not db.execute("SELECT pg_try_advisory_lock(10430732,hashtext(current_schema())) AS acquired").fetchone()["acquired"]:
            return False
        job = db.execute("""SELECT id,request,checkpoints FROM film_jobs WHERE state IN ('queued','running')
                            ORDER BY id LIMIT 1""").fetchone()
        if not job or not engine.available():
            return False
        db.execute("""UPDATE film_jobs SET state='running',started_at=coalesce(started_at,now()),
                      updated_at=now() WHERE id=%s""",(job["id"],))
        try:
            Runner(db,job).generate(Request.model_validate(job["request"]))
        except Exception as exc:
            detail = exc.detail if isinstance(exc,HTTPException) else "Generierung unterbrochen. Bitte fortsetzen."
            if not isinstance(exc,HTTPException):
                log.error("Film job %s failed (%s)",job["id"],type(exc).__name__)
            db.execute(f"UPDATE film_jobs SET state='failed',error=%s,{FINISH} WHERE id=%s",(detail,job["id"]))
        return True


def worker(stop):
    while not stop.is_set():
        try:
            if process_one():
                continue
        except Exception as exc:
            log.error("Film worker unavailable (%s)",type(exc).__name__)
        stop.wait(2)


@asynccontextmanager
async def lifespan(app):
    stop = threading.Event()
    thread = threading.Thread(target=worker,args=(stop,),daemon=True,name="film-jobs")
    if os.getenv("DKSTUDIO_WORKER","1") != "0":
        thread.start()
    try:
        yield
    finally:
        stop.set()
        if thread.is_alive():
            thread.join(timeout=2)
