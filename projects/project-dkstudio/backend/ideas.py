"""Manual idea capture and development in DKStudio."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator

from database import connect

router = APIRouter(prefix="/api/ideas", tags=["Ideen"])

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00]+$")]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000, pattern=r"^[^\x00]+$")]
Stage = Literal["spark", "developing", "concept"]
Cover = Annotated[int, Field(strict=True, ge=0, le=5)]


class IdeaInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Title | None = None
    cover: Cover | None = None

    @model_validator(mode="after")
    def check_fields(self):
        if not self.model_fields_set:
            raise ValueError("Bitte mindestens ein Feld angeben.")
        if any(getattr(self, name) is None for name in self.model_fields_set - {"cover"}):
            raise ValueError("Nur das Titelbild darf auf null gesetzt werden.")
        return self


class NewIdea(IdeaInput):
    description: Description
    status: Stage = "spark"


class IdeaChanges(IdeaInput):
    description: Description | None = None
    status: Stage | None = None
    archived: StrictBool | None = None


class Idea(BaseModel):
    id: int
    title: str
    description: str
    status: Stage
    cover: Cover
    cover_selected: bool
    archived: bool
    created_at: datetime
    updated_at: datetime


def default_title(description: str) -> str:
    first_line = description.splitlines()[0].strip()
    return first_line if len(first_line) <= 100 else first_line[:99].rstrip() + "…"


def require_idea(cursor):
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(404, "Idee nicht gefunden.")
    return row


@router.get("", response_model=list[Idea])
def list_ideas():
    with connect() as db:
        return db.execute("SELECT * FROM ideas ORDER BY updated_at DESC, id DESC").fetchall()


@router.get("/{idea_id}", response_model=Idea)
def get_idea(idea_id: int):
    with connect() as db:
        return require_idea(db.execute("SELECT * FROM ideas WHERE id = %s", (idea_id,)))


@router.post("", status_code=201, response_model=Idea)
def create_idea(idea: NewIdea):
    title = idea.title or default_title(idea.description)
    with connect() as db:
        saved = db.execute(
            """INSERT INTO ideas (title, description, status, cover, cover_selected)
               VALUES (%s, %s, %s, %s, %s)
               RETURNING *""",
            (title, idea.description, idea.status, idea.cover or 0, idea.cover is not None),
        ).fetchone()
        db.execute(
            """INSERT INTO idea_workshops (idea_id, original)
               SELECT id, jsonb_build_object('title', title, 'description', description)
               FROM ideas WHERE id = %s""",
            (saved["id"],),
        )
        return saved


@router.patch("/{idea_id}", response_model=Idea)
def update_idea(idea_id: int, changes: IdeaChanges):
    cover_selected = changes.cover is not None if "cover" in changes.model_fields_set else None
    with connect() as db:
        cursor = db.execute(
            """UPDATE ideas SET title = COALESCE(%(title)s, title),
                                description = COALESCE(%(description)s, description),
                                status = COALESCE(%(status)s, status),
                                cover = COALESCE(%(cover)s, cover),
                                cover_selected = COALESCE(%(cover_selected)s, cover_selected),
                                archived = COALESCE(%(archived)s, archived),
                                updated_at = clock_timestamp()
               WHERE id = %(id)s RETURNING *""",
            {"id": idea_id, "cover_selected": cover_selected, **changes.model_dump()},
        )
        saved = require_idea(cursor)
        db.execute("UPDATE idea_workshops SET revision = revision + 1 WHERE idea_id = %s", (idea_id,))
        return saved


@router.delete("/{idea_id}", status_code=204)
def delete_idea(idea_id: int) -> Response:
    with connect() as db:
        db.execute("SELECT id FROM ideas WHERE id=%s FOR UPDATE", (idea_id,))
        if db.execute("""SELECT 1 FROM film_projects WHERE idea_id=%s
                         UNION ALL SELECT 1 FROM film_media WHERE idea_id=%s""",
                      (idea_id, idea_id)).fetchone():
            raise HTTPException(409, "Idee mit Film oder Rohmaterial bitte archivieren.")
        require_idea(db.execute("DELETE FROM ideas WHERE id = %s RETURNING id", (idea_id,)))
    return Response(status_code=204)
