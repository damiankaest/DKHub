# Projekt starten

## Docker Desktop

Im Projektordner das Image mit `docker build -t forge-app .` bauen.
Für die SQLite-Variante einen eigenen Namen für das Datenvolume wählen und
`docker run --rm -p 127.0.0.1:8080:8000 --mount type=volume,src=forge-app-data,dst=/data forge-app`
ausführen. Bei der Variante ohne SQLite den Mount weglassen. Die Oberfläche
ist unter http://127.0.0.1:8080 erreichbar. `/health` prüft die Bereitstellung.
Bei PostgreSQL setzt DKForge die Verbindungsvariablen. Außerhalb von DKHub
eine eigene Datenbank bereitstellen und `PGHOST`, `PGPORT`, `PGDATABASE`,
`PGUSER` und `PGPASSWORD` zur Laufzeit übergeben.

## Lokal entwickeln

1. Mit installiertem Node.js 24 und Python 3.12 im Projektordner `py -3.12 -m venv .venv` ausführen.
2. Abhängigkeiten mit `.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt` installieren.
3. Das Backend mit `.\.venv\Scripts\python.exe -m uvicorn app:app --app-dir backend --reload` starten.
4. In einem zweiten Terminal in `frontend` erst `npm ci`, dann `npm run dev` ausführen.
5. Mit `npm run build` im Frontend bauen und das Backend neu starten, um die gebaute Oberfläche über FastAPI auszuliefern. Lokal liegen SQLite-Daten in `.local`.

Die Vorlage implementiert eine Beispieloberfläche. Geplante Fachfunktionen
stehen in [der Roadmap](docs/roadmap.md). Die Beispiel-App ist für ein
vertrauenswürdiges lokales Netz gedacht und hat noch keine Benutzerkonten.
