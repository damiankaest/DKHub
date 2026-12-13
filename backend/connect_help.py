"""How to get an access token for a service, researched by the model instead of written down per service.

Only public facts about the app go to the model: its image name, display name and what its own public API
description says about authentication. No account, token, address or personal data. The answer is checked and
limited before a person sees it, and it is shown as researched, not as certain. If the model cannot be reached or
answers badly, a generic text is used, so connecting never depends on this.
"""

import json
import re
import time

import mcp_assistant

TTL = 7 * 24 * 3600
CACHE: dict[str, tuple[float, dict]] = {}
MAX_STEPS = 6
FALLBACK = {"steps": ["Öffne die Einstellungen der App in deinem Browser.",
                      "Suche nach „API“, „Token“, „Zugriffsschlüssel“ oder „Entwickler“.",
                      "Erzeuge einen neuen Token, wenn möglich nur mit Leserechten.",
                      "Kopiere den Token und füge ihn hier ein."], "open_path": None, "researched": False}
INSTRUCTIONS = (
    "Du erklärst knapp, wie man in der Weboberfläche einer selbst gehosteten App einen Zugriffstoken "
    "(Personal Access Token, API-Key oder ähnlich) erzeugt, mit dem ein anderes Programm die Daten der App LESEN darf. "
    "Recherchiere in der offiziellen Dokumentation der App. Erfinde nichts: Wenn du die Stelle nicht sicher kennst, "
    "beschreibe nur den allgemeinen Weg und setze open_path auf null. Antworte ausschließlich mit JSON ohne Erklärung: "
    '{"steps": ["<kurzer deutscher Schritt>", ...], "open_path": "/pfad/in/der/app" oder null}. '
    f"Höchstens {MAX_STEPS} Schritte mit je höchstens 200 Zeichen. open_path ist ein Pfad auf der App selbst (beginnt mit /, "
    "bei Apps mit #-Routen mit /#/…), auf dem man den Token anlegt. Keine Links zu anderen Seiten. "
    "Der letzte Schritt sagt, dass man den Token kopiert und hier im Chat einfügt.")


def clean(answer: dict) -> dict | None:
    steps = answer.get("steps")
    path = answer.get("open_path")
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS or not all(isinstance(s, str) and s.strip() for s in steps):
        return None
    if path is not None and not (isinstance(path, str) and re.fullmatch(r"/[A-Za-z0-9._~/#?=&%-]{0,150}", path) and "//" not in path):
        path = None
    return {"steps": [s.strip()[:200] for s in steps], "open_path": path, "researched": True}


def parse(text: str) -> dict | None:
    start, end = text.find("{"), text.rfind("}")
    try:
        data = json.loads(text[start:end + 1]) if 0 <= start < end else None
    except ValueError:
        return None
    return clean(data) if isinstance(data, dict) else None


def facts(service: dict, kind: str, spec: dict | None) -> str:
    lines = [f"App: {service.get('name')}", f"Docker-Image: {service.get('image')}", f"Schnittstelle: {'MCP' if kind == 'mcp' else 'REST mit OpenAPI'}"]
    if spec:
        info = spec.get("info") or {}
        lines.append("OpenAPI-Titel: " + str(info.get("title"))[:100])
        schemes = (spec.get("components") or {}).get("securitySchemes") or {}
        lines.append("Anmeldearten laut OpenAPI: " + ", ".join(f"{name} ({scheme.get('type')})" for name, scheme in list(schemes.items())[:4] if isinstance(scheme, dict)))
    return "\n".join(lines)


def howto(call_model, config: dict, service: dict, kind: str, spec: dict | None = None) -> dict:
    """Steps and the app page where the token is created. Cached per image for a week."""
    key = f"{service.get('image')}|{kind}"
    cached = CACHE.get(key)
    if cached and cached[0] > time.monotonic() - TTL:
        return cached[1]
    body = {"model": config["openai_model"], "store": False, "max_output_tokens": 2500, "instructions": INSTRUCTIONS,
            "input": [{"role": "user", "content": facts(service, kind, spec)}], "tools": [{"type": "web_search"}]}
    result = None
    for attempt in (body, {k: v for k, v in body.items() if k != "tools"}):  # not every model can search the web
        try:
            result = parse(mcp_assistant.output_text(call_model(config["openai_key"], attempt)))
        except Exception:  # the help is a convenience; any failure falls back to the generic text
            result = None
        if result:
            break
    if not result:
        return FALLBACK
    CACHE[key] = (time.monotonic(), result)
    return result
