"""Original files stay immutable once the last block and metadata commit."""
import hashlib
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import AwareDatetime, BaseModel, Field
from starlette.concurrency import run_in_threadpool

from database import connect
from films import require

router = APIRouter(prefix="/api/media", tags=["Rohmaterial"])
BLOCK = 4 * 1024**2


def root():
    explicit = os.getenv("DKSTUDIO_MEDIA_DIR")
    base = Path(os.getenv("DKFORGE_DATA_DIR", Path(__file__).resolve().parents[1] / ".local"))
    if not explicit and Path("/.dockerenv").exists() and not base.is_mount():
        raise HTTPException(503, "Dauerhaften Medienspeicher unter /data einbinden.")
    return Path(explicit) if explicit else base / "media"


def location(row):
    return root() / str(row["idea_id"]) / (str(row["id"]) + Path(row["name"]).suffix.lower())


def atoms(file, start, end):
    while start + 8 <= end:
        file.seek(start)
        size = int.from_bytes(file.read(4), "big")
        kind = file.read(4)
        head = 8
        if size == 1:
            size = int.from_bytes(file.read(8), "big")
            head = 16
        elif size == 0:
            size = end - start
        if size < head or start + size > end:
            break
        yield kind, start + head, start + size
        start += size


def metadata(file, length):
    """Read QuickTime/ISO movie header without loading payload or decoding codecs."""
    for kind, start, end in atoms(file, 0, length):
        if kind != b"moov":
            continue
        for atom, pos, stop in atoms(file, start, end):
            if atom != b"mvhd":
                continue
            file.seek(pos)
            width = 8 if file.read(1) == b"\x01" else 4
            if pos + 8 + 3*width > stop:
                break
            file.seek(pos+4)
            created = int.from_bytes(file.read(width), "big")
            file.seek(width, 1)
            scale = int.from_bytes(file.read(4), "big")
            ticks = int.from_bytes(file.read(width), "big")
            recorded = None
            if 2082844800 < created < 6200000000:
                recorded = datetime(1904, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=created)
            return recorded, ticks/scale if scale and 0 < ticks < 2**(8*width)-1 else None
    raise HTTPException(422, "Kein lesbarer MOV- oder MP4-Filmkopf.")


class Upload(BaseModel, extra="forbid"):
    project: int
    name: str = Field(pattern=r'^[^/\\:\x00-\x1f]+[.](?i:mov|mp4)$', max_length=240)
    size: int = Field(gt=0, le=1024**4)
    sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


@router.post("")
def start(data: Upload):
    root()
    with connect() as db:
        require(db.execute("SELECT id FROM ideas WHERE id=%s FOR SHARE", (data.project,)).fetchone())
        return db.execute("""INSERT INTO film_media(id,idea_id,name,bytes,sha256) VALUES (%s,%s,%s,%s,%s)
                             RETURNING id,received,ready""",
                          (uuid4(), data.project, data.name, data.size, data.sha256)).fetchone()


@router.delete("/{key}/partial")
def cancel(key: UUID):
    with connect() as db:
        row = require(db.execute("SELECT * FROM film_media WHERE id=%s AND NOT ready FOR UPDATE", (key,)).fetchone())
        path = location(row)
        if path.exists():
            raise HTTPException(409, "Original vorhanden. Upload fortsetzen.")
        path.with_suffix(path.suffix + ".part").unlink(missing_ok=True)
        db.execute("DELETE FROM film_media WHERE id=%s", (key,))
    return {"ok": True}


@router.get("/{key}/offset")
def offset(key: UUID):
    with connect() as db:
        return require(db.execute("SELECT id,received,ready FROM film_media WHERE id=%s", (key,)).fetchone())


@router.put("/{key}")
async def upload(key: UUID, offset: int, request: Request):
    block = bytearray()
    async for part in request.stream():
        if len(block)+len(part) > BLOCK:
            raise HTTPException(413, "Block größer als 4 MiB.")
        block.extend(part)
    try:
        return await run_in_threadpool(append, key, offset, block)
    except OSError:
        raise HTTPException(503, "Speicherplatz und Schreibrechte des Medienordners prüfen.") from None


def append(key, offset, block):
    with connect() as db:
        row = require(db.execute("SELECT * FROM film_media WHERE id=%s FOR UPDATE", (key,)).fetchone())
        end = offset + len(block)
        if row["ready"] or offset != row["received"] or not block or end > row["bytes"]:
            raise HTTPException(409, "Ungültiger Block. Upload erneut starten.")
        path = location(row)
        path.parent.mkdir(parents=True, exist_ok=True)
        ready = end == row["bytes"]
        recorded = duration = None
        # A failed DB commit may leave uncommitted bytes at the tail.
        partial = path.with_suffix(path.suffix + ".part")
        recovering = path.exists()
        if recovering and (not ready or not row["sha256"] or path.stat().st_size != end):
            raise HTTPException(409, "Datei existiert bereits. Original bleibt unverändert.")
        with (path.open("rb") if recovering else partial.open("r+b" if partial.exists() else "x+b")) as file:
            if not recovering:
                if file.seek(0, 2) < offset:
                    raise HTTPException(409, "Unvollständige Datei im Medienordner.")
                file.seek(offset)
                file.write(block)
                file.truncate()
                file.flush()
                os.fsync(file.fileno())
            if ready:
                recorded, duration = metadata(file, end)
                if row["sha256"]:
                    file.seek(0)
                    if hashlib.file_digest(file, "sha256").hexdigest() != row["sha256"]:
                        raise HTTPException(422, "Dateiprüfung fehlgeschlagen. Bitte neu hochladen.")
        if ready and not recovering:
            partial.rename(path)
        return db.execute("""UPDATE film_media SET received=%s,ready=%s,recorded_at=%s,duration=%s
                             WHERE id=%s RETURNING id,received,ready,recorded_at""",
                          (end, ready, recorded, duration, key)).fetchone()


@router.get("/{key}/original")
def download(key: UUID, play: bool = False):
    with connect() as db:
        row = require(db.execute("SELECT * FROM film_media WHERE id=%s AND ready", (key,)).fetchone())
    path = location(row)
    if not path.is_file():
        raise HTTPException(503, "Original nicht erreichbar. Medienordner prüfen.")
    mime = "video/quicktime" if path.suffix == ".mov" else "video/mp4"
    return FileResponse(path, filename=row["name"], media_type=mime if play else "application/octet-stream",
                        content_disposition_type="inline" if play else "attachment",
                        headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy":"sandbox"})


@router.get("")
def library(project: int, film: int | None = None):
    try:
        root()
        storage_error = None
    except HTTPException as error:
        storage_error = error.detail
    with connect() as db:
        ids = [project] if film is None else [x["idea_id"] for x in db.execute(
            "SELECT idea_id FROM film_projects WHERE film_id=%s", (film,))]
        assets = db.execute("""SELECT * FROM film_media WHERE ready AND (idea_id=ANY(%s) OR id IN (
                               SELECT t.media_id FROM film_takes t JOIN film_events e ON t.event_id=e.id
                               JOIN film_quests q ON q.id=e.quest_id JOIN film_scenes s ON s.id=q.scene_id
                               JOIN film_acts a ON a.id=s.act_id WHERE a.film_id=%s))
                               ORDER BY created_at DESC""", (ids, film)).fetchall()
        for asset in assets:
            asset["path"] = str(asset["idea_id"]) + "/" + str(asset["id"]) + Path(asset["name"]).suffix.lower()
        takes = db.execute("""SELECT t.*, e.quest_id,e.milestone,e.occurred_at,q.title,a.film_id,
                              f.title AS film,a.title AS act,s.title AS scene
                              FROM film_takes t JOIN film_events e ON e.id=t.event_id
                              JOIN film_quests q ON q.id=e.quest_id JOIN film_scenes s ON s.id=q.scene_id
                              JOIN film_acts a ON a.id=s.act_id JOIN films f ON f.id=a.film_id
                              WHERE t.media_id=ANY(%s) ORDER BY a.position,s.position,q.position,e.occurred_at""",
                           ([a["id"] for a in assets],)).fetchall()
        pending = db.execute("""SELECT id,name,idea_id,bytes,received,sha256 FROM film_media
                             WHERE idea_id=ANY(%s) AND NOT ready ORDER BY created_at DESC""",(ids,)).fetchall()
        return dict(assets=assets, takes=takes, pending=pending, storage_error=storage_error)


class Link(BaseModel, extra="forbid"):
    quest: int
    event: int | None = None
    milestone: str = Field(default="", max_length=200, pattern=r"^[^\x00]*$")
    occurred: AwareDatetime | None = None


@router.post("/{key}/takes")
def assign(key: UUID, data: Link):
    with connect() as db:
        row = require(db.execute("""SELECT m.recorded_at,f.id FROM film_quests q
            JOIN film_scenes s ON s.id=q.scene_id JOIN film_acts a ON a.id=s.act_id
            JOIN films f ON f.id=a.film_id JOIN film_projects p ON p.film_id=f.id
            JOIN film_media m ON m.idea_id=p.idea_id
            WHERE q.id=%s AND m.id=%s AND m.ready FOR UPDATE OF f""", (data.quest, key)).fetchone())
        event = data.event
        if event is None:
            event = db.execute("""INSERT INTO film_events(quest_id,milestone,occurred_at)
                                  VALUES (%s,%s,%s) RETURNING id""",
                               (data.quest, data.milestone, data.occurred or row["recorded_at"] or
                                datetime.now(timezone.utc))).fetchone()["id"]
        else:
            require(db.execute("SELECT id FROM film_events WHERE id=%s AND quest_id=%s FOR UPDATE",
                               (event, data.quest)).fetchone())
        db.execute("INSERT INTO film_takes VALUES (%s,%s) ON CONFLICT DO NOTHING", (event, key))
        return {"event": event}


@router.delete("/{key}/takes/{event}")
def unlink(key: UUID, event: int):
    with connect() as db:
        require(db.execute("SELECT id FROM film_events WHERE id=%s FOR UPDATE", (event,)).fetchone())
        require(db.execute("DELETE FROM film_takes WHERE event_id=%s AND media_id=%s RETURNING event_id",
                           (event, key)).fetchone())
        db.execute("DELETE FROM film_events WHERE id=%s AND NOT EXISTS (SELECT FROM film_takes WHERE event_id=%s)",
                   (event, event))
    return {"ok": True}
