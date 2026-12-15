# DKStudio

DKStudio ist eine persönliche Kreativwerkstatt. Eine Beschreibung genügt, um ein
Vorhaben festzuhalten. Die erste Zeile liefert den Titel. Öffne die Idee,
um sie in der Werkstatt zu entwickeln. Über **Idee bearbeiten** änderst du
Titel, Beschreibung, Entwicklungsstand und optional das Titelbild.
Die Suche berücksichtigt auch archivierte Ideen.

- [Vision](docs/vision.md)
- [Architektur und API](docs/architecture.md)
- [Roadmap](docs/roadmap.md)
- [DKRegisseur, Datenmodell und Betrieb](docs/regie.md)

## Ein Projekt filmen

Öffne eine Idee und wechsle zu **DKRegisseur**. Unter **Medien-Inbox**
kannst du schon vor dem ersten Storyboard MP4 und MOV sammeln.
**Neuer Film** verbindet bei Bedarf mehrere Ideen. Lass die Länge offen
oder gib Minuten an. Schreibe unter **Was soll im Film vorkommen?** je Zeile
einen echten Schritt, gerne mit Zeitstand. Bestätigte Gedanken werden
automatisch einbezogen. Wähle **Individuellen Regieplan mit KI erstellen**,
damit die KI selbst Akte, Szenen und Kameraaufgaben plant. Mehrere
kostenpflichtige Anfragen können einige Minuten dauern. Die lokale Vorlage
verwendet allgemeine Muster. Bei einem KI-Fehler erfolgt kein stiller Wechsel.
Wähle **Storyboard vorschlagen**, prüfe die Quests und dann **Film anlegen**.

Mit **Neue Fassung planen** kannst du von einem früheren Plan aus neu
beginnen. Eine neue Fassung erhält eigene Quests. Bestehende Takes bleiben
im bisherigen Film und können aus der gemeinsamen Inbox zugeordnet werden.
Unter **Film bearbeiten** kannst du Projekte ändern, die Geschichte prüfen
und ein ZIP mit Storyboard und zugeordneten Originalen herunterladen.

Öffne einen beliebigen Akt und klappe eine Quest auf. **Zu den Aufnahmen**
springt direkt zum Medienbereich. Wähle eine Aufnahme aus der
Inbox oder lade mehrere Takes zusammen hoch. Bei späteren Fortschritten
**Neuer Drehtermin** wählen. Trage bei Bedarf Aufnahmezeit und Kameranotiz
ein. Den Abschluss einer Quest bestätigst du selbst. Der Stift öffnet
Titel, Reihenfolge, Wiederholung, Referenzbild und Aufnahmevorgaben.
Mit **Aufnahme ansehen** spielst du einen Take direkt in der Quest ab.
Welche Formate funktionieren, hängt vom Browser ab. Der Dateiname führt
zum Originaldownload. Gelöste Zuordnungen lassen das Original in der Inbox.

## In der Werkstatt arbeiten

Öffne eine Idee und schreibe direkt in das Eingabefeld. Mit **Hinzufügen**
oder Strg+Enter speicherst du einen Gedanken im Projektkonzept. Mit **Bild**
oder aus der Zwischenablage kannst du eine Skizze oder ein Referenzbild
einfügen, auch ohne Text. Pro Beitrag ist ein PNG, JPEG oder WebP bis 4 MiB möglich.

Über **Gruppe** vergibst du bei Bedarf einen Namen oder wählst eine bestehende
Gruppe. Mit dem Stift änderst du Text, Bild und Zuordnung. Beim Entfernen
eines Beitrags wird auch sein Bild gelöscht. Die Ausgangsidee bleibt sichtbar,
selbst wenn du die Beschreibung änderst. Frühere Entscheidungen kannst du
weiterhin aufklappen. Speichere deine Eingabe, bevor du die Werkstatt verlässt.

## Optionale KI-Werkzeuge

Die Werkstatt funktioniert ohne KI. Unter **KI-Werkzeuge** kannst du deine
Gedanken zusammenfassen oder ordnen lassen. Für eine technische Frage, die
Vertiefung einer Teilidee oder ergänzende Vorschläge gibst du einen konkreten
Auftrag ein. Erst **KI anfragen** sendet ihn ab.

KI-Entwürfe bleiben auch nach dem Schließen gespeichert. Du kannst sie ändern,
entfernen oder über **Ins Konzept übernehmen** bestätigen. Auch bestätigte
Beiträge tragen dauerhaft die KI-Kennzeichnung.

## Betrieb mit DKHub

DKForge baut das Projekt aus dem vorhandenen Dockerfile und stellt die
PostgreSQL-Verbindung zur Laufzeit bereit. FastAPI liefert die Anwendung und
die API auf Port 8000 aus. `GET /health` prüft auch den Datenbankzugriff.
DKStudio ist für die persönliche Nutzung in einer vertrauenswürdigen Umgebung
ausgelegt und hat keine eigene Benutzerverwaltung.

### KI im laufenden DKForge-Projekt aktivieren

DKForge übergibt dem Container die Datenbankverbindung. Der Chat-Endpunkt
des Hubs ist auf Hub-Aufgaben beschränkt. Für die Werkstatt verwendet das
Backend das in DKHub eingestellte OpenAI-Modell und die Responses API.
Übermittelt werden dein Auftrag, die ursprüngliche und aktuelle Idee,
bestätigte frühere Entscheidungen und Texte aus dem Projektkonzept samt
Gruppennamen und Herkunft. Bilder und unbestätigte KI-Entwürfe bleiben
in DKStudio. Für die Anfragen können Kosten anfallen. Alle
Personen mit Zugriff auf diese Instanz können sie auslösen.

Wenn die KI in DKHub aktiviert und der OpenAI-Schlüssel hinterlegt ist,
auf dem Docker-Host im Projektordner ausführen.

```powershell
py -3.12 scripts/connect_dkhub.py
```

Der Helfer prüft die lokale Docker-Verbindung, Projektkennung, Container-ID,
DKForge-Labels und das Image. Er übergibt nur Aktivierung, Modell und
Schlüssel über die Standardeingabe in den flüchtigen Speicher des Containers.
Die Quelle ist die zentrale `settings.json` im Hub-Verzeichnis oder die mit
`DKHUB_SETTINGS_FILE` angegebene Datei. Danach die Werkstatt neu laden.

**Nach einem Neustart, einer Neuveröffentlichung oder einer Änderung der
Hub-Einstellungen** den Befehl erneut ausführen. Dies gilt auch für automatische
DKForge-Veröffentlichungen. Die Momentaufnahme folgt Änderungen im Hub nicht
automatisch. Zum sofortigen Abschalten in DKStudio ausführen.

```powershell
py -3.12 scripts/connect_dkhub.py --disable
```

## Außerhalb von DKHub

Eine eigene PostgreSQL-Datenbank und eine Rolle mit Rechten zum Anlegen von
Tabellen und Sequenzen bereitstellen. Die fünf Variablen `PGHOST`, `PGPORT`,
`PGDATABASE`, `PGUSER` und `PGPASSWORD` in der Umgebung des Backend-Prozesses
setzen. Das Schema wird beim ersten Datenbankzugriff eingerichtet.

Für KI-Funktionen dem Backend optional eine lesbare `DKHUB_SETTINGS_FILE`
mit den Feldern `enabled`, `openai_key` und `openai_model` zuweisen.
Alternativ `OPENAI_API_KEY` und `DKHUB_OPENAI_MODEL` im Backend setzen.
`DKHUB_AI_ENABLED=0` schaltet die KI aus. Schlüssel bleiben außerhalb
von Quellcode, Build und Frontend.

### Docker Desktop

Im Projektordner mit gesetzten Verbindungsvariablen ausführen. Der Hostname der
Datenbank muss im Container auflösbar sein. Bei PostgreSQL auf dem Windows-Host
ist das unter Docker Desktop üblicherweise `host.docker.internal`.

```powershell
docker build -t dkstudio .
docker run --rm -p 127.0.0.1:8080:8000 --mount type=volume,src=dkstudio-data,dst=/data -e PGHOST -e PGPORT -e PGDATABASE -e PGUSER -e PGPASSWORD dkstudio
```

Für den Betrieb mit KI die Optionen `-e OPENAI_API_KEY -e DKHUB_OPENAI_MODEL`
vor dem Image-Namen ergänzen oder die Konfigurationsdatei schreibgeschützt
einbinden und `DKHUB_SETTINGS_FILE` auf ihren Containerpfad setzen.

Die Anwendung ist unter http://127.0.0.1:8080 erreichbar. Alle Ideen liegen
in PostgreSQL. Videos liegen im dauerhaften Volume unter /data. Die lokale
DKDirector-Erweiterung erkennt das Docker-Label `io.dkforge.media=true`.
Bei einer anderen Hub-Installation muss die Einbindung ebenfalls unterstützt
werden. Ohne Mount bleiben Uploads gesperrt. [Betrieb und Sicherung](docs/regie.md).

### Lokale Entwicklung

Python 3.12 und Node.js 24 verwenden. Im Projektordner starten.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app:app --app-dir backend --reload
```

In einem zweiten Terminal starten.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Vite leitet `/api` und `/health` an Port 8000 weiter. Mit `npm.cmd run build`
das Frontend bauen und FastAPI neu starten, um den Produktionsbuild unter
http://127.0.0.1:8000 zu testen.

## Automatisierte Tests

Die API-Tests benötigen eine PostgreSQL-Testdatenbank mit gesetzten
`PG*`-Variablen und dem Recht, Schemata anzulegen. Jeder Test erstellt ein
eigenes Schema, beschränkt die Verbindung darauf und räumt es wieder auf.
Im Projektordner ausführen.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-test.txt
.\.venv\Scripts\python.exe -m unittest discover -s backend -v
.\.venv\Scripts\python.exe -m unittest discover -s scripts -v
```

Die Python-Tests simulieren den KI-Anbieter und die Docker-Übergabe. Sie
benötigen keinen echten KI-Schlüssel. Playwright verwendet eine simulierte
Studio-API, baut das Frontend und startet die Vite-Vorschau selbst auf
Port 5187. Die Tests laufen in Chromium mit Desktop- und Mobilansicht.

```powershell
Set-Location frontend
npm.cmd ci
npx.cmd playwright install chromium
npm.cmd test
```

Die Regie-Browsertests benötigen eine laufende, isolierte Testinstanz
mit aktuellem Frontend und Medien-Mount. Sie legen Ideen, Filme und Videos an.
Vor dem Test im Frontend-Ordner etwa `$env:DKSTUDIO_TEST_URL='http://127.0.0.1:5190'`
setzen. Dann verwendet Playwright diese Instanz statt der Vite-Vorschau.
Ohne diese Variable überspringt es nur die Regietests.
