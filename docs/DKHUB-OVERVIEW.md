# DKHub – Gesamtüberblick und Stand

Stand: 2026-12-13, Branch `main`, 76 Commits, 14 Commits **nicht** auf GitHub (Push war nicht möglich, siehe §10).
Dieses Dokument ist für **ein beliebiges Sprachmodell oder einen Menschen ohne Vorwissen** geschrieben. Es ist in sich abgeschlossen. Am Ende (§14) steht ein fertiger Einstiegs-Prompt.

Legende für Belege: **[echt]** = mit echtem Docker auf dem Zielrechner ausgeführt · **[mock]** = automatischer Test mit simulierten Docker-/API-Antworten · **[nur Code]** = Code vorhanden, nie ausgeführt · **[offen]** = nicht vorhanden.

---

## 1. Wofür DKHub gedacht ist

**Ein privater Server für zu Hause**, auf dem man fertige Web-Apps (z. B. Rezepte, Aufgaben, Training, Notizen, Budget) **installiert, startet, stoppt und gemeinsam mit der Familie nutzt**, mit einer einzigen Oberfläche, die sich am Handy wie eine App anfühlt.

Gedacht für **eine Person, die den Server betreibt** (Admin) und **wenige Mitbewohner** (Mitglieder), nicht für Firmen und nicht für das Internet. Alles läuft im Heimnetz auf **einem** Rechner (Windows-PC oder Raspberry Pi/Linux).

### Zielbild des Betreibers (Anforderungen, wörtlich zusammengefasst)

1. **„Programm herunterladen, Installer starten, danach ist alles zugänglich und verständlich.“**
2. **Möglichst wenig Konfiguration auf der Webseite**; Einrichtung gehört in den Installer.
3. Nach einem Neustart des Rechners läuft alles von selbst wieder (**idiotensicherer Betrieb**).
4. Mit Partnerin/Partner gemeinsam nutzbar (Konten per Einladungslink, später ein Login für alle Apps).
5. Link teilbar (WhatsApp), App aufs Handy-Startbild (PWA), **ohne IP-Adresse** im Link.
6. Später: **Spiele/Software im LAN verteilen**, gemeinsame Daten zwischen eigenen Apps (Video-Workflow), KI-Assistent der den Zustand kennt.
7. Weiterentwicklung des Codes bleibt möglich: **kein „Bauen und Installieren“**, sondern Neustart bzw. Update per Git.

---

## 2. Stand in einem Absatz (ehrlich)

DKHub ist ein **funktionierender, aber unfertiger Prototyp mit überraschend viel Funktionsumfang** (~11 000 Zeilen Produktivcode, ~4 600 Zeilen Tests). Der Kernweg – App aus Docker Hub installieren, starten/stoppen, Daten in Volumes, Backup/Restore, Deinstallieren, Konten, Handy-Ansicht – läuft auf dem Zielrechner (Windows 11 + Docker Desktop) mit acht installierten Apps. **Nicht belegt** sind: Überleben eines echten Rechner-Neustarts, der Linux/Raspberry-Weg, HTTPS, automatische/externe Backups und jeder Weg, **Docker-Apps zu aktualisieren**. Der Code wurde **nie von der CI geprüft** (Push blockiert). Es gibt keinen Anwender außer dem Entwickler.

---

## 3. Architektur

```
Browser / Handy (PWA)
   │  HTTP :80 (Standard 8000)
   ▼
DKHub-Hub  (FastAPI, Python 3.12, 0.0.0.0)          ← backend/
   ├─ liefert die React-Oberfläche (frontend/dist)
   ├─ Kachel-Katalog, Konten, Designs, Einstellungen, KI-Chat, MCP-Client, DKForge-Jobs
   └─ HTTP + geheimes Token (nur Loopback)
        ▼
DKDirector (FastAPI, 127.0.0.1:8765)                ← director/
   └─ ruft die `docker`-CLI per Subprozess → Docker Engine
        ▼
Container der Apps: veröffentlicht auf <LAN-IP>:<fester Port 20000–29999>
   Browser lädt sie direkt (iframe oder neuer Tab), NICHT über den Hub
```

* **Zwei Prozesse**, ein Token verbindet sie. Nur DKDirector berührt Docker.
* **Apps sind unabhängige Container** (`restart unless-stopped`). Ein Absturz von DKHub stoppt sie nicht.
* **Zustand** liegt in JSON-Dateien (kein Datenbankserver für DKHub selbst) und in benannten Docker-Volumes.
* **Frontend**: React 19 + Vite, 36 Komponenten, ~4 500 Zeilen, kein Router, kein TypeScript, Deutsch hartcodiert.

### Wo Daten liegen (Windows: `%LOCALAPPDATA%\DKHub`, Linux: `~/.local/share/dkhub`, oder `DKHUB_DATA_DIR`)

| Pfad | Inhalt | Sensibel |
| --- | --- | --- |
| `hub/apps.json` | Kachel-Katalog (Name, URL, Kategorie, Bild, Reihenfolge) | nein |
| `hub/accounts.json` | Konten, Passwort-Hashes (scrypt), Sitzungs-Hashes, Favoriten je Person | ja (gehasht) |
| `hub/settings.json` | OpenAI-/TypeSafe-Schlüssel (**Klartext**), aktives Design | **ja** |
| `hub/mcp.json` | API-Tokens verbundener Apps (**Klartext**) | **ja** |
| `hub/forge/` | Projekte des Code-Generators DKForge (Quellcode!) | mittel |
| `director/services/*.json` | Dienstdefinition je Dienst (Image, Port, Volumes) | nein |
| `director/backups/` | Volume-Backups (unverschlüsselt, **gleiche Platte**) | ja |
| `director/forge-postgres/` | Passwörter der DKForge-Datenbanken | **ja** |
| Docker-Volumes `dkhub-<id>.<name>` | Daten der Apps | ja |
| `<Projektordner>/.env` | Einstellungen und Admin-Passwort (Klartext) | **ja** |

---

## 4. Funktionsumfang (Inventar)

### 4.1 Oberfläche (Hub-Frontend)
| Funktion | Beleg |
| --- | --- |
| Bibliothek aller Apps als **Raster** (Standard) oder Reihen mit Pfeilen; Kategorien, Suche, Favoriten, „Zuletzt geöffnet“, Hervorhebung „Weitermachen“ | [mock] Playwright |
| Apps **im Hub** (iframe, bis 4 Fenster) oder neuer Tab; Deep-Links `/<route>` | [mock] |
| TV-Modus (Pfeiltasten-Navigation), Einführungs-Tour | [mock] |
| Kachel hinzufügen/bearbeiten/löschen/sortieren (Drag), Kachelbild-Upload, Beschreibung per KI-Analyse einer Webseite | [mock] |
| Design-Studio: 4 Themes + eigene (manuell oder KI-Entwurf) | [mock] |
| **Konto**: erstes Admin-Konto, Personen per **Einladungslink** (`/einladung/<Code>`, WhatsApp-Knopf), Rollen Admin/Mitglied, Passwort ändern, **Favoriten pro Person** | [mock] + API-Tests |
| **PWA**: Manifest, Icons, iPhone-Startbild-Tags, Service Worker (nur Offline-Hinweis; wirkt nur über HTTPS/localhost) | [mock] |
| Handy: 2-Spalten-Raster, Navigation als seitliche Schublade | Screenshot |

### 4.2 Dienste-Verwaltung („Dienste“, nur Admin)
| Funktion | Beleg |
| --- | --- |
| Docker-Hub-Suche, Image prüfen (Port, Volumes, Variablen), **Installieren** (fester Port, Volumes, Variablen, `INSECURE_COOKIES`-Vorschlag), Wiederholung ohne Duplikat (`install_id`) | [echt] |
| **Compose-Import** (eine `docker-compose.yml` einfügen → Formular; nur 1 Container, keine DB-Sidecars) | [mock] |
| 2 geprüfte **Vorlagen** (LiftTrace, NutriTrace) | [mock] |
| Starten/Stoppen, Status „Bereit/Antwortet nicht/Startet nicht/Port belegt/Start fehlgeschlagen“, Logs (Geheimnisse best-effort maskiert) | [echt]/[mock] |
| Einstellungen ändern (Container neu erstellen, Daten außerhalb von Volumes → Zustimmung, alter Container bleibt) | [mock] |
| **Deinstallieren** (Daten behalten/löschen mit Namensbestätigung), „Zurückgelassene Daten“, Kacheln ohne Dienst | [echt] |
| **Daten in Volumes übernehmen** („adopt“) für Apps, die Daten im Container speichern | [echt] + live an 3 Apps |
| **Backup** (Dienst gestoppt, tar je Volume, Prüfsummen), **Restore** in neue Volumes, **Aktivieren** (mit Sicherheits-Backup) | [echt] |
| Pro Dienst „Mit dem Server starten“ (`docker update --restart`) | [mock] |
| **Server-Bereich**: Docker-Status, „Docker starten“, „Docker reparieren“ (hängendes Docker Desktop), DKHub-Autostart-Schalter | [echt] (Start/Stopp von Docker) |
| Automatische Reparatur nach Absturz mitten in Änderungen (`-alt-`/`-rollback`-Container), Nachstart bei fehlender LAN-IP nach dem Booten | [mock] |
| **DKForge**: Idee → KI-/manueller Plan → generiertes Projekt (React+FastAPI+SQLite/Postgres) → Docker-Build → Start → Kachel; Auto-Veröffentlichung bei Quelländerung; geteilte PostgreSQL mit Rolle/DB je Projekt; `pg_dump` | [echt] früher (nicht in diesem Durchlauf) |

### 4.3 Assistent / KI
Vier Modi im selben Chat: **Lokal** (Suche/Navigation im Browser, ohne Cloud) · **KI-Chat** (TypeSafe „Jev“ wählt eine von 11 festen Absichten; optional OpenAI antwortet mit JSON-Schema) · **Meine Apps** (OpenAI ruft **lesende** MCP-Werkzeuge verbundener Apps, z. B. LiftTrace) · **WebMCP** (7 Hub-Werkzeuge im Browser). Alles [mock]; **nie gegen echte Anbieter getestet**. Der Assistent kennt nur Katalogtexte, **nicht** den Dienstzustand.

### 4.4 Installation & Betrieb
| Weg | Beleg |
| --- | --- |
| Windows: `Install-DKHub.cmd` → Fenster-Assistent (prüft Python/Node/Git/Docker, winget-Installation, `.env`, Pakete, Autostart, Startmenü) | Layout gerendert + stiller Lauf in Kopie [echt]; Fenster nie interaktiv durchgeklickt |
| Windows: **Taskleisten-Symbol** (Status, Start/Stopp/Neu starten, Updates, Logs) | Prozess läuft [echt]; Aussehen **nicht gesehen** |
| Windows: Aufgabenplanung „DKHub“ (bei Anmeldung) + Überwacher-Schleife, Log-Rotation | Absturz-Neustart [echt] in Kopie |
| Linux/Raspberry: `./install.sh` → git/Node 24/Docker/Python 3.12 via uv/`.env`/systemd-Dienst/Befehl `dkhub` | Funktionen in Git Bash [mock]; **nie auf Linux/Pi gelaufen** |
| `start.ps1` / `start.sh`: installieren+bauen nur bei geänderten Abhängigkeiten, **Start ohne Internet**, Datenmigration, Port-Konflikt-Meldung | [echt] |
| Updates: Git `fetch` + nur Fast-Forward, verweigert bei lokalen Änderungen | [echt] (nur „aktuell“) |

---

## 5. Wo konfiguriert wird (wichtig für das Ziel „wenig Web-Konfiguration“)

| Ort | Was dort einzustellen ist |
| --- | --- |
| **Installer / `.env`** | Admin-Passwort (Notfall + Ersteinrichtung), LAN-IP (`DKDIRECTOR_BIND_IP`), Port, `DKHUB_NO_AUTH`, `DKHUB_ENABLE_DIRECTOR`, optional `DKHUB_PUBLIC_HOST`, `DKHUB_DATA_DIR`, KI-Schlüssel (alternativ im Web) |
| **Web: Konto** | Admin-Konto, Personen einladen, Passwort, Rollen |
| **Web: Dienste → Server** | Docker starten/reparieren, Autostart-Schalter |
| **Web: Dienste → Neuer Dienst** | Image, Tag, Port, Volumes, Variablen je App (anspruchsvoll für Laien) |
| **Web: Einstellungen** | KI-Schlüssel/Modelle, Design-Studio, Tour |
| **Web: pro Kachel** | Name, URL, Kategorie, Route, Bild, Beschreibung |
| **Nur von Hand** | HTTPS, Backup-Ziel, Namen im Netz, Firewall, Docker-Autostart, Windows-Auto-Anmeldung |

---

## 6. Sicherheitsmodell (Ist)

* **Vertrauenswürdiges Heimnetz, nur HTTP.** Passwörter und Sitzungs-Token laufen im Klartext durchs WLAN.
* **Privilegierte Aktionen** (Docker, KI-Schlüssel, Seiten-Analyse, DKForge, MCP-Verbindung) verlangen **immer** einen Admin (Sitzung oder Admin-Passwort aus `.env`), auch bei `DKHUB_NO_AUTH=1`. Alles andere (Kacheln, Themes, Chat) kann offen sein.
* Konten: scrypt-Hashes, Sitzungs-Token gehasht, 90 Tage, in **localStorage** (bewusst kein Cookie, weil Cookies an alle Ports desselben Rechners gingen). Sperre: 5 Fehlversuche/5 Min je Gerät. Kein Passwort-Zurücksetzen, keine 2FA/Passkeys.
* Docker-Zugriff nur im Director (Loopback + Token); keine Bind-Mounts, kein `--privileged`, kein `docker.sock` für Apps (Compose-Import verwirft ihn). Hilfscontainer für Backups: ohne Netz, read-only.
* **Keine Netz-Isolation zwischen Apps** (Standard-Bridge). Iframes ohne `sandbox`. Geheimnisse (KI-Schlüssel, MCP-Tokens, App-Variablen in `docker inspect`) im Klartext. Backups unverschlüsselt.
* Linux-Dienst läuft unter dem Benutzer in Gruppe `docker` (Hub hat damit indirekt Docker-Rechte); strengere Variante mit getrennten Benutzern ist nur dokumentiert (`deploy/linux`).

---

## 7. Daten und Wiederherstellung (Ist)

* Volume-Backups nur bei **gestopptem** Dienst; Restore schreibt in **neue** Volumes, „Aktivieren“ kopiert ins Original nach Sicherheits-Backup. Mit echtem Docker bis zum laufenden Dienst belegt.
* **Es fehlt:** automatischer Zeitplan, Aufbewahrung/Löschen, **Kopie auf anderen Datenträger**, Verschlüsselung, Backup von Konten, MCP-Tokens, Dienstdefinitionen und DKForge-Quellcode (die Kommandozeile `backup_cli --config` sichert nur Katalog, Bilder, Einstellungen und `.env`; nichts davon im Hub-UI), **PostgreSQL-Restore**, Container-Variablen (Geheimnisse der Apps) im Backup, Image-Digests.
* → **Totalausfall der Festplatte ist nicht wiederherstellbar.** „Daten wiederherstellbar“ gilt nur für einzelne Volumes auf derselben Platte.

---

## 8. Tests und Verifikation (Realität)

| Ebene | Anzahl | Aussagekraft |
| --- | --- | --- |
| Backend pytest | 89 | API/Logik, Docker/Netz simuliert |
| Director pytest | 65 (+7 echte Docker-Tests übersprungen) | Docker per Attrappe; die 7 liefen einmal lokal **[echt]**: 13 bestanden, 2 DKForge-Tests übersprungen |
| Frontend Unit | 18 | reine Logik |
| Playwright e2e | 54 | **alle APIs simuliert** (`page.route`), echte Browser |
| Echte Abnahme auf dem Zielrechner | manuell, einmalig | Installieren/Öffnen/Stoppen/Starten, Docker-Neustart, Restore+Aktivierung, Hub-/Director-Neustart |
| **CI (GitHub Actions)** | definiert, **nie gelaufen** mit diesem Code | Push blockiert |
| Rechner-Neustart / Stromausfall | **nie getestet** | |
| Linux / Raspberry Pi | **nie getestet** | |

---

## 9. Offene Stellen (nach Wirkung sortiert)

**A. Blockiert das Ziel „Download → läuft von selbst → sicher“**
1. Autostart auf dem Zielrechner **nicht eingeschaltet**; Windows Home startet erst **nach Anmeldung**; Docker-Desktop-Autostart aus. Nach einem Neustart ist DKHub aus, bis jemand etwas tut.
2. **Backups**: siehe §7. Kein Schutz gegen Plattenausfall.
3. **Updates der Apps fehlen komplett** (kein „neue Version“, Tag meist `latest`, kein Digest, kein Rollback). Nur DKHub selbst lässt sich per Git aktualisieren.
4. **Erster Start ist zwei Geheimnisse**: Admin-Passwort in `.env` (vom Installer erzeugt, muss gefunden werden) **und** danach Konto im Browser anlegen.
5. **Code nie auf GitHub / nie von CI geprüft.**

**B. Verlässlichkeit**
6. Kein **Gesundheitsmodell** über „antwortet mit irgendeinem HTTP-Status“ hinaus; keine Neustart-Aktion; keine Diagnose-Seite (Platz, Neustarts, letzte Backups, KI/MCP-Erreichbarkeit); kein Betriebsprotokoll.
7. Mehrere Speicher für „was ist installiert“ (Kachel, Docker-Labels, Dienstdefinition, MCP-Speicher, DKForge-Zustand), verbunden nur über Namenskonvention; **Abgleich** nur teilweise (Backfill, verwaiste Kacheln sichtbar).
8. Apps ohne Volume speichern im Container (3 von 4 wurden per „adopt“ migriert; 3 alte Container liegen als stille Sicherung herum, ohne UI).
9. Nicht-Root-Images + leere Volumes (`volume-nocopy`) können beim ersten Schreiben scheitern **[nur Code]**.
10. Keine Mehr-Container-Apps (App + Datenbank), außer DKForge+Postgres.
11. Vorschau-Kacheln laden **jede App live im iframe** → schwer für Handy/Akku/Netz.

**C. Netz, Namen, HTTPS**
12. **Link nur mit IP** möglich; Name über Fritzbox scheiterte an DNS-Einstellungen von Geräten. Nötig für Teilen, Messenger-Verlinkung, HTTPS-Zertifikat. Entscheidung offen (§12).
13. **Kein HTTPS** → Android-PWA nur Verknüpfung; Apps die HTTPS verlangen (z. B. Actual Budget) funktionieren nicht; kein Single Sign-On (OIDC braucht HTTPS); `INSECURE_COOKIES` nötig.
14. Zeigt der Browser DKHub unter `localhost`, verwerfen Apps das Anmelde-Cookie (Hinweis in der Kachel).

**D. Konten und KI**
15. Kein Passwort-Reset, keine Passkeys, nur 2 Rollen; Favoriten pro Person, **Verlauf noch pro Gerät**; „Meine Apps“-Tokens gelten **hubweit**, nicht pro Person.
16. KI nie gegen echte Anbieter getestet; Schlüssel im Klartext; kein Gateway, kein Modell-Register.

**E. Plattform**
17. Linux/Raspberry **ungetestet** (ARM-Images, apt/uv/NodeSource, systemd). Taskleisten-Symbol nur Windows.
18. Zukunftsfunktionen **nicht begonnen**: Dienst-Registry/Manifest, geteilte Medien mit Freigaben, Dienst-Identitäten, MCP-Freigabe/Audit, Spiele-/Software-Verteilung im LAN, App-Katalog mit Ein-Klick-Installation.

---

## 10. Betriebszustand des Zielrechners (anonymisiert, zuletzt geprüft 2026-12-13)

Windows 11 Home, Docker Desktop (WSL2), **acht Apps** (Werkzeuge, Aufgaben, Training, Ernährung, Gewohnheiten, Schallplatten-Sammlung (DKForge+Postgres), Rezepte, Budget). DKHub läuft als versteckter Überwacher-Prozess, **vom Entwickler gestartet, nicht per Autostart**. `DKHUB_NO_AUTH=1` (Kacheln offen, Docker/Schlüssel geschützt). Noch **kein Konto** angelegt. Git-Push wird von GitHub mit 403 abgelehnt (falsches angemeldetes Konto) → lokal 14 Commits Vorsprung.

---

## 11. Kandidaten für Überengineering / Doppelungen (Hypothesen zum Prüfen)

Die folgenden Punkte sind **meine Vermutungen**, keine Befunde. Bitte hinterfragen.

1. **Vier Assistenten-Modi, zwei KI-Anbieter, WebMCP** für einen Heim-Hub. Wird das gebraucht? Was bleibt, wenn man nur „Suche/Navigation lokal“ behält?
2. **DKForge** (KI-Planer, Projektgenerator, Auto-Release, geteilte Postgres) ist ein eigenes Produkt im Produkt. Überschneidet sich mit „App installieren“ und mit dem Plan, Apps selbst zu schreiben.
3. **Design-Studio** (4 Themes, KI-Themes, Editor) – kosmetisch, ~300 Zeilen + Tests.
4. **Viele UI-Modi**: Raster, Reihen, TV-Modus, Spotlight, Tour, Mehrfenster (bis 4), Favoriten, Verlauf.
5. **Vier Speicher** für den Dienstbestand (s. §9.7) – wäre ein einziger Dienst-Datensatz einfacher?
6. **Zwei Authentifizierungswege**: Admin-Passwort-Header (mit „NO_AUTH“-Sonderfällen und einer eigenen MCP-Regel) **und** Konten/Sitzungen. Könnte alles auf Konten laufen?
7. **Hub und Director als zwei Prozesse** mit Token. Sinnvoll als Rechtetrennung (Linux, strenge Variante) – auf Windows mit einem Benutzer nur Aufwand?
8. **Docker per CLI-Subprozess** mit String-Parsing statt SDK.
9. **Mindestens sieben Start-/Überwachungswege**: `start.ps1`, Überwacher-Schleife, Aufgabenplanung, Taskleisten-Symbol, VBS-Starter, Installer-Assistent, systemd (zwei Varianten) + `dkhub`-Befehl.
10. **Zwei Backup-Oberflächen** (CLI mit Konfigurationsdateien, API nur Volumes) plus separater `pg_dump`, plus „Aktivieren“-Schritt.
11. **Zwei Installer** (PowerShell-Fenster, Bash) und zusätzlich automatische Installation in `start.*`.
12. **Dokumentation**: README (lang, Deutsch), `docs/` (3), `docs/audit/` (9 englische Berichte, teils überholt), `deploy/*/README` – Doppelungen und veraltete Stellen.
13. **Vorlagen für nur zwei Apps** hartcodiert (`recipes.py`), während ein allgemeines Manifest-Konzept (Audit §05) nicht gebaut ist.

---

## 12. Entscheidungen, die der Betreiber treffen muss

1. **Name/HTTPS**: eigene Domain, DuckDNS, oder vorerst IP? (Wirkt auf Teilen, Android-PWA, SSO, Actual Budget.)
2. **Zielplattform dauerhaft**: Windows-PC (Anmeldung nötig) oder Raspberry Pi/Linux (Dienst ohne Anmeldung)?
3. **Backup-Ziel**: NAS, USB-Platte, Cloud? Verschlüsselung?
4. **Umfang der KI**: behalten, reduzieren, entfernen?
5. **Spiele-/Software-Verteilung**: Plattformen (Steam, GOG, eigene Installer), Laufwerk, SMB vs. Web-Dateiserver vs. Steam-LAN-Cache.
6. **DKForge** weiterführen oder auslagern?
7. **Katalog statt Docker-Hub-Suche**: ein kuratierter Ein-Klick-Katalog (mit Vorlagen) für Laien?

---

## 13. „Idiotensicher“ – Soll-Ablauf gegen Ist

| Schritt des Soll-Ablaufs | Ist |
| --- | --- |
| 1. Download (ein Paket/Release, kein Git-Wissen) | Git-Klon nötig; **kein Release-Paket** |
| 2. Installer starten, fehlende Voraussetzungen werden installiert | Windows-Assistent + Linux-Skript vorhanden; **Reboot-/WSL-Fälle nicht behandelt** |
| 3. Browser öffnet sich mit einer **einzigen** Ersteinrichtung (Konto) | Passwort in `.env` **plus** Konto im Browser; Browser öffnet nur optional |
| 4. Apps aus einem Katalog mit einem Klick | Docker-Hub-Suche + Formular; 2 Vorlagen |
| 5. Partner einladen, Link per Messenger | Einladungslink vorhanden; Verlinkung in WhatsApp **ungeprüft** |
| 6. Neustart des Rechners → alles wieder da | **nicht belegt**, Autostart aus |
| 7. Automatische Backups auf anderen Datenträger | **fehlt** |
| 8. Updates mit einem Klick, mit Rückweg | DKHub-Update ja; **App-Updates fehlen** |
| 9. Verständliche Fehlermeldungen, Diagnose-Seite | gute deutsche Meldungen im Dienste-Bereich; **keine Diagnose-Seite** |
| 10. Sicher im Heimnetz | HTTP, Klartext-Geheimnisse, keine App-Isolation |

### Konkrete Härtungsliste (Vorschlag)
1. Autostart standardmäßig an; **ein** Nachweis-Test „Neustart“ im Installer-Abschluss (Ergebnis zeigen).
2. Erste Einrichtung als **einzelne Seite** (Konto), Admin-Passwort aus `.env` nur als Notfall; Browser öffnet automatisch.
3. Automatisches Backup (Zeitplan, Aufbewahrung, **externes Ziel**, Verschlüsselung) + PostgreSQL-Restore + Konten/Einstellungen mitsichern + Restore-Probe.
4. App-Update mit Digest-Pinning, Sicherung vorher, Rollback.
5. Diagnose-Seite + Betriebsprotokoll + Plattenplatz-Warnung + Neustart-Zähler.
6. HTTPS und Namen (nach §12.1).
7. Netz-Isolation je App, Iframe-`sandbox`, Geheimnisse verschlüsselt ablegen.
8. CI grün (Push), echte-Docker- und Offline-Start-Jobs; Linux/Pi-Lauf auf echtem Gerät.
9. Release-Paket (ZIP/Installer) statt Git-Klon für Endanwender; Git nur für Entwickler.
10. Doppelungen aus §11 bereinigen, bevor weitere Funktionen dazukommen.

---

## 14. Einstiegs-Prompt für ein anderes Sprachmodell (kopieren)

> Lies das beigefügte Dokument „DKHub – Gesamtüberblick und Stand“ vollständig. Es beschreibt ein privates Heimserver-Projekt (Hub + Docker-Verwaltung) und sein Zielbild: *„Download, Installer starten, danach läuft alles verständlich und von selbst; Konfiguration nur beim Installieren, nicht auf der Webseite.“*
> Aufgaben, in dieser Reihenfolge:
> 1. Nenne die **fünf größten Abweichungen** zwischen Ist-Stand und Zielbild und begründe sie mit Stellen aus dem Dokument.
> 2. Prüfe §11: Welche Punkte sind **tatsächlich überflüssig oder doppelt**? Schlage vor, was **entfernt, zusammengelegt oder verschoben** wird, und was es spart.
> 3. Welche Funktionen **fehlen**, damit eine fremde Person ohne Hilfe starten kann? Sortiere nach Wirkung/Aufwand.
> 4. Ordne die **Härtungsliste** (§13) in eine Reihenfolge mit Abhängigkeiten und nenne je Schritt ein überprüfbares Abnahmekriterium.
> 5. Stelle mir **höchstens fünf Rückfragen**, deren Antworten die Reihenfolge ändern würden (siehe §12).
> Behandle Aussagen mit **[nur Code]** oder **[mock]** als unbewiesen. Erfinde keine Funktionen, die nicht im Dokument stehen; kennzeichne Annahmen.

---

## 15. Karte des Quellcodes

| Pfad | Zweck |
| --- | --- |
| `backend/main.py` | Hub-API: Katalog, Director-Proxy, Einstellungen, statische Auslieferung |
| `backend/accounts.py` | Konten, Einladungen, Sitzungen, Favoriten |
| `backend/admin_auth.py` | Admin-Passwort/Origin-Prüfung, „privilegiert“ vs. „normal“ |
| `backend/chat_ai.py`, `chat_routing.py`, `mcp_*.py`, `page_analysis.py`, `themes.py`, `settings.py` | KI-Funktionen, Designs, Schlüssel |
| `backend/forge*.py`, `backend/forge_template/` | DKForge |
| `director/main.py` | Docker-Verwaltung (Install, Start/Stopp, Konfig, adopt, Logs, Forge-Runtime) |
| `director/service_data.py`, `backups.py`, `volumes.py`, `backup_cli.py` | Definitionen, Backups, Volumes |
| `director/lifecycle.py`, `host.py`, `migrate_data.py`, `data_paths.py` | Deinstallation, Reparatur, Docker/Autostart, Datenmigration |
| `frontend/src/` | Oberfläche (React); `director/` = Dienste-Bereich, `assistant/` = Chat, `forge/` = DKForge |
| `frontend/e2e/`, `frontend/tests/` | Playwright bzw. Unit-Tests |
| `deploy/windows/`, `Install-DKHub.cmd` | Installer-Assistent, Symbol, Autostart |
| `deploy/linux/`, `install.sh` | Linux/Raspberry-Installer, systemd |
| `start.ps1`, `start.sh`, `scripts/fingerprint.py` | Start, Offline-Start, Installieren bei Änderung |
| `docs/audit/` | Früherer 9-teiliger Audit (englisch, Stand 27.11./01.12.); Backlog-IDs (REL-, LIFE-, DATA-, SEC-…) |
