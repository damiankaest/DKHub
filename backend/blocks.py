"""Answer blocks: the one format the chat renders, independent of any app.

A block is plain data. The browser never receives raw tool output; it receives blocks that passed
`validate_blocks`. Unknown types, unknown keys, non-finite numbers and oversized content are rejected,
so a model or a mapper cannot smuggle markup or unbounded data into the chat.

    text        {type, text}
    line_chart  {type, title, x:{label, kind}, y:{label, unit}, series:[{name, points:[{x, y}]}], note?}
    choice      {type, prompt, options:[{id, label, hint?}]}
    open_app    {type, name}   the chat asks the browser to open that app of the hub (it resolves the name itself)
    connect     {type, service_id, name, prompt, steps?, open?:{port, path}, researched?}
                the person pastes their own access for one service; the token goes straight to the hub, never
                through the model. `steps` and `open` tell how to get it (researched by the model, see connect_help)

`choice` options carry only an id. What an id means (which tool call with which arguments) stays on the
server, so a browser can only pick from what the server offered.
"""

from __future__ import annotations

import math
import re
from typing import Any

MAX_BLOCKS = 8
MAX_TEXT = 4000
MAX_LABEL = 160
MAX_SERIES = 6
MAX_POINTS = 1000
MAX_OPTIONS = 12
X_KINDS = ("date", "number", "category")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
OPTION_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


class BlockError(ValueError):
    """A block does not follow the format."""


def _only(block: dict, allowed: set[str], where: str) -> None:
    extra = set(block) - allowed
    if extra:
        raise BlockError(f"{where}: unknown keys {sorted(extra)}")


def _string(value: Any, where: str, limit: int = MAX_LABEL, required: bool = True) -> str | None:
    if value is None and not required:
        return None
    if not isinstance(value, str) or (required and not value.strip()):
        raise BlockError(f"{where}: text expected")
    if len(value) > limit:
        raise BlockError(f"{where}: longer than {limit} characters")
    return value


def _number(value: Any, where: str) -> float | int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise BlockError(f"{where}: finite number expected")
    return value


def _text(block: dict) -> dict:
    _only(block, {"type", "text"}, "text")
    return {"type": "text", "text": _string(block.get("text"), "text.text", MAX_TEXT)}


def _axis(axis: Any, where: str, kind: bool) -> dict:
    if not isinstance(axis, dict):
        raise BlockError(f"{where}: object expected")
    _only(axis, {"label", "kind"} if kind else {"label", "unit"}, where)
    out = {"label": _string(axis.get("label"), where + ".label")}
    if kind:
        if axis.get("kind") not in X_KINDS:
            raise BlockError(f"{where}.kind: one of {X_KINDS}")
        out["kind"] = axis["kind"]
    else:
        out["unit"] = _string(axis.get("unit"), where + ".unit", 20, required=False)
    return out


def _line_chart(block: dict) -> dict:
    _only(block, {"type", "title", "x", "y", "series", "note"}, "line_chart")
    x = _axis(block.get("x"), "line_chart.x", True)
    series = block.get("series")
    if not isinstance(series, list) or not 1 <= len(series) <= MAX_SERIES:
        raise BlockError(f"line_chart.series: 1 to {MAX_SERIES} series expected")
    clean = []
    for index, one in enumerate(series):
        where = f"line_chart.series[{index}]"
        if not isinstance(one, dict):
            raise BlockError(where + ": object expected")
        _only(one, {"name", "points"}, where)
        points = one.get("points")
        if not isinstance(points, list) or not 1 <= len(points) <= MAX_POINTS:
            raise BlockError(f"{where}.points: 1 to {MAX_POINTS} points expected")
        out = []
        for position, point in enumerate(points):
            here = f"{where}.points[{position}]"
            if not isinstance(point, dict) or set(point) != {"x", "y"}:
                raise BlockError(here + ": {x, y} expected")
            if x["kind"] == "date":
                if not isinstance(point["x"], str) or not DATE.match(point["x"]):
                    raise BlockError(here + ".x: date as YYYY-MM-DD expected")
            elif x["kind"] == "number":
                _number(point["x"], here + ".x")
            else:
                _string(point["x"], here + ".x")
            out.append({"x": point["x"], "y": _number(point["y"], here + ".y")})
        clean.append({"name": _string(one.get("name"), where + ".name"), "points": out})
    return {"type": "line_chart", "title": _string(block.get("title"), "line_chart.title"), "x": x,
            "y": _axis(block.get("y"), "line_chart.y", False), "series": clean,
            "note": _string(block.get("note"), "line_chart.note", 400, required=False)}


def _choice(block: dict) -> dict:
    _only(block, {"type", "prompt", "options"}, "choice")
    options = block.get("options")
    if not isinstance(options, list) or not 1 <= len(options) <= MAX_OPTIONS:
        raise BlockError(f"choice.options: 1 to {MAX_OPTIONS} options expected")
    clean, seen = [], set()
    for index, option in enumerate(options):
        where = f"choice.options[{index}]"
        if not isinstance(option, dict):
            raise BlockError(where + ": object expected")
        _only(option, {"id", "label", "hint"}, where)
        ident = option.get("id")
        if not isinstance(ident, str) or not OPTION_ID.match(ident) or ident in seen:
            raise BlockError(where + ".id: unique short id expected")
        seen.add(ident)
        clean.append({"id": ident, "label": _string(option.get("label"), where + ".label"),
                      "hint": _string(option.get("hint"), where + ".hint", required=False)})
    return {"type": "choice", "prompt": _string(block.get("prompt"), "choice.prompt", 600), "options": clean}


def _open_app(block: dict) -> dict:
    _only(block, {"type", "name"}, "open_app")
    return {"type": "open_app", "name": _string(block.get("name"), "open_app.name", 80)}


SERVICE_ID = re.compile(r"^dkhub-[a-f0-9]{32}$")


def _connect(block: dict) -> dict:
    _only(block, {"type", "service_id", "name", "prompt", "steps", "open", "researched"}, "connect")
    ident = block.get("service_id")
    if not isinstance(ident, str) or not SERVICE_ID.match(ident):
        raise BlockError("connect.service_id: service id expected")
    out = {"type": "connect", "service_id": ident, "name": _string(block.get("name"), "connect.name"),
           "prompt": _string(block.get("prompt"), "connect.prompt", 600)}
    steps = block.get("steps")
    if steps is not None:
        if not isinstance(steps, list) or len(steps) > 8:
            raise BlockError("connect.steps: up to 8 texts expected")
        out["steps"] = [_string(step, "connect.steps", 240) for step in steps]
    target = block.get("open")
    if target is not None:
        if not isinstance(target, dict) or set(target) != {"port", "path"} or isinstance(target["port"], bool) \
                or not isinstance(target["port"], int) or not 1 <= target["port"] <= 65535 \
                or not isinstance(target["path"], str) or not re.fullmatch(r"/[A-Za-z0-9._~/#?=&%-]{0,150}", target["path"]):
            raise BlockError("connect.open: {port, path} expected")
        out["open"] = {"port": target["port"], "path": target["path"]}
    if block.get("researched") is not None:
        out["researched"] = bool(block["researched"])
    return out


_KINDS = {"text": _text, "line_chart": _line_chart, "choice": _choice, "connect": _connect, "open_app": _open_app}


def validate_blocks(blocks: Any) -> list[dict]:
    """Return clean copies of the blocks or raise BlockError. Optional empty values are dropped."""
    if not isinstance(blocks, list) or not 1 <= len(blocks) <= MAX_BLOCKS:
        raise BlockError(f"1 to {MAX_BLOCKS} blocks expected")
    clean = []
    for index, block in enumerate(blocks):
        if not isinstance(block, dict) or block.get("type") not in _KINDS:
            raise BlockError(f"blocks[{index}]: type must be one of {sorted(_KINDS)}")
        clean.append(_KINDS[block["type"]](block))
    return clean
