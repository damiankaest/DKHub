"""Declarative descriptions of how app tool answers become blocks (see result_mapper.py).

A profile only describes data: field names, labels and which argument a choice replaces. Facts about the
answer that the app does not provide stay unset (`unit: None`) and are not guessed.
"""

# LiftTrace 1.4.0, measured on a real instance in PR 2 (backend/tests/fixtures/lifttrace).
# The weight unit is not part of the answer, so it is left empty.
LIFTTRACE = {
    "id": "lifttrace",
    "images": ["lifttrace"],  # a service whose image name contains one of these uses this profile
    "tools": {
        "get_exercise_progress": {
            "kind": "series",
            "rows": "progress",
            "x": "date", "x_kind": "date", "x_label": "Datum",
            "series": [{"field": "maxWeight", "name": "Höchstgewicht"}],
            "y_label": "Gewicht", "unit": None,
            "context": {"subject": "exercise_name", "start": "start", "end": "end"},
            "title": "{subject}: Höchstgewicht je Training",
            "empty": "Für {subject} gibt es zwischen {start} und {end} keine Einträge.",
            "ambiguous": {"flag": "ambiguous", "candidates": "candidates", "argument": "exercise_name",
                          "prompt": "Mehrere Übungen passen. Welche meinst du?", "limit": 10},
        },
    },
}

PROFILES = {profile["id"]: profile for profile in (LIFTTRACE,)}


def profile_for(service: dict) -> dict | None:
    """The profile that describes a service's answers, or None. A service without one still works as text."""
    image = str(service.get("image") or "").casefold()
    return next((p for p in PROFILES.values() if any(name in image for name in p.get("images", []))), None)
