"""DKStudio API and same-origin frontend for DKHub."""

import json
from pathlib import Path

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from database import connect
from entries import router as entries_router
from films import router as films_router
from media import router as media_router
from film_export import router as export_router
from generations import lifespan, router as generations_router
from ideas import router as ideas_router
from workshop import router as workshop_router

HERE = Path(__file__).resolve().parent
ROOT = HERE if (HERE / "plan.json").exists() else HERE.parent
PLAN = json.loads((ROOT / "plan.json").read_text(encoding="utf-8"))
app = FastAPI(title=PLAN["name"], lifespan=lifespan)
app.include_router(generations_router)
app.include_router(ideas_router)
app.include_router(workshop_router)
app.include_router(entries_router)
app.include_router(films_router)
app.include_router(media_router)
app.include_router(export_router)


@app.exception_handler(psycopg.OperationalError)
async def unavailable(request: Request, error: psycopg.OperationalError):
    return JSONResponse(status_code=503, content={"detail": "Datenbank nicht erreichbar."})


@app.get("/health")
def health():
    with connect() as db:
        db.execute("SELECT 1 FROM ideas LIMIT 1")
    return {"status": "ok"}


@app.get("/api/project")
def project():
    return {key: PLAN[key] for key in ("name", "description", "design", "sqlite", "postgres")}


static = HERE / "static" if (HERE / "static").is_dir() else ROOT / "frontend" / "dist"
if static.is_dir():
    app.mount("/", StaticFiles(directory=static, html=True), name="frontend")
