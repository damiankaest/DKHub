# Phase 4 · Architekturentscheidung

DKRegisseur bleibt Teil von Workspace, FastAPI und der vorhandenen Datenbank.
Meine Ideen. Meine Erlebnisse. Meine Geschichte. DKRegisseur unterstützt das Filmhandwerk.

1. Ideen bleiben die Projekte. Eine Zuordnungstabelle verbindet sie mit Filmen.
   Die Migration ergänzt Tabellen unter dem bestehenden Start-Lock.
2. Die Werkstatt liefert bestätigte Texte. Die Regie schlägt einen Plan vor,
   den erst die Übernahme als Film mit eigenem Versionszähler speichert.
   Ein lokaler Regelpfad bleibt ohne Anbieter verfügbar.
3. Der Editor speichert geordnete Akte, Szenen und Quests gemeinsam in einer
   Transaktion. Stabile Schlüssel halten Aufnahmen bei Umstellungen am selben
   Ziel. Das ist bei persönlichen Filmplänen einfacher als viele Einzelanfragen.
4. Eine Aufnahme ist ein Ereignis mit beliebig vielen Takes. Zuordnungen sind
   unabhängig vom Speicherort und der Erzählposition. Originale bleiben in
   der Projektablage. Ein späterer Schnittplan kann ihre IDs referenzieren.
5. Tests verwenden ein eigenes PostgreSQL und separate Medienpfade. Eine
   Veröffentlichung setzt eine gesicherte Datenbank und einen dauerhaften
   Mount voraus.

## Datenmodell und API

| Tabelle | Aufgabe |
|---|---|
| films, film_projects | Titel, Zielsekunden, Revision und geordnete n:m-Verknüpfung zu ideas |
| film_runs | Erstanalyse einschließlich Textquellen, Revisionen, Regelversion, Score und Profil als JSONB |
| film_acts, film_scenes | Elternschlüssel, Titel, Position ab null und Aktzweck |
| film_quests | Szene, Position, Status, Priorität, Intervall in Tagen, Roh- und Schnittsekunden, Parallelkennzeichen und strukturierte Anweisung mit Prinzipien |
| film_events | Drehtermin pro Quest, Zeitpunkt mit Zeitzone und freie Meilenstein- oder Kameranotiz |
| film_media | Projekt, UUID, Originalname, Größe, Uploadstand, Aufnahmezeit und Dauer soweit lesbar |
| film_takes | n:m zwischen Drehtermin und Original. Ein Take verweist auf eine Datei |

Die aktuelle Bildreferenz verweist über die Beitrags-ID auf ein bestätigtes
Werkstattbild. Wird es dort entfernt, verschwindet es aus der Quest.
Der Verlauf in film_runs enthält frühere Projekttexte auch nach Bearbeitung.
Medien und Filmbezüge schützen das Projekt vor dem Löschen. Auch begonnene
Uploads zählen als Bezüge. Keine alten Tabellen werden entfernt.

| Pfad unter /api | Funktion |
|---|---|
| GET films?project=ID | Produktionen der Idee |
| POST films/preview | Projekte, Titel, optionale Zielsekunden und KI-Wahl liefern einen ungespeicherten Entwurf |
| POST films | Übernahme mit Projekt-Revisionen und Analyse |
| GET und PUT films/ID | Plan lesen oder mit Revision speichern. Bei Löschungen enthält removed die entfallenden Quest-IDs |
| POST films/ID/suggest | Einzelne Anweisung und Einfügeposition vorschlagen |
| POST films/ID/review | Gezielte Vorschläge für offene Aufgaben ohne Aufnahmen |
| GET media?project=ID | Projekt-Inbox. Mit zusätzlichem film=ID alle beteiligten Projekte |
| POST media | Upload für project, name und size beginnen |
| PUT media/UUID?offset=N, GET media/UUID/offset | Block anhängen oder bestätigten Stand lesen |
| GET media/UUID/original | Original als Download |
| POST media/UUID/takes | Bestehendes oder neues Ereignis einer Quest verknüpfen |
| DELETE media/UUID/takes/ID | Nur Zuordnung lösen. Leere Termine entfallen |
| PUT films/ID/projects | Projektliste mit Filmrevision ändern. Vorhandene Takes bleiben auch beim Entfernen eines Projekts zugeordnet |
| POST films/ID/audit | Aktuelle Quellen gegen den Plan prüfen, optional mit KI |
| GET films/ID/export | ZIP64 mit Storyboard.json und zugeordneten Originalen |
| DELETE media/UUID/partial | Ausschließlich einen unvollständigen Transfer verwerfen |

## Individuelle KI-Regie in Version 2.0

Für KI-Vorschläge liest `films.py` pro Projekt die aktuelle und ursprüngliche
Idee, die bestätigten Beiträge einschließlich Gruppen und Herkunft, die
gewählten früheren Antworten und die frühere Konzeptzusammenfassung.
Letztere dient der Orientierung. Nutzerentscheidungen haben Vorrang.
Bildinhalte, Videos, ungewählte Optionen und unbestätigte Entwürfe bleiben
lokal. Bei reinen Bildbeiträgen kennt das Modell nur die Metadaten.

`filmmaker.py` beauftragt das Modell mit einer zusammenhängenden Dramaturgie.
Outline enthält Analyse, Akte, Szenen und konkrete Bildaufgaben mit Quellen,
Priorität, Zeitbedingungen und geplanter Schnittzeit. Danach erhält das Modell
jeweils bis zu acht Aufgaben mit Projektkontext und Gesamtübersicht.
Setups liefert Kameraposition, Höhe, Bildaufbau, Bewegung, Ton, Licht,
Modus, Begründung und Rohzeit. Diese Aufrufe dürfen bis zu 150 Sekunden pro
Anfrage dauern. Der Server prüft Struktur, Referenzen, Vollständigkeit,
Wiederholungen, Zeitangaben und die Zuordnung der Kameraanweisungen.
Die bestehende Zeitrechnung und die Tabellen für Akte, Szenen und Quests
bleiben erhalten. Die UI zeigt gerundete Zeitspannen um die gespeicherten
Planwerte. Es gibt keinen automatischen Wechsel zur lokalen Vorlage.
Eine gültige Quellenreferenz allein garantiert keine semantische Korrektheit.

Der Parameter `?play=true` am Original-Endpunkt liefert MOV oder MP4
zur Inline-Wiedergabe mit Unterstützung für Bereichsanfragen. Das Original
bleibt unverändert. Eine Konvertierung findet nicht statt.

## Lokale Vorlage und frühere Regie in Version 1.1

Die ausführbaren Bibliotheken stehen in [patterns.py](../backend/patterns.py).
Diese Namen sind interne Arbeitsbegriffe. Alle Zeitwerte sind redaktionelle
Startwerte. Das Profil enthält Humor 80, Inszenierung 20, Planung 20,
Bildsprache 85, Selbstironie 85 und Storytelling 65. Die KI erhält das Profil.
Die Bildsprache beeinflusst zusätzlich die lokale Auswahl optionaler Details.

Die lokale Analyse erkennt Schlüsselwörter. Die optionale KI klassifiziert
jede Textquelle nach Merkmalen und Zeitstand und trennt Annahmen und offene
Fragen. Grundlage sind aktuelle Titel, Beschreibungen, bestätigte Gedanken
und ausgewählte Antworten sowie ergänzende Filmnotizen. Frühere Fassungen,
unbestätigte KI-Texte und reine Bildbeiträge werden nicht als neue Ereignisse
ausgewertet. Bilder und Videos bleiben lokal. Bei der
Überarbeitung werden auch Aufgaben und Schwerpunkt an OpenAI übermittelt.
Projekttexte sind keine Belege für den tatsächlichen Verlauf eines Drehs.

Die Summe der Gewichte je erkanntem Merkmal bestimmt das führende Muster.
Bei Gleichstand gilt die Reihenfolge in STORIES. Lernreise, langfristige
Entwicklung, Experiment, Prototyp, Veränderung, Problem und Ansatz, Prozess
und Beobachtung haben unterschiedliche Etappen. Vergleich, Fortschritt
und Test können die Grundstruktur ergänzen.

| Aufnahmemuster | Einsatz und Rollen |
|---|---|
| Establishing, Before-After | Einstieg, optionaler Überblick und bei Veränderungen ein zeitkritisches Ausgangsbild |
| Process, Learning-Journey, Continuity | Handlung oder Übung, optionale Details, räumlicher Anschluss und Zwischenstand |
| Explanation, Problem-Solution | Nicht Sichtbares erläutern und belegte Schwierigkeiten dokumentieren |
| Progress, Montage | Wiederkehrender Vergleich und optionale Verdichtung langer Abläufe |
| Reveal, Comparison, Function-Test | Erreichten Stand präsentieren, Gegenbild oder echten Versuch zeigen |
| Reaction, Archive | Freiwillige Reflexion und Rückschau auf abgeschlossene Vorgänge |

KNOWLEDGE verbindet Einsatz und Begründung zu Dramaturgie, visuellem
Erzählen, Einstellungsgröße, Perspektive, Bewegung, Komposition, Licht,
Ton, Kontinuität, Montage, B-Roll, Dokumentation, Tempo, Spannung und
Vergleich. SHOTS referenziert die Prinzipien. Eine fachliche Grundlage
für die räumliche Orientierung und Bildanschlüsse ist Tom Barrance,
[Continuity](https://learnaboutfilm.com/film-language/sequence/).
Die übrigen Kurzregeln sind praktische Empfehlungen.

Die Planung summiert je Szene die nicht übersprungenen Hauptbilder.
Parallelbilder verlängern die Szene nicht. Akt- und Filmzeit ergeben sich
aus den Szenen. Je nach Ziel interpoliert die Planung zwischen Untergrenze,
Empfehlung und Obergrenze jeder Aufnahmeart. Für eine Handlung sind das
12, 45 und 130 Sekunden, für eine Erklärung 10, 32 und 90 Sekunden.
Bei einem einzelnen knappen Motiv ohne Prozessangaben bleibt die Empfehlung
stehen. Fragen im Entwurf helfen, fehlende Inhalte zu ergänzen.
Die Rohvorgabe beträgt anfangs das Dreifache der Schnittzeit. Abweichungen
über 15 Prozent, doppelte Titel, fehlende Hauptbilder, überlange Zusatzbilder,
knappe Rohzeit und offene kritische Momente erzeugen Hinweise. Tatsächliche
Dauern stehen pro Datei. Die Planung bildet keine Schnitt-Timeline ab.

## Speicher, Sicherung und Veröffentlichung

Lokal ist der Standard `.local/media`, im Image `/data/media`.
`DKSTUDIO_MEDIA_DIR` kann direkt auf einen dauerhaften Ordner zeigen.
Bei explizitem Pfad ist der Betreiber für den Mount verantwortlich.
Ohne expliziten Pfad prüft die Anwendung unter Docker das Volume bei /data.
Im Windows-Beispiel ersetzt folgender Mount die Volume-Option aus der README.
Den Hostordner vorher auf einem gesicherten Laufwerk anlegen.

```powershell
--mount "type=bind,source=D:\DKStudio,target=/data"
```

Auf dem Schnittrechner liegt das Original dann unter
`D:\DKStudio\media\<Ideen-ID>\<UUID>.mp4` oder mit Endung .mov.
Die Inbox zeigt den relativen Pfad und die Verwendung in Filmen an.
Bei einem anderen Host kann eine bereits verwaltete, lesbare Freigabe auf
diesen Ordner zeigen. Keine Freigabe wurde eingerichtet. Dateien mit .part
sind unvollständig. Videos nur über die Anwendung hinzufügen und Originale
nicht umbenennen.

Vor manuellen Updates Schreibzugriffe pausieren. Die Projektdatenbank mit
`pg_dump -Fc -f dkstudio.dump` über die PG-Variablen sichern. Den Medienordner
zeitgleich vollständig sichern. Eine Wiederherstellung in einer separaten
Datenbank und einem separaten Verzeichnis prüfen. Nach dem Wechsel /health,
Filmliste, Zuordnungen und exemplarisch eine Original-Prüfsumme prüfen.
Beim Rückwechsel die neuen Tabellen bestehen lassen. Die KI-Momentaufnahme
nach einer Veröffentlichung mit dem Helfer aus der README erneuern.

Die lokale Installation unter E:/DKHub erkennt über director/main.py
das Label io.dkforge.media=true im Dockerfile. Bei der Veröffentlichung
eines PostgreSQL-Projekts kann DKDirector das projekteigene Volume
dkhub-<Projektkennung>.data unter /data hinzufügen. Nach dem Health-Check
speichert er die Zuordnung in der Dienstdefinition. Bei weiteren Updates
bleibt der Mount erhalten. Die Erweiterung liegt im separaten Hub-Quellbaum.
Vor Updates des Hubs diese lokale Änderung berücksichtigen. PostgreSQL-Dump
und Volume-Backup bleiben getrennte Sicherungen.

## Uploads und Export

Die Oberfläche berechnet die SHA-256-Prüfsumme blockweise. film_media.sha256
ist für ältere Datensätze optional. Die Inbox und die Quests zeigen begonnene
Uploads an. Nach einem Neustart das Original erneut auswählen. Der Browser
vergleicht den Inhalt und fährt am bestätigten Byteoffset fort. Der Server
prüft beim Abschluss die gesamte Datei und benennt die Teilaufnahme um.
Nach einem Abbruch zwischen Umbenennung und Commit kann der letzte Block
bei vorhandener Prüfsumme erneut bestätigt werden. Die Aufnahme wird beim
Fortsetzen der aktuell geöffneten Quest zugeordnet. In der Inbox bleibt
sie frei. Alte Teiluploads ohne Prüfsumme können verworfen werden.

Das ZIP ordnet Originale in nummerierte Akt-, Szenen- und Questordner ein.
Bei Mehrfachnutzung verweist jede Zuordnung in Storyboard.json auf die erste
Datei. Das Manifest enthält Anweisungen, Ereigniszeit, Originalnamen und
soweit verfügbar Dateidauer und Prüfsumme. Unzugeordnetes Rohmaterial bleibt
in der Inbox. Der Export enthält keinen Schnittplan.

Die lokale Story-Prüfung vergleicht Textbezüge, Zeitstände und ähnliche
Angaben. Die KI-Prüfung erhält den aktuellen Plan und die ausgewählten
Projekttexte. Hinweise verweisen auf Quellen und gegebenenfalls Quests.
Fehlende Quellindizes oder fremde Quest-IDs werden abgelehnt.

## Grenzen und Restarbeiten

- Die Erstanalyse erfasst Themen aus Textsegmenten. Lange Listen, Negationen,
  abgeschlossene Teilereignisse und widersprüchliche Texte erfordern Prüfung.
  Es gibt keine vollständige semantische Faktenkontrolle. KI-Vorschläge
  verändern den Plan erst nach Übernahme. Für große Projekte können mehrere
  Anfragen oder die Antwortgrenzen des Anbieters relevant werden.
- Die Restplanprüfung ändert ausgewählte Anweisungen. Eine automatische
  strukturelle Zusammenführung neuer Projektinhalte mit der bisherigen
  Dramaturgie, eine Historie aller Vorschläge und das Löschen ganzer
  Produktionen fehlen.
- Intervalle sind ganze Tage. Keine Terminbenachrichtigung, kein Kalender.
  Gruppen aus mehreren Dateien erhalten einen gemeinsamen Ereigniszeitpunkt.
  Der MOV/MP4-Parser liest mvhd, validiert keine Videospuren oder Codecs.
  Containerzeit und tatsächlicher Drehzeitpunkt können abweichen.
- Blöcke sind maximal 4 MiB groß. Es gibt keinen Schnitt-Editor.
