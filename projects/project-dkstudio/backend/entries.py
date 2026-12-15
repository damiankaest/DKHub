"""Personal contributions and explicitly requested AI drafts."""
from base64 import b64decode
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from database import connect
from engine import Tool, assist
from workshop import Workshop, load, get_workshop, context_for

router = APIRouter(prefix="/api/ideas/{idea_id}/entries", tags=["Gedanken"])
Body = Annotated[str, StringConstraints(strip_whitespace=True, max_length=6000, pattern=r"^[^\x00]*$")]


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=0)


class Contribution(Command):
    body: Body = ""
    section: Body = Field(default="", max_length=80)
    picture: str | None = Field(default=None, max_length=5600000)


class RequestDraft(Command):
    tool: Tool
    request: Body = ""


def check(work, command):
    if work.revision != command.revision:
        raise HTTPException(409, "Die Idee wurde inzwischen geändert. Bitte lade den aktuellen Stand.")


def result(db, idea_id):
    db.execute("UPDATE idea_workshops SET revision = revision + 1 WHERE idea_id = %s", (idea_id,))
    db.execute("UPDATE ideas SET updated_at = clock_timestamp() WHERE id = %s", (idea_id,))
    return load(db, idea_id)


def picture(value):
    if not value:
        return None, None
    try:
        data = b64decode(value, validate=True)
    except ValueError:
        raise HTTPException(422, "Ungültige Bilddaten.") from None
    if len(data) > 4 * 1024 * 1024:
        raise HTTPException(413, "Das Bild darf höchstens 4 MiB groß sein.")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return data, "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return data, "image/jpeg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return data, "image/webp"
    raise HTTPException(422, "Wähle ein PNG-, JPEG- oder WebP-Bild.")


@router.get("/{entry_id}/picture")
def get_picture(idea_id: int, entry_id: int):
    with connect() as db:
        row = db.execute(
            "SELECT picture, mime FROM idea_entries WHERE idea_id=%s AND id=%s", (idea_id, entry_id)
        ).fetchone()
        if not row or not row["picture"]:
            raise HTTPException(404, "Bild fehlt.")
        return Response(row["picture"], media_type=row["mime"],
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/assist")
def draft(idea_id: int, command: RequestDraft) -> Workshop:
    if command.tool not in ("summary", "structure") and not command.request:
        raise HTTPException(422, "Bitte nenne deine konkrete Frage oder Teilidee.")
    work = get_workshop(idea_id)
    check(work, command)
    context = context_for(work)
    text = assist(command.tool, {
        "original": work.original, "idea": context["idea"], "decisions": context["decisions"],
        "thoughts": [item.model_dump(include={"section", "body", "tool"})
                     for item in work.entries if item.confirmed and item.body],
        "request": command.request,
    })
    with connect() as db:
        check(load(db, idea_id, write=True), command)
        db.execute("INSERT INTO idea_entries (idea_id,body,tool,confirmed) VALUES (%s,%s,%s,false)",
                   (idea_id, text, command.tool))
        return result(db, idea_id)


@router.post("")
def add(idea_id: int, command: Contribution) -> Workshop:
    data, mime = picture(command.picture)
    if not command.body and not data:
        raise HTTPException(422, "Text oder Bild fehlt.")
    with connect() as db:
        check(load(db, idea_id, write=True), command)
        db.execute("INSERT INTO idea_entries (idea_id,body,section,picture,mime) VALUES (%s,%s,%s,%s,%s)",
                   (idea_id, command.body, command.section, data, mime))
        return result(db, idea_id)


def find(db, idea_id, entry_id, command):
    work = load(db, idea_id, write=True)
    check(work, command)
    for entry in work.entries:
        if entry.id == entry_id:
            return entry
    raise HTTPException(404, "Beitrag fehlt.")


@router.put("/{entry_id}")
def edit(idea_id: int, entry_id: int, command: Contribution) -> Workshop:
    with connect() as db:
        entry = find(db, idea_id, entry_id, command)
        replace = "picture" in command.model_fields_set
        data, mime = picture(command.picture)
        if not command.body and not (data or (not replace and entry.has_picture)):
            raise HTTPException(422, "Text oder Bild fehlt.")
        db.execute("""UPDATE idea_entries SET body=%s, section=%s,
                      picture=CASE WHEN %s THEN %s ELSE picture END,
                      mime=CASE WHEN %s THEN %s ELSE mime END WHERE id=%s""",
                   (command.body, command.section, replace, data, replace, mime, entry_id))
        return result(db, idea_id)


@router.post("/{entry_id}/{action}")
def manage(idea_id: int, entry_id: int, action: Literal["accept", "remove"], command: Command) -> Workshop:
    with connect() as db:
        entry = find(db, idea_id, entry_id, command)
        if action == "accept":
            if entry.confirmed:
                raise HTTPException(409, "Bereits übernommen.")
            db.execute("UPDATE idea_entries SET confirmed=true WHERE id=%s", (entry_id,))
        else:
            db.execute("DELETE FROM idea_entries WHERE id=%s", (entry_id,))
        return result(db, idea_id)
