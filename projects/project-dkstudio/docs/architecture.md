# Architektur

## Betrieb und DKHub

DKStudio läuft als einzelner Dienst. Im mehrstufigen Docker-Build baut Vite
das React-Frontend mit Node.js 24 und der lokalen Paketkopie `@dkforge/ui`.
Die Python-3.12-Stufe enthält FastAPI, den Build in `/app/static` und
`plan.json`. Uvicorn lauscht auf Port 8000. Oberfläche und API nutzen
denselben Ursprung. Lokal übernimmt Vite das Proxying für `/api` und
`/health`. [Start und Tests](../README.md) beschreiben beide Betriebsarten.

DKForge verwaltet die Projektdatenbank und die zugehörige Rolle auf dem
gemeinsamen PostgreSQL-Server. Psycopg liest `PGHOST`, `PGPORT`, `PGDATABASE`,
`PGUSER` und `PGPASSWORD` über libpq. Zugangsdaten gehören ausschließlich
in die Laufzeitumgebung. Die Anwendung ist für eine einzelne Person in
einer vertrauenswürdigen Umgebung ausgelegt. Es gibt keine Benutzerkonten.

## Ideenwerkstatt

- `frontend/src/main.jsx` enthält die Navigation, Suche und den Schutz vor
  dem Verlassen ungespeicherter Entwürfe. Die Hash-Routen `#/ideen`,
  `#/archiv` und `#/ideen/{id}` funktionieren auch nach einem Neuladen
  ohne zusätzliche Serverregeln.
- `Capture.jsx` erfasst Freitext, optional mit Phase und Titelbild.
  `Library.jsx` zeigt aktive oder archivierte Ideen als Galerie oder Liste.
  Filterung, Sortierung und die Suche in Titel und Beschreibung erfolgen im
  Browser. Nur die bevorzugte Ansicht wird bei verfügbarem `localStorage`
  lokal gespeichert.
- `Workspace.jsx` lädt Idee und Werkstattzustand gemeinsam und steuert
  das Speichern. Der Dialog „Idee bearbeiten“ sendet nur geänderte Felder
  über die Phase-2-API. Das Löschen erfordert eine Bestätigung.
- `Bench.jsx` zeigt die freie Eingabe, gruppierte Beiträge, die Ausgangsidee und separate KI-Entwürfe. Der Dialog für KI-Werkzeuge startet nur auf ausdrücklichen Auftrag eine Anfrage. `Concept.jsx` zeigt den früheren Verlauf.
- `ideas.js` bündelt den API-Zugriff sowie Phase und Bildzuordnung.
  `Controls.jsx` enthält gemeinsame Bedienelemente. `style.css` definiert
  Typografie, Farben und Fokuszustände. `library.css` und `workspace.css`
  ergänzen die jeweiligen Layouts. Die Oberfläche respektiert reduzierte
  Bewegung. Schrift und [Bildmotive](bildmotive.md) werden lokal ausgeliefert.

## Schnittstellen

`backend/app.py` registriert die DKHub-Endpunkte und die Router aus
`backend/ideas.py`, `backend/workshop.py` und `backend/entries.py` vor der statischen Oberfläche.

| Methode und Pfad | Verhalten |
| --- | --- |
| `GET /health` | Prüft die Ideentabelle und liefert bei Erfolg `{"status":"ok"}`. |
| `GET /api/project` | Liefert Name, Beschreibung, Design und Datenbankmerkmale aus `plan.json`. |
| `GET /api/ideas` | Alle Ideen einschließlich Archiv, absteigend nach letzter Änderung und ID. |
| `POST /api/ideas` | Legt eine Idee an und liefert sie mit HTTP 201. Nur `description` ist erforderlich. |
| `GET /api/ideas/{id}` | Lädt eine einzelne Idee für den Arbeitsbereich. |
| `PATCH /api/ideas/{id}` | Ändert mindestens eines der Felder `title`, `description`, `status`, `cover`, `archived` und liefert die aktualisierte Idee. |
| `DELETE /api/ideas/{id}` | Löscht die Idee endgültig und antwortet mit HTTP 204. |
| `GET /api/ideas/{id}/workshop` | Liefert Idee, Ursprung, Revision, Modus, Abschlussstatus, KI-Konfigurationsstatus, offenen Schritt, Verlauf, früheres Konzept und `entries` ohne Bilddaten. Kein KI-Aufruf. |
| `POST /api/ideas/{id}/entries` | Fügt einen eigenen Beitrag zum Konzept hinzu. |
| `PUT /api/ideas/{id}/entries/{entry_id}` | Bearbeitet einen Beitrag oder KI-Entwurf unter Beibehaltung von Herkunft und Bestätigungsstatus. |
| `GET /api/ideas/{id}/entries/{entry_id}/picture` | Liefert das Bild separat mit dem zugehörigen MIME-Typ und `Cache-Control: no-store`. |
| `POST /api/ideas/{id}/entries/assist` | Fordert einen KI-Entwurf an und speichert ihn separat. |
| `POST /api/ideas/{id}/entries/{entry_id}/accept` | Übernimmt einen KI-Entwurf ausdrücklich ins Konzept. |
| `POST /api/ideas/{id}/entries/{entry_id}/remove` | Entfernt einen Beitrag samt Bild. |

### Beiträge und Entwürfe

Der frühere Aktionsendpunkt `POST …/workshop` entfällt. Alle Schreibzugriffe
unter `entries` erwarten die gelesene `revision` und liefern den aktualisierten
Werkstattzustand. Beim Anlegen und Bearbeiten sind `body` (bis 6.000 Zeichen)
und `section` (freier Gruppenname bis 80 Zeichen) optional. Text oder Bild
muss vorhanden sein. `picture` enthält Base64-Daten ohne URL-Präfix.
Der Server prüft Dateisignatur und Größe für JPEG, PNG und WebP bis 4 MiB.
Beim Bearbeiten bleibt ein ausgelassenes Bild erhalten, `null` entfernt es.

Für `assist` legt `tool` den Auftrag fest. Bei `summary` und `structure` ist
`request` optional. Für `technical`, `detail` und `suggest` muss die Person
eine konkrete Frage oder Aufgabe angeben. Die Engine liefert einen einzelnen
Textentwurf. Sie ändert weder bestehende Beiträge noch den Entwicklungsstand.

Fehlende Ressourcen führen zu 404, ungültige Eingaben zu 422 und eine
nicht erreichbare Datenbank zu 503. Eine veraltete Revision führt zu 409.
Die Oberfläche ermöglicht dann das erneute Laden des Stands.

### KI und DKHub

Der lokale Hub verwendet in `backend/settings.py`, `chat_ai.py` und
`forge_plan.py` zentrale OpenAI-Einstellungen und strukturierte Antworten.
Seine Chat- und Planrouten akzeptieren keine frei definierten Werkstattschritte.
DKDirector übergibt Forge-Containern mit PostgreSQL nur die fünf
Datenbankvariablen. DKStudio übernimmt deshalb die Konfiguration auf
Serverseite und nutzt denselben Responses-Endpunkt direkt.

- `backend/engine.py` prüft pro Anfrage die explizite `DKHUB_SETTINGS_FILE`,
  sonst die optionale Momentaufnahme `/dev/shm/dkstudio-ai.json`. Nur
  ohne diese Quellen verwendet es `OPENAI_API_KEY` und `DKHUB_OPENAI_MODEL`.
  Der Modellstandard entspricht DKHub. Eine explizite unlesbare oder
  deaktivierte Datei lässt keine Ausweichkonfiguration zu.
- `scripts/connect_dkhub.py` prüft lokalen Docker-Kontext, Projektkennung,
  laufenden Container, Image und Dienstlabels. Der Helfer setzt die
  Momentaufnahme im Arbeitsspeicher mit Dateirechten 0600. Sie ist nach
  einem Containerwechsel neu zu setzen. Hinweise zum Aktivieren und
  Abschalten stehen in der [README](../README.md).
- Der Modellkontext enthält Auftrag, ursprüngliche und aktuelle Idee,
  bestätigte frühere Entscheidungen mit den gewählten Fassungen sowie
  Konzepttexte mit Gruppe und Herkunft. Bilder, alte KI-Zusammenfassungen,
  offene und übersprungene Schritte sowie unbestätigte Entwürfe bleiben lokal.
- Die Responses API erhält `store: false` und ein striktes JSON-Schema.
  Pydantic validiert genau ein nicht leeres Textfeld mit maximal 6.000 Zeichen.
- Pro Prozess läuft höchstens ein Modellaufruf. Ein belegter Dienst oder
  ein Anbieterlimit führt zu 429, ungültige Antworten zu 502, fehlende
  Konfiguration zu 503 und Zeitüberschreitungen zu 504. Modellaufrufe
  verwenden 45 Sekunden Netzwerk-Timeout und maximal 128 KiB Antwortdaten.
  Für die umfangreichen Regieantworten der Version 2 gilt ein Timeout
  von 150 Sekunden je Anfrage. Der Regiekontext ist in [Regie](regie.md)
  beschrieben.
  Ein KI-Ausfall blockiert weder die Ideenverwaltung noch den Health-Check.

## PostgreSQL

`backend/database.py` richtet beim ersten Datenbankzugriff pro Prozess die
Objekte aus `schema.sql` idempotent ein. Ein transaktionsgebundener Advisory
Lock serialisiert parallele Starts. Fehlgeschlagene Initialisierungen werden
beim nächsten Zugriff erneut versucht. Jede Operation nutzt eine eigene
Verbindung mit Transaktion und parametrisierten Abfragen.

| Feld in `ideas` | Bedeutung |
| --- | --- |
| `id` | Dauerhafte numerische Identität und Schlüssel des Arbeitsbereichs. |
| `title` | 1 bis 100 Zeichen. Fehlt der Titel beim Anlegen, wird die erste Zeile der Beschreibung übernommen und bei Bedarf gekürzt. |
| `description` | Vollständiger Freitext mit 1 bis 2.000 Zeichen. |
| `status` | `spark` (Ideenfunke, Standard), `developing` (In Entwicklung), `concept` (Konzept). Jeder Wechsel ist möglich. |
| `cover`, `cover_selected` | Index 0 bis 5 und Kennzeichen für eine bewusste Auswahl. Ohne Auswahl zeigt die Oberfläche einen neutralen Platzhalter. |
| `archived` | Unabhängig von der Phase. `true` archiviert, `false` stellt wieder her. |
| `created_at`, `updated_at` | Zeitstempel mit Zeitzone, von PostgreSQL gesetzt. |

Phase 2 unterschied automatische und manuelle Bildzuordnungen nicht. Die
Migration behält deshalb die früheren Indizes und zeigt für alle vorhandenen
Ideen zunächst Platzhalter. Die bisherige Sequenz wird nicht mehr verwendet.
Eine eventuell vorhandene `notes`-Tabelle der Vorlage bleibt unangetastet.
Die alten Einträge erscheinen nicht in der Ideenübersicht. `/api/notes`
ist entfernt. Es werden keine Beispielideen angelegt.

### Werkstattzustand und Konsistenz

`idea_workshops` enthält je Idee eine Zeile mit der ersten bekannten
Fassung, Modus, Revision, Abschluss, strukturiertem Konzept und
`through_step`. Bei der Migration wird der aktuelle Stand der Bestandsideen
als Ursprung übernommen. Für neue Ideen entsteht die Zeile in der
Erfassungstransaktion.

`idea_steps` enthält pro Schritt den Modus, das validierte Angebot als JSONB,
Zeitstempel, Zustand und die getrennte Entscheidung als JSONB. Ein partieller
eindeutiger Index erlaubt höchstens einen offenen Schritt je Idee. Ersetzte
Angebote bleiben gespeichert und gelangen nicht als Entscheidungen in den
Modellkontext. Die Zustände heißen `open`, `answered`, `skipped` und
`replaced`. Beim Löschen einer Idee entfernt PostgreSQL alle zugehörigen
Werkstattdaten über Fremdschlüssel mit `ON DELETE CASCADE`.

`idea_entries` ergänzt die bestehenden Tabellen mit `CREATE TABLE IF NOT EXISTS`.
Keine alten Schritte oder Konzepte werden überschrieben. Das aktuelle Konzept
besteht aus bestätigten Beiträgen. Eigene Gedanken haben `tool IS NULL` und
sind sofort bestätigt. KI-Entwürfe haben einen Werkzeugnamen und zunächst
`confirmed = false`. Eine Bearbeitung ändert diese beiden Felder nicht.
Die Gruppe steht direkt am Beitrag. Bilddaten liegen als `bytea` mit separatem
MIME-Typ in PostgreSQL und gehören damit zur Datenbanksicherung.

Die API sperrt bei Änderungen zuerst die Idee und erhöht die Revision.
Das gilt auch für Änderungen über die Phase-2-API. Die KI arbeitet mit
einer Momentaufnahme außerhalb der Datenbanktransaktion. Vor dem Schreiben
prüft der Server die Revision erneut. Eine veraltete Anfrage oder ein
unpassender Zustandswechsel führt zu HTTP 409.

## DKRegisseur

Die Router aus `films.py` und `media.py` liegen ebenfalls vor dem statischen
Mount. `film.sql` läuft direkt nach `schema.sql` in derselben Transaktion.
Die Werkstatt lädt den optionalen Regiebereich über `Director.jsx`.
`QuestLog.jsx` zeigt die Akt-Karten und den Fortschritt. `storytelling.py`
passt Rollen, Aktnamen und Zeitbudgets an die vorhandenen Quellen an.
`film_export.py` schreibt ZIP64-Daten blockweise direkt in die HTTP-Antwort.
`FilmEditor.jsx` bearbeitet die Hierarchie und `Footage.jsx` übernimmt
Upload und Zuordnung. Videos liegen im Dateisystem. Ideen mit Film- oder
Medienreferenzen lassen sich archivieren. Der Löschversuch liefert 409.
[Datenmodell, API, Engine, Grenzen und Deployment](regie.md).
