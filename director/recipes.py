"""Settings an app needs but its image does not declare. Only add facts checked against the app's own docs."""

# https://github.com/TraceApps/lifttrace (docker-compose.yml, .env.example, DEPLOY.md), read 2026-11-26
LIFTTRACE = {
    "title": "LiftTrace",
    "note": "Vorlage nach der LiftTrace-Anleitung. Beim ersten Öffnen richtest du dein Konto in der App ein.",
    "volumes": [
        {"key": "db", "target": "/data/db", "label": "Datenbank (Trainings und Konten)"},
        {"key": "uploads", "target": "/data/uploads", "label": "Bilder und App-Backups"},
    ],
    "env": [
        {"key": "DB_PATH", "value": "/data/db/lifttrace.db", "label": "Ort der Datenbank", "required": True},
        {"key": "UPLOADS_PATH", "value": "/data/uploads", "label": "Ort der Uploads", "required": True},
        {"key": "JWT_SECRET", "value": "", "label": "Geheimer Schlüssel für die Anmeldung", "required": True,
         "secret": True, "generate": True},
        {"key": "INSECURE_COOKIES", "value": "1", "required": False,
         "label": "Anmeldung über http:// im Heimnetz erlauben. Nie für Zugriff aus dem Internet."},
    ],
}


def traceapp(title: str, database: str, data: str) -> dict:
    """The TraceApps share one layout: SQLite and uploads, a session secret and an HTTP opt-in."""
    return {**LIFTTRACE, "title": title,
            "note": f"Vorlage nach der {title}-Anleitung. Beim ersten Öffnen richtest du dein Konto in der App ein.",
            "volumes": [{"key": "db", "target": "/data/db", "label": f"Datenbank ({data})"}, LIFTTRACE["volumes"][1]],
            "env": [{**LIFTTRACE["env"][0], "value": f"/data/db/{database}"}, *LIFTTRACE["env"][1:]]}


# https://github.com/TraceApps/nutritrace (docker-compose.yml, .env.example, DEPLOY.md), read 2026-11-26
NUTRITRACE = traceapp("NutriTrace", "nutritrace.db", "Ernährung und Konten")

RECIPES = {
    "traceapps/lifttrace": LIFTTRACE,
    "ghcr.io/traceapps/lifttrace": LIFTTRACE,
    "traceapps/nutritrace": NUTRITRACE,
    "ghcr.io/traceapps/nutritrace": NUTRITRACE,
}


def recipe_for(image: str) -> dict | None:
    return RECIPES.get(image.rsplit(":", 1)[0])
