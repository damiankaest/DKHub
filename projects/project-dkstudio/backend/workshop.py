"""Read the personal workspace and retain the prior development history."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from database import connect
from engine import Concept, Entry, Mode, Step, available
from ideas import Idea, require_idea

router = APIRouter(prefix="/api/ideas/{idea_id}/workshop", tags=["Ideenwerkstatt"])


class EditedOption(Entry):
    index: int = Field(ge=0)


class Decision(BaseModel):
    selected: list[int]
    text: str
    edits: list[EditedOption] = Field(default_factory=list)


class OpenStep(Step):
    id: int
    mode: Mode


class PastStep(OpenStep):
    state: Literal["answered", "skipped"]
    decision: Decision | None


class EntryView(BaseModel):
    id: int
    body: str
    section: str
    has_picture: bool
    confirmed: bool
    tool: str | None


class Workshop(BaseModel):
    entries: list[EntryView]
    idea: Idea
    original: dict[str, str]
    mode: Mode
    revision: int
    finished: bool
    available: bool
    current: OpenStep | None
    history: list[PastStep]
    concept: Concept | None
    through_step: int


def load(db, idea_id, *, write=False) -> Workshop:
    # All mutations lock the parent first, including the phase-2 edit API.
    lock = "FOR UPDATE" if write else "FOR SHARE"
    idea = require_idea(db.execute(f"SELECT * FROM ideas WHERE id = %s {lock}", (idea_id,)))
    workshop = db.execute("SELECT * FROM idea_workshops WHERE idea_id = %s", (idea_id,)).fetchone()
    current = None
    history = []
    for row in db.execute(
        """SELECT id, mode, payload, state, decision FROM idea_steps
           WHERE idea_id = %s AND state <> 'replaced' ORDER BY id""", (idea_id,)
    ):
        step = dict(row["payload"], id=row["id"], mode=row["mode"])
        if row["state"] == "open":
            current = step
        else:
            history.append(dict(step, state=row["state"], decision=row["decision"]))
    entries = db.execute(
        """SELECT id, body, section, picture IS NOT NULL AS has_picture, confirmed, tool
           FROM idea_entries WHERE idea_id = %s ORDER BY id""", (idea_id,)
    ).fetchall()
    return Workshop(**workshop, idea=idea, current=current, history=history, available=available(), entries=entries)


def context_for(work: Workshop):
    decisions = []
    for step in work.history:
        if step.decision:
            edits = {item.index: item for item in step.decision.edits}
            decisions.append({
                "prompt": step.prompt,
                "selected": [edits.get(i, step.options[i]).model_dump(exclude={"index"})
                             for i in step.decision.selected],
                "text": step.decision.text,
            })
    return {"idea": {"title": work.idea.title, "description": work.idea.description},
            "decisions": decisions}


@router.get("", response_model=Workshop)
def get_workshop(idea_id: int):
    with connect() as db:
        return load(db, idea_id)
