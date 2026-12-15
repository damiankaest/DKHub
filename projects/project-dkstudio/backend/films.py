"""Film aggregate. Only explicit, revision-checked edits may replace its ordering."""
import re
from typing import Literal

from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb
from pydantic import Field

import engine
from filmmaker import complete_plan, decision_for, project_context
from database import connect
from director import (BOUNDARY, Analysis, Board, Identity, Label, Structured, analyze,
                      build, personalize, quests, schedule, shot, time_state)
from workshop import context_for, load

router = APIRouter(prefix="/api/films", tags=["DKRegisseur"])


class Request(Structured):
    projects: list[Identity] = Field(min_length=1, max_length=50)
    title: Label
    target: int | None = Field(default=None, ge=1, le=86400)
    ai: bool = False
    brief: str = Field(default="", max_length=6000)


def segments(text):
    for part in re.split(r"[\n;]+|(?<=[.!?])\s+|,\s+(?=(?:dann|danach|anschließend|zuletzt|später|aber|als nächstes)\b)", text, flags=re.I):
        if part.count(",") >= 3 and time_state(part) == "unclear":
            yield from re.split(r",\s+|\s+und\s+", part)
        else:
            yield part


def inputs(db, ids, brief="", contexts=None):
    works = {i: load(db, i) for i in sorted(set(ids))}
    sources = []
    for i in dict.fromkeys(ids):
        work = works[i]
        if contexts is not None:
            contexts.append(project_context(work))
        texts = [work.idea.description]
        texts.extend(f"{e.section} {e.body}".strip() for e in work.entries if e.confirmed and e.body)
        for d in context_for(work)["decisions"]:
            texts.extend([d["text"], *(o["title"] + " " + o["description"] for o in d["selected"])])
        for text in texts:
            for segment in segments(text):
                prefix = "" if segment.strip() == work.idea.title else work.idea.title + " · "
                if segment.strip():
                    sources.append(prefix + segment.strip())
    sources.extend(line.strip() for line in segments(brief) if line.strip())
    if not sources:
        sources = [w.idea.title for w in works.values()]
    return list(dict.fromkeys(sources)), [works[i].revision for i in ids]


@router.post("/preview")
def preview(request: Request):
    contexts = []
    with connect() as db:
        sources, revisions = inputs(db, request.projects, request.brief, contexts)
    if request.ai:
        board, analysis = complete_plan(request.title, request.target, sources, contexts, request.brief)
        decision = decision_for(board, analysis)
    else:
        analysis = analyze(sources, False)
        board, decision = build(request.title, sources, analysis, request.target)
    return dict(board=board, timing=schedule(board), decision=decision, projects=request.projects,
                revisions=revisions, analysis=analysis, sources=sources, ai=request.ai, brief=request.brief)


@router.get("")
def library(project: int):
    with connect() as db:
        return db.execute("""SELECT f.* FROM films f JOIN film_projects p ON p.film_id=f.id
                             WHERE idea_id=%s ORDER BY id DESC""", (project,)).fetchall()


def require(row):
    if not row:
        raise HTTPException(404, "Eintrag nicht gefunden.")
    return row


def rows(db, film):
    acts = db.execute("SELECT id,title,purpose FROM film_acts WHERE film_id=%s ORDER BY position", (film,)).fetchall()
    scenes = db.execute("SELECT id,act_id,title FROM film_scenes WHERE act_id=ANY(%s) ORDER BY position",
                        ([a["id"] for a in acts],)).fetchall()
    shots = db.execute("SELECT * FROM film_quests WHERE scene_id=ANY(%s) ORDER BY position",
                       ([s["id"] for s in scenes],)).fetchall()
    return acts, scenes, shots


def tree(db, film):
    acts, scenes, shots = rows(db, film)
    parents = {a["id"]: dict(a, scenes=[]) for a in acts}
    children = {}
    for s in scenes:
        item = children[s["id"]] = dict(id=s["id"], title=s["title"], quests=[])
        parents[s["act_id"]]["scenes"].append(item)
    for q in shots:
        q.pop("position")
        children[q.pop("scene_id")]["quests"].append(q)
    return list(parents.values())


@router.get("/{film:int}")
def read(film: int):
    with connect() as db:
        info = require(db.execute("SELECT title,target,revision FROM films WHERE id=%s FOR SHARE", (film,)).fetchone())
        board = Board(**info, acts=tree(db, film))
        run = db.execute("SELECT analysis,decision FROM film_runs WHERE film_id=%s ORDER BY id DESC LIMIT 1",
                         (film,)).fetchone()
        projects = db.execute("SELECT idea_id FROM film_projects WHERE film_id=%s ORDER BY position", (film,))
        ids = [r["idea_id"] for r in projects]
        pictures = db.execute("""SELECT id,idea_id,section,left(body,60) AS caption FROM idea_entries
                                WHERE confirmed AND picture IS NOT NULL AND idea_id=ANY(%s) ORDER BY id""",
                              (ids,)).fetchall()
        return dict(id=film, board=board, timing=schedule(board), projects=ids, pictures=pictures, **run)


LEVELS = [("film_acts", "film_id", "scenes"), ("film_scenes", "act_id", "quests"),
          ("film_quests", "scene_id", None)]


def persist(db, film, board, removed):
    # Table/column names come exclusively from LEVELS and the fixed Pydantic models.
    remaining = [{r["id"] for r in group} for group in rows(db, film)]

    def save(level, parent, items):
        table, fk, children = LEVELS[level]
        for position, item in enumerate(items):
            data = item.model_dump(exclude={"id", children})
            data.update({fk: parent, "position": position})
            if "guidance" in data:
                data["guidance"] = Jsonb(data["guidance"])
            if item.id is None:
                columns = ",".join(data)
                params = ",".join(["%s"] * len(data))
                key = db.execute(f"INSERT INTO {table} ({columns}) VALUES ({params}) RETURNING id",
                                 tuple(data.values())).fetchone()["id"]
            else:
                key = item.id
                if key not in remaining[level]:
                    raise HTTPException(409, "Fremder oder doppelter Eintrag.")
                remaining[level].remove(key)
                fields = ",".join(f"{name}=%s" for name in data)
                db.execute(f"UPDATE {table} SET {fields} WHERE id=%s", (*data.values(), key))
            if children:
                save(level+1, key, getattr(item, children))

    save(0, film, board.acts)
    if set(removed) != remaining[2]:
        raise HTTPException(409, "Entfernen der Quests bitte ausdrücklich bestätigen.")
    for (table, _, _), keys in zip(LEVELS, remaining):
        if keys:
            db.execute(f"DELETE FROM {table} WHERE id=ANY(%s)", (list(keys),))


class Create(Structured):
    brief: str = Field(default="", max_length=6000)
    projects: list[Identity] = Field(min_length=1, max_length=50)
    revisions: list[int]
    analysis: Analysis
    ai: bool
    board: Board


@router.post("", status_code=201)
def create(data: Create):
    with connect() as db:
        sources, revisions = inputs(db, data.projects, data.brief)
        if revisions != data.revisions or sorted(f.source for f in data.analysis.findings) != list(range(len(sources))):
            raise HTTPException(409, "Projekt geändert. Bitte neu planen.")
        film = insert_film(db, data, sources, revisions)
    return read(film)


def insert_film(db, data, sources, revisions):
    b = data.board
    if data.ai:
        decision = decision_for(b, data.analysis)
    else:
        _, decision = build(b.title, sources, data.analysis, b.target)
    film = db.execute("INSERT INTO films(title,target) VALUES (%s,%s) RETURNING id",
                      (b.title, b.target)).fetchone()["id"]
    for pos, idea in enumerate(dict.fromkeys(data.projects)):
        db.execute("INSERT INTO film_projects VALUES (%s,%s,%s)", (film, idea, pos))
    report = dict(**data.analysis.model_dump(), sources=sources, revisions=revisions, ai=data.ai, brief=data.brief)
    db.execute("INSERT INTO film_runs(film_id,analysis,decision) VALUES (%s,%s,%s)",
               (film, Jsonb(report), Jsonb(decision)))
    persist(db, film, b, [])
    return film


class Edit(Structured):
    board: Board
    removed: list[Identity] = []


class Membership(Structured):
    revision: int
    projects: list[Identity] = Field(min_length=1, max_length=50)


@router.put("/{film:int}/projects")
def membership(film: int, data: Membership):
    ids = list(dict.fromkeys(data.projects))
    with connect() as db:
        found = db.execute("SELECT id FROM ideas WHERE id=ANY(%s) ORDER BY id FOR SHARE", (ids,)).fetchall()
        if len(found) != len(ids):
            raise HTTPException(404, "Projekt nicht gefunden.")
        if not db.execute("UPDATE films SET revision=revision+1 WHERE id=%s AND revision=%s RETURNING id",
                          (film, data.revision)).fetchone():
            raise HTTPException(409, "Film wurde geändert. Bitte neu öffnen.")
        db.execute("DELETE FROM film_projects WHERE film_id=%s AND NOT (idea_id=ANY(%s))", (film, ids))
        for pos, idea in enumerate(ids):
            db.execute("""INSERT INTO film_projects(film_id,idea_id,position) VALUES (%s,%s,%s)
                          ON CONFLICT(film_id,idea_id) DO UPDATE SET position=excluded.position""",
                       (film, idea, pos))
    return read(film)


@router.put("/{film:int}")
def edit(film: int, data: Edit):
    b = data.board
    with connect() as db:
        if not db.execute("""UPDATE films SET title=%s,target=%s,revision=revision+1
                             WHERE id=%s AND revision=%s RETURNING id""",
                          (b.title, b.target, film, b.revision)).fetchone():
            raise HTTPException(409, "Film wurde geändert. Bitte neu öffnen.")
        persist(db, film, b, data.removed)
    return read(film)


class Prompt(Structured):
    title: Label
    ai: bool
    scene: Identity
    quest: Identity | None = None


class Proposal(Structured):
    scene: int
    after: int
    task: engine.Text = Field(min_length=1, max_length=300)


@router.post("/{film:int}/suggest")
def suggest(film: int, data: Prompt):
    state = read(film)
    scenes = {s.id: s for a in state["board"].acts for s in a.scenes}
    scene = require(scenes.get(data.scene))
    item = shot("Process", "action", data.title)
    item.title = data.title
    if data.quest:
        item = require(next((q for q in scene.quests if q.id == data.quest), None))
    after = scene.quests[-1].id if scene.quests else 0
    if data.ai:
        proposal = engine.complete(BOUNDARY + """Gib eine präzise Kameraaufgabe bis 300 Zeichen und
die passende Szenen-ID und vorangehende Quest-ID (after, 0 für Anfang) aus dem Plan zurück.""",
                                   {"title": data.title, "quest": item.model_dump(),
                                    "plan": [{"scene": s.id, "title": s.title,
                                              "quests": [(q.id, q.title) for q in s.quests]}
                                             for s in scenes.values()]}, Proposal)
        item.guidance.task = proposal.task
        if not data.quest:
            scene = scenes.get(proposal.scene)
            after = proposal.after
            if not scene or after not in [0, *(q.id for q in scene.quests)]:
                raise HTTPException(502, "Unbekannte KI-Position.")
    return dict(quest=item, scene=scene.id, after=after)


class RevisionRequest(Structured):
    revision: int
    focus: Label


class Check(Structured):
    kind: Literal["Widerspruch", "Zeitfolge", "Unbelegt", "Lücke", "Wiederholung"]
    sources: list[int]
    quest: int
    note: engine.Text = Field(min_length=1, max_length=500)


class Audit(Structured):
    issues: list[Check]


class AuditRequest(Structured):
    revision: int
    ai: bool = False


@router.post("/{film:int}/audit")
def audit(film: int, data: AuditRequest):
    state = read(film)
    if data.revision != state["board"].revision:
        raise HTTPException(409, "Film wurde geändert. Bitte neu öffnen.")
    with connect() as db:
        sources, _ = inputs(db, state["projects"], state["analysis"].get("brief",""))
    plan = [{"id": q.id, "act": a.title, "scene": s.title, "title": q.title,
             "status": q.status, "task": q.guidance.task, "pattern": q.guidance.pattern}
            for a in state["board"].acts for s in a.scenes for q in s.quests if q.status != "skipped"]
    issues = []
    seen = {}
    for i, source in enumerate(sources):
        body = source.split(" · ", 1)[-1].casefold().strip(". ")
        matches = [q for q in plan if body[:90] in (q["scene"]+" "+q["title"]+" "+q["task"]).casefold()]
        status = time_state(source)
        if not matches and status != "excluded":
            issues.append(Check(kind="Lücke", sources=[i], quest=0, note="Kein direkter Textbezug im Plan. Abdeckung prüfen."))
        for q in matches:
            if q["status"] == "open" and (status == "excluded" or
                (status == "past" and q["pattern"] in ("Process","Before-After","Learning-Journey"))):
                issues.append(Check(kind="Zeitfolge", sources=[i], quest=q["id"],
                                    note="Verworfener oder vergangener Schritt. Verwendung von Archivmaterial prüfen."))
                break
        words = set(re.findall(r"\w{5,}", body)) - {"bereits","geplant","gestern","schon","morgen","möchte","fertig","gestrichen"}
        for other, (before, tokens) in seen.items():
            if status != before and "unclear" not in (status,before) and words & tokens and len(words & tokens) >= .5 * len(words | tokens):
                issues.append(Check(kind="Widerspruch", sources=[other,i], quest=0,
                                    note="Ähnliche Angaben mit unterschiedlichem Zeitstand. Welche gilt heute?"))
                break
        seen[i] = status, words
    if data.ai:
        result = engine.complete(BOUNDARY + """Prüfe den gesamten Drehplan gegen die aktuellen Quellen.
Suche fehlende Schritte, unbelegte Behauptungen, Verwechslungen zwischen Projekten, zeitliche
Widersprüche, Dopplungen und bereits erledigte Arbeit. Erzählfolge darf von Drehfolge abweichen.
Nenne konkrete Belege je Hinweis mit nullbasierten Quellenindizes, Quest-ID oder 0 bei Lücken.
Keine Scheinkonflikte. Höchstens 12 Hinweise. """, {"sources":dict(enumerate(sources)), "plan":plan}, Audit)
        ids = {0, *(q["id"] for q in plan)}
        for item in result.issues:
            if item.quest not in ids or not item.sources or any(i not in range(len(sources)) for i in item.sources):
                raise HTTPException(502, "Ungültige Belege in der KI-Prüfung.")
        issues.extend(result.issues)
    return dict(sources=sources, issues=issues, ai=data.ai)


@router.post("/{film:int}/review")
def review(film: int, data: RevisionRequest):
    state = read(film)
    board = state["board"]
    if board.revision != data.revision:
        raise HTTPException(409, "Film wurde geändert. Bitte neu öffnen.")
    with connect() as db:
        sources, _ = inputs(db, state["projects"], state["analysis"].get("brief",""))
        recorded = {r["quest_id"] for r in db.execute(
            "SELECT DISTINCT quest_id FROM film_events WHERE quest_id=ANY(%s)",
            ([q.id for q in quests(board)],))}
    for act in board.acts:
        for scene in act.scenes:
            scene.quests = [q for q in scene.quests if q.status == "open" and q.id not in recorded
                            and q.guidance.pattern != "Archive"]
    original = {q.id: q.guidance.task for q in quests(board)}
    personalize(board, sources, data.focus)
    return [{"id": q.id, "task": q.guidance.task} for q in quests(board) if q.guidance.task != original[q.id]]
