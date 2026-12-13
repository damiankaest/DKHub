"""Turns the answer of an app tool into answer blocks, driven by a declarative profile.

The mapper knows nothing about a particular app. A profile (see data_profiles.py) says, per tool, where the
rows are, which field is the x value and which fields are the lines, how an "ambiguous" answer is
recognised and which argument the user's choice replaces. Adding an app means adding a profile, not code.

Returns the blocks for the browser and, separately, the server-side meaning of each choice option:
    Mapped(blocks=[...], actions={"o1": {"tool": ..., "arguments": {...}}})
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from blocks import MAX_OPTIONS, MAX_POINTS, validate_blocks

MAX_ERROR_TEXT = 300


@dataclass
class Mapped:
    blocks: list[dict]
    actions: dict[str, dict] = field(default_factory=dict)


def dig(data: Any, path: str | None) -> Any:
    """Value at a dotted path ("data.entries"); None when any step is missing."""
    for step in (path or "").split(".") if path else []:
        if not isinstance(data, dict) or step not in data:
            return None
        data = data[step]
    return data


def _number(value: Any) -> float | int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if value == value and value not in (float("inf"), float("-inf")) else None


def _fill(template: str, values: dict[str, Any]) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m.group(1)) or ""), template).strip()


def _normal(text: Any) -> str:
    return " ".join(str(text).casefold().split())


def _text(*lines: str) -> Mapped:
    return Mapped(validate_blocks([{"type": "text", "text": " ".join(line for line in lines if line)}]))


def _context(spec: dict, payload: dict, arguments: dict) -> dict:
    values = {name: dig(payload, path) for name, path in spec.get("context", {}).items()}
    return {**{key: value for key, value in arguments.items() if isinstance(value, (str, int, float))}, **values}


def _choice(spec: dict, payload: dict, tool: str, arguments: dict) -> Mapped:
    rule = spec["ambiguous"]
    argument = rule["argument"]
    candidates = [c for c in (dig(payload, rule["candidates"]) or []) if isinstance(c, str) and c.strip()]
    tried = _normal(arguments.get(argument, ""))
    # The name that was just tried cannot be picked again: the app answered it was ambiguous. A choice that
    # sends the same request would loop. Say so instead.
    offered = [c for c in dict.fromkeys(candidates) if _normal(c) != tried][:MAX_OPTIONS]
    notes = []
    if len(offered) < len(set(candidates)):
        notes.append(f"„{arguments.get(argument)}“ selbst lässt sich über diese Abfrage nicht gezielt auswählen, weil der Name in einem anderen Namen enthalten ist.")
    if rule.get("limit") and len(candidates) >= rule["limit"]:
        notes.append("Die Trefferliste ist begrenzt und kann unvollständig sein. Ein genauerer Name grenzt sie ein.")
    if not offered:
        return _text("Die App findet mehrere Treffer, aber keiner lässt sich eindeutig auswählen.", *notes)
    actions = {f"o{index}": {"tool": tool, "arguments": {**arguments, argument: name}}
               for index, name in enumerate(offered, 1)}
    blocks = [{"type": "choice", "prompt": " ".join([rule.get("prompt", "Welchen meinst du?"), *notes]),
               "options": [{"id": ident, "label": action["arguments"][argument]} for ident, action in actions.items()]}]
    return Mapped(validate_blocks(blocks), actions)


def _series(spec: dict, payload: dict, arguments: dict) -> Mapped:
    context = _context(spec, payload, arguments)
    rows = dig(payload, spec["rows"])
    if not isinstance(rows, list):
        return _text("Die App hat in einer unerwarteten Form geantwortet. Daraus lässt sich kein Diagramm erstellen.")
    x_key, x_kind = spec["x"], spec.get("x_kind", "date")
    lines: dict[str, list[dict]] = {}
    skipped = 0
    for row in rows:
        if not isinstance(row, dict):
            skipped += 1
            continue
        x = row.get(x_key)
        if x_kind == "number":
            x = _number(x)
        if x is None:
            skipped += 1
            continue
        if spec.get("series_by"):
            group = {spec["series_by"]: str(row.get(spec["series_by"]) or "")}
            fields = [(group[spec["series_by"]] or spec.get("y_label", "Wert"), spec["y"])]
        else:
            fields = [(line["name"], line["field"]) for line in spec["series"]]
        for name, key in fields:
            y = _number(row.get(key))
            if y is None:
                skipped += 1
            else:
                lines.setdefault(name, []).append({"x": x, "y": y})
    for points in lines.values():
        points.sort(key=lambda point: point["x"])
    lines = {name: points[-MAX_POINTS:] for name, points in lines.items() if points}
    if not lines:
        message = _fill(spec.get("empty", "Im Zeitraum gibt es keine Einträge."), context)
        return _text(message, f"{skipped} Einträge hatten keine verwertbaren Werte." if skipped else "")
    note = f"{skipped} Einträge ohne verwertbaren Wert wurden ausgelassen." if skipped else None
    chart = {"type": "line_chart", "title": _fill(spec.get("title", "{y_label}"), {**context, "y_label": spec.get("y_label")}),
             "x": {"label": spec.get("x_label", x_key), "kind": x_kind},
             "y": {"label": spec.get("y_label", "Wert"), "unit": spec.get("unit")},
             "series": [{"name": name, "points": points} for name, points in lines.items()], "note": note}
    return Mapped(validate_blocks([chart]))


def map_result(profile: dict, tool: str, arguments: dict, payload: Any, is_error: bool = False) -> Mapped:
    """Blocks for one tool answer. `payload` is the parsed JSON (or the error text when is_error)."""
    spec = profile.get("tools", {}).get(tool)
    if is_error:
        return _text("Die App meldet:", str(payload if not isinstance(payload, dict) else json.dumps(payload))[:MAX_ERROR_TEXT])
    if spec is None:
        raise KeyError(f"The profile has no mapping for tool '{tool}'.")
    if not isinstance(payload, dict):
        return _text("Die App hat in einer unerwarteten Form geantwortet.")
    rule = spec.get("ambiguous")
    if rule and payload.get(rule["flag"]) is True:
        return _choice(spec, payload, tool, arguments)
    if spec["kind"] == "series":
        return _series(spec, payload, arguments)
    raise KeyError(f"Unknown mapping kind '{spec['kind']}'.")
