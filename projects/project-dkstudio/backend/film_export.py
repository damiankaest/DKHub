"""Stream a portable ZIP64 archive with one physical original per asset."""
import json
import re
from zipfile import ZipFile

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from films import read
from media import library, location

router = APIRouter(prefix="/api/films", tags=["DKRegisseur"])


class Buffer:
    """An unseekable ZIP target drained after each bounded write."""
    def __init__(self):
        self.parts = []

    def write(self, data):
        if data:
            self.parts.append(data)
        return len(data)

    def flush(self):
        pass

    def drain(self):
        parts, self.parts = self.parts, []
        yield from parts


def label(number, title):
    safe = re.sub(r"[^\w -]", "_", title)[:26].strip()
    return f"{number:02d}-{safe or 'Aufnahme'}"


def archive(manifest, files):
    sink = Buffer()
    with ZipFile(sink, mode="w", allowZip64=True) as output:
        output.writestr("Storyboard.json", json.dumps(manifest, default=str, ensure_ascii=False, indent=2))
        yield from sink.drain()
        for name, path in files.items():
            with path.open("rb") as source, output.open(name, "w", force_zip64=True) as target:
                while data := source.read(1024 * 1024):
                    target.write(data)
                    yield from sink.drain()
            yield from sink.drain()
    yield from sink.drain()


@router.get("/{film:int}/export")
def export(film: int):
    state = read(film)
    media = library(state["projects"][0], film)
    assets = {a["id"]: a for a in media["assets"]}
    takes = {}
    for link in media["takes"]:
        if link["film_id"] == film:
            takes.setdefault(link["quest_id"], []).append(link)
    board = state["board"].model_dump()
    files, originals = {}, {}
    for i, act in enumerate(board["acts"], 1):
        for j, scene in enumerate(act["scenes"], 1):
            for k, quest in enumerate(scene["quests"], 1):
                quest["takes"] = []
                for link in takes.get(quest["id"], []):
                    uid = link["media_id"]
                    asset = assets[uid]
                    if uid not in originals:
                        path = location(asset)
                        if not path.is_file() or path.stat().st_size != asset["bytes"]:
                            raise HTTPException(409, "Original fehlt oder ist unvollständig. Speicher prüfen.")
                        name = "/".join([label(i, act["title"]), label(j, scene["title"]),
                                         label(k, quest["title"]), path.name])
                        files[name] = path
                        originals[uid] = name
                    quest["takes"].append(dict(link, path=originals[uid], original=asset["name"],
                                               duration=asset["duration"], recorded=asset["recorded_at"],
                                               project=asset["idea_id"], sha256=asset["sha256"]))
    manifest = dict(version=1, film=film, projects=state["projects"], storyboard=board)
    return StreamingResponse(archive(manifest, files), media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="DKStudio-{film}.zip"', "Cache-Control":"no-store"})
