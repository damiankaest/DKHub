# Architektur

Vite baut die React-Oberfläche. FastAPI liefert sie und die API unter derselben
Adresse aus. HTTP-Port im Container ist 8000. `GET /health` prüft die App.
`GET /api/project` liefert die Projektbeschreibung für die Beispielseite.

PostgreSQL speichert die Beispiel-Notizen in einer eigenen Datenbank mit eigener Rolle.

## Vorgeschlagenes fachliches Datenmodell

- Für den ersten Anwendungsfall Entitäten, Pflichtfelder und Beziehungen festlegen.

## Technische Annahmen

- Ein Dienst liefert React-Frontend und FastAPI unter derselben Adresse aus.
- Die Vorlage erzeugt ein Beispiel. Die Fachfunktionen folgen in der Roadmap.
