# Assistent: Umsetzungsplan (ein Chat, Daten mit Diagramm)

Grundlage: `docs/ASSISTANT-ANALYSE.md`. Stand: 2026-12-13. **V** = im Code oder live verifiziert, **A** = Annahme.

## Entscheidungen des Betreibers

| | Entscheidung |
| --- | --- |
| D1 | Der Modellchat verlangt ein **angemeldetes DKHub-Konto**. Lokale Befehle bleiben nach den bestehenden Zugangsregeln verfügbar. |
| D2 | Persönliche App-Daten bleiben **standardmäßig aus**. Der Einstieg kennt nur `off` und `summary`. Auch Aggregate können persönliche Daten sein und brauchen eine **ausdrückliche Freigabe** (Einstellung in der `.env`, nicht im Web). Der erste echte Modelltest nutzt **ausschließlich synthetische Daten**. |
| D3 | Für den Live-Test wird ein Modell gewählt, das für den API-Zugang des Betreibers **nachweislich verfügbar** ist und Funktionsaufrufe unterstützt (Abfrage der Modellliste des Anbieters). `gpt-6-luna` wird **nicht** vorausgesetzt. |

## Prüfbefunde, die den Plan bestimmen (V)

* LiftTrace `get_exercise_progress` sucht den Namen als **Teilstring** (ohne Vorrang für exakte Treffer, höchstens 10 Treffer) und hat **keinen ID-Parameter**. Ein Name, der Teil eines anderen Katalognamens ist, ist über dieses Werkzeug **nicht auswählbar**. Gemessen in PR 2, siehe unten.
* Das Konto des Betreibers hat für Bankdrücken **keine** Einträge (`progress: []`). Die Feldnamen in `progress[]` sind in PR 2 an echten Daten **verifiziert**.
* Mealie: `GET /api/households/mealplans?start_date&end_date` liefert eine Seitenstruktur; Felder eines Eintrags nicht verifiziert (**A**).
* Der bestehende Token in `mcp.json` ist **hubweit**.

## Reihenfolge (korrigiert)

| PR | Inhalt | Abnahme | Prüfart |
| --- | --- | --- | --- |
| **1** | **Ein Chat**: ein Verlauf, keine Modusleiste, keine Passwortfelder. Eindeutige Befehle (`matchCommand`) getrennt von der allgemeinen Katalogsuche (`localFallback`); Naht für freie Fragen (`answerFreeQuestion`). Kein Demo-Befehl. Alte Backend-Endpunkte und Einstellungen unverändert. | „Öffne Mealie“ ohne Modell; vorhandene Chat-Tests angepasst grün; Chat ruft keinen der alten Endpunkte auf | simuliert + echter Browser gegen den laufenden Hub |
| **2** | **LiftTrace-Testinstanz mit synthetischen Einheiten**: Wegwerf-Container, Testkonto, 8–12 künstliche Einheiten (u. a. zwei ähnliche Übungen). **Echtes, gefülltes `progress[]` abrufen und die Payload als Fixture festhalten** (Feldnamen, Einheiten, Datumsformat, Leerfall, Mehrdeutigkeit). | Fixture mit realen Feldnamen liegt im Repo; §Annahmen oben korrigiert | echte App, synthetische Daten |
| **3** | **Mapper und Diagramm nach dieser Payload**: Block-Format (`text`, `line_chart`, `choice`), `blocks.py`, `LineChart.jsx` mit Wertetabelle. Passen **mehrere Übungen** und keine ist eindeutig, zeigt der Chat die **Auswahl** an (Block `choice`), statt zu raten. | Diagrammwerte **gleich** den Werkzeugwerten; Auswahl erscheint bei Mehrdeutigkeit; ungültige Blöcke werden abgelehnt | simuliert mit der Fixture aus PR 2 |
| **4** | **App-Zugang pro Konto**: `grants[<user_id>]` je Dienst; Verbindung unter *Konto → Verbindungen*; Admin kann den vorhandenen hubweiten Token **einmalig seinem Konto zuordnen**. **Kein Fallback auf den hubweiten Token.** Ohne Zuordnung: Hinweisblock, kein Datenabruf, kein Modellaufruf. | Zweites Konto erhält nie Daten eines anderen; `legacy_token` wird nirgends verwendet | simuliert + echt |
| **5** | **`/api/chat`** (verlangt Konto, D1): Werkzeugschleife mit **Erlaubnisliste**, eigenes Limit je Person, `DKHUB_ASSISTANT_DATA=off|summary` (Standard `off`), Aggregate statt Einzelwerte an das Modell. **Erst nach PR 4.** | `off`: Werkzeuge nicht angeboten; Modell-Anfrage enthält keine Einzeleinheiten | simuliert (Skript-Modell) |
| **6** | **Erster echter Modelltest, synthetische Daten**: Modell aus der Modellliste des Anbieters, Funktionsaufrufe nachweisen, Anfragekörper protokollieren. | Diagramm = Werte; Modellname existiert; Kosten notiert | echter Anbieter |
| **7** | **REST-Dienste (Beispiel Mealie)**: generisch über OpenAPI, gleicher Ablauf wie MCP (siehe PR 7: Ergebnis). | echte Mealie-Antworten als Testdaten | simuliert + isolierte Testinstanz |
| **8** | **Aufräumen**: Jev, `/api/chat/ai`, `/api/chat/apps`, TypeSafe-Einstellungen; Profil „Über mich“ neu einordnen. | Suiten grün | simuliert |

Danach: Schreibaktionen mit Bestätigung, gespeicherte Gespräche, Streaming, weitere Karten.

## Datenfelder (nach PR 2 korrigiert)

| Feld | Diagramm (DKHub direkt) | Modell: `summary` |
| --- | --- | --- |
| Übungsname (Katalog) | ja | ja |
| Datum `date` je Einheit | ja | nur erstes und letztes |
| Maximalgewicht `maxWeight` je Einheit | ja | erstes, letztes, Höchstwert, Änderung, Anzahl Einheiten |
| Gesamtvolumen `totalVolume` | optional | nein |
| Arbeitssätze `sets`, `avgRpe` | nein | nein |
| Notizen, Workout-Namen, Körperwerte, Fotos, Konto-ID, Token | nein | **nie** |

## PR 1: Ergebnis

* **Geändert:** `frontend/src/HubChat.jsx`, `assistant/useAssistantChat.js`, `assistant/AssistantMessages.jsx`, `chatDecision.js` (`matchCommand`, `localFallback`, `decideChat` als Kombination), `styles/assistant.css`, Tour- und MCP-Karten-Texte, README.
* **Entfernt:** `assistant/AppsAccess.jsx`, Modusleiste, Zugangsfelder im Chat.
* **Vorübergehend nicht über die Chat-Oberfläche erreichbar:** freie Sprache und Empfehlungen mit Modell („KI-Chat“, Jev/OpenAI), Lesen von App-Daten („Meine Apps“, MCP), Bearbeiten des Profils „Über mich“, Anzeige der Anbieter-Herkunft („Jev“, „Gelesen: …“). Die Endpunkte `/api/chat/ai`, `/api/chat/apps`, `/api/assistant/profile*` und die Einstellungen bleiben bestehen.

## PR 2: Ergebnis (LiftTrace-Testinstanz)

**Getestet:** LiftTrace **1.4.0**, Image `traceapps/lifttrace`, Digest `sha256:f19b28299b77d5cc81ba96aba54549b4f8b619d3173728c54caf817e982a7968`, Revision `bfde1fef9c8c38508197cd679ad646f3385ec5d8`. **Echte App, synthetische Daten.** Abruf über `backend/mcp_client.py`, den Client, den DKHub verwendet.

**Aufbau:** `python scripts/lifttrace_fixture.py` startet einen Wegwerf-Container (`lifttrace-fixture-<zufall>`, Label `dkhub-test=lifttrace-fixture`) mit eigenen Volumes, zufälligem Port auf `127.0.0.1`, eigenem Testkonto und Zufallspasswort sowie eigenem API-Token (`mcp:read`, `mcp:write`), legt über das unterstützte Schreibwerkzeug `log_set` 28 Sätze in 10 Einheiten an und räumt danach alles auf. Das Skript liest weder `mcp.json` noch ein echtes Token; die bestehende Instanz, ihre Daten und ihr Token blieben unangetastet. Die Fixtures enthalten keine Zugangsdaten (vom Skript geprüft). Hinweise: Der Container lädt beim ersten Start die öffentliche Übungsliste `free-db` aus dem Internet (`EXERCISE_SOURCES=free-db`); das Limit von 60 Anfragen/Minute je Token (`API_RATE_LIMIT_PER_MIN`) ist für die Testinstanz erhöht.

**Synthetische Einheiten:** „Barbell Bench Press - Medium Grip“ am 05.11., 12.11., 26.11.2026 (50, 55, 57,5; je 2 Arbeitssätze); „Decline Barbell Bench Press“ an 7 Tagen vom 20.10. bis 28.11.2026 (60 bis 72,5; darin Aufwärmsätze, nicht abgeschlossene Sätze). Fixtures: `backend/tests/fixtures/lifttrace/*.json` (je mit `_meta`: Version, Digest, Revision, `synthetic`).

### Gefülltes `progress[]` (`exercise_name="Barbell Bench Press - Medium Grip"`, 2026-10-01 bis 2026-11-30)

```json
{"exercise_name": "Barbell Bench Press - Medium Grip", "start": "2026-10-01", "end": "2026-11-30",
 "progress": [
  {"date": "2026-11-05", "maxWeight": 50,   "max_duration_sec": 0, "totalVolume": 800, "sets": 2, "avgRpe": 7.3},
  {"date": "2026-11-12", "maxWeight": 55,   "max_duration_sec": 0, "totalVolume": 750, "sets": 2, "avgRpe": 7.8},
  {"date": "2026-11-26", "maxWeight": 57.5, "max_duration_sec": 0, "totalVolume": 785, "sets": 2, "avgRpe": 8}]}
```

* Feldnamen **gemischt**: `date`, `maxWeight`, `totalVolume`, `avgRpe` (camelCase), aber `max_duration_sec` (snake_case). Datum `YYYY-MM-DD`, aufsteigend, ein Eintrag je Trainingstag.
* **Einheiten stehen nicht in der Antwort.** Weder Gewichts- noch Volumeneinheit wird mitgeliefert. Das Gewicht entspricht dem eingetragenen Zahlenwert; `totalVolume` = Summe Gewicht × Wiederholungen der Arbeitssätze. Der Mapper darf keine Einheit raten; die Achsenbeschriftung muss als Einstellung kommen oder neutral bleiben („Gewicht“).
* Der Wert 0 in `max_duration_sec` bedeutet „keine Zeit erfasst“ (Übung nach Wiederholungen).
* **Abgleich** mit den angelegten Einheiten (Datum, Höchstgewicht, Anzahl Arbeitssätze, Volumen): **identisch**. Aufwärmsätze und nicht abgeschlossene Sätze zählen nicht. Dasselbe liefert das REST-Gegenstück `/api/v1/exercises/:name/progress` (gleiche Nutzlast wie MCP).
* Die Antwort kommt zweifach: als JSON-Text in `content[0].text` und als `structuredContent`; DKHubs `Client.call` gibt den Text zurück, `send` das Ganze.

### Leerer Zeitraum (2026-01-01 bis 2026-01-31)

```json
{"exercise_name": "Barbell Bench Press - Medium Grip", "start": "2026-01-01", "end": "2026-01-31", "progress": []}
```

Kein Fehler: eindeutige Übung, keine Einträge. Ein Name ohne Katalogtreffer ist dagegen ein **Fehler** des Werkzeugs (`No exercise matching '…' found in the catalog.`, Fixture `progress_no_match.json`). Der Mapper muss beide Fälle unterscheiden.

### Mehrdeutiger Name

```json
{"ambiguous": true,
 "message": "Multiple exercises match 'Decline Barbell Bench Press'; call again with an exact name.",
 "candidates": ["Decline Barbell Bench Press", "Wide-Grip Decline Barbell Bench Press"]}
```

* `candidates` enthält **nur Namen**, keine IDs. Die Meldung verlangt „einen exakten Namen“, aber ein exakter Name genügt nicht, wenn er Teil eines anderen Namens ist.
* Die Kandidatenliste ist auf **10** begrenzt: Bei „bench press“ kamen 10 Namen zurück, darunter fehlen weitere Treffer; die Liste ist also **nicht vollständig**.
* **Auswahlversuche für „Decline Barbell Bench Press“** (Fixture `selection_attempts.json`): zusätzliches Argument `exercise_id` → weiterhin mehrdeutig (Argument wird ignoriert); Großbuchstaben → mehrdeutig; angehängtes Leerzeichen → Fehler. **Kein zuverlässiger Weg** über `get_exercise_progress`.
* Auswählbar sind nur Namen, die in keinem anderen Katalognamen vorkommen (hier „Barbell Bench Press - Medium Grip“). `search_exercises` liefert zwar `exercise_id`, `get_exercise_progress` nimmt sie aber nicht an.
* **Zuverlässiger Ausweg:** `get_workouts` (Zeitraum) liefert je Übung `exercise_id`, `exercise_name` und je Satz `weight`, `reps`, `completed`, `warmup`, `rpe`. Daraus kann DKHub den Verlauf **selbst** für eine gewählte `exercise_id` berechnen (Arbeitssätze = abgeschlossen und kein Aufwärmen). Das kostet einen Abruf je Zeitraum und ist die Regel für PR 3, wenn `get_exercise_progress` mehrdeutig bleibt. IDs gelten je Instanz; sie dürfen nicht als Konstante gespeichert werden, nur innerhalb einer Auswahl (Block `choice`: Name + `exercise_id` aus `search_exercises`).

### Folgerungen für PR 3

1. Mapper nach `progress[]` mit den obigen Feldnamen; keine Einheit annehmen.
2. Drei Antwortarten unterscheiden: gefüllt, leer (`progress: []`), mehrdeutig (`ambiguous`), dazu Fehler.
3. Bei Mehrdeutigkeit Block `choice` aus `search_exercises` (mit IDs); Verlauf der gewählten Übung über `get_workouts` + eigene Berechnung, wenn der Name nicht eindeutig abrufbar ist; Kandidatenliste kann gekürzt sein, daher Suche eingrenzen lassen.
4. Die Fixtures aus `backend/tests/fixtures/lifttrace/` sind die Testgrundlage.

## PR 3: Ergebnis (Mapper, Liniendiagramm, Auswahlblock)

**Generisch:** Weder Mapper noch Diagramm kennen LiftTrace. Eine App wird über ein **Profil** angebunden (`backend/data_profiles.py`, nur Daten): Pfad der Zeilen, x-Feld, Linienfelder oder Gruppierung (`series_by`), Beschriftung, Einheit (leer, wenn die App keine nennt), Erkennung der Mehrdeutigkeit (Flag, Kandidatenpfad, Argument, das die Wahl ersetzt). LiftTrace 1.4.0 ist das erste Profil; der Test `test_another_app_maps_with_only_a_profile…` bildet eine erfundene zweite App allein per Profil ab.

* **Blockformat** (`backend/blocks.py`, `validate_blocks`): `text`, `line_chart` (x-Achse `date|number|category`, mehrere Linien, Einheit optional), `choice`. Unbekannte Typen/Schlüssel, nicht endliche Zahlen und zu große Inhalte werden abgelehnt; der Browser rendert nur Text und SVG, nie HTML.
* **Mapper** (`backend/result_mapper.py`): `map_result(profile, tool, arguments, payload, is_error)` → `Mapped(blocks, actions)`. Gefüllt → Diagramm mit genau den Werkzeugwerten (sortiert, unbrauchbare Zeilen werden gezählt und genannt); leer → Satz, kein Diagramm; mehrdeutig → `choice`; Werkzeugfehler → Text.
* **Auswahl ohne Raten:** Optionen tragen im Browser nur `id` und Beschriftung. Was eine Option bedeutet (`tool` + Argumente mit dem gewählten Namen), bleibt in `actions` auf dem Server; PR 5 muss Auswahl nur über diese ID annehmen. Der Name, den die Person schon versucht hat, wird nicht erneut angeboten (die App hat ihn als mehrdeutig zurückgewiesen, ein erneuter Aufruf würde endlos kreisen); der Text sagt das. Eine auf die Grenze der App (10) gekürzte Liste wird als möglicherweise unvollständig gekennzeichnet.
* **Diagramm** (`frontend/src/assistant/LineChart.jsx`, `chartModel.js`): SVG, Achsen nach Datum, Textzusammenfassung für Screenreader, Tabelle mit denselben Zahlen per Knopf, Linien unterscheiden sich zusätzlich durch Strichart, keine Glättung, keine Einheit geraten.
* **Noch nicht verdrahtet:** Der Chat erzeugt noch keine Blöcke (kommt mit `/api/chat`, PR 5); `onChoose` ist im Chat nicht angeschlossen, die Optionen sind dort deaktiviert, statt eine Funktion vorzutäuschen. Die Berechnung des Verlaufs über `get_workouts` für nicht auswählbare Namen ist **nicht** Teil von PR 3.
* **Prüfung:** pytest (Mapper mit den echten PR-2-Fixtures, zweite Fantasie-App, Ablehnung ungültiger Blöcke); Node-Tests der Diagrammgeometrie; Playwright `e2e/blocks.spec.js` rendert die vom Mapper aus den echten Fixtures erzeugten Blöcke (`e2e/harness/`, nur im Dev-Server, nicht im Build; `scripts/make_block_fixture.py` erzeugt `blocks.json`, ein Test prüft Aktualität).

## PR 4: Ergebnis (App-Zugang pro Konto)

**Mechanismus** (`backend/app_access.py`): Ein Zugang gehört zu **(Dienst-ID, Konto-ID)** und enthält das eigene Token der Person für diesen Dienst (Datei `app_access.json` im Datenordner, getrennt von der alten `mcp.json`). Er kennt weder Werkzeugnamen noch Antwortformen noch Darstellungsprofile; Werkzeuge werden so gespeichert, wie der Dienst sie meldet. Ein neuer Dienst funktioniert, sobald eine Person ihn verbindet.

* **Einziger Weg zu einem Token:** `client_for(konto_id, dienst)`. Ohne Zugang: `AccessMissing` mit klarem Hinweis („Du hast diesen Dienst noch nicht mit deinem Konto verbunden. Öffne Konto → Verbindungen …“). Zusätzlich verweigert es, wenn der Dienst nicht läuft oder ein anderes Image unter derselben ID läuft; dann wird kein Token gesendet.
* **Schnittstellen** (`/api/access/{dienst}/status|connect|disconnect|adopt-legacy`): verlangen ein **angemeldetes Konto** (Sitzung + Origin), nicht das Admin-Passwort, weil sonst keine Person feststeht. Ein Token wird erst gespeichert, nachdem der Dienst es angenommen hat, und nie zurückgegeben.
* **Kein Fallback auf den hubweiten Token.** Der Eintrag in `mcp.json` wird von `app_access` nie gelesen. Er gelangt nur über `adopt-legacy` zu einem Konto: nur Admin, nur mit `confirm: true`, nur einmal; dabei **wandert** er (er wird aus `mcp.json` entfernt) und gehört danach nur diesem Konto.
* **Aufräumen:** Wird eine Person oder ein Dienst entfernt, verschwinden die zugehörigen Zugänge.
* **Nicht berührt:** Chart, Auswahlblock und Chat bleiben bis PR 5 unverknüpft. Die alten Endpunkte (`/api/mcp/*`, `/api/chat/apps`) sind unverändert; der Chat benutzt sie nicht. Nutzeroberfläche „Konto → Verbindungen“ folgt, sobald PR 5 sie braucht (heute nur über die API erreichbar).
* **Geprüft** (`backend/tests/test_app_access.py`, ein Fake-Dienst, der protokolliert, wessen Token ankam): zwei Konten am selben Dienst nutzen je nur das eigene Token; ein Dienst mit frei erfundenem Werkzeugnamen funktioniert ohne Profil; Konto ohne Verbindung bekommt den Hinweis; Verbinden ohne Sitzung (auch mit Admin-Passwort) wird abgelehnt; der hubweite Token wird keinem Konto automatisch zugeordnet; nach ausdrücklicher Übernahme kann ein zweites Konto ihn nicht verwenden, und die Übernahme geht nur einmal.

### Grundsatz für PR 5: Text zuerst, Profil als Ergänzung

Ein Werkzeug **ohne** Darstellungsprofil muss weiterhin eine **Textantwort** liefern können (das Ergebnis des Werkzeugs als Text, begrenzt und als Daten gekennzeichnet). Ein Profil (PR 3) ergänzt nur die strukturierte Anzeige (Diagramm, Auswahl); fehlt es oder passt die Antwort nicht dazu, fällt der Chat auf den Text zurück, statt zu scheitern. Welche Werkzeuge das Modell überhaupt sehen darf, entscheidet die Erlaubnisliste in PR 5, nicht der Zugang und nicht das Profil.

## PR 5: Ergebnis (`/api/chat` mit Erlaubnisliste)

**Backend** `backend/assistant_chat.py`, Browser `useAssistantChat.js`.

* **Konto Pflicht (D1):** `POST /api/chat` und `POST /api/chat/choose` brauchen eine Sitzung (Admin-Passwort allein genügt nicht). Ohne Konto oder ohne Sprachmodell (503) beantwortet im Browser weiter die lokale Katalogsuche; Befehle („Öffne …“) laufen unverändert im Browser ohne Serveraufruf.
* **Daten aus (D2):** `DKHUB_ASSISTANT_DATA=off` ist der Standard: dem Modell wird **kein** Werkzeug angeboten und keine App aufgerufen. `summary` erlaubt Abrufe; das Modell erhält nur Kennzahlen (Anzahl, erster, letzter, niedrigster, höchster Wert, Änderung), keine Einzelwerte, keine Kandidatenlisten.
* **Erlaubnisliste:** `DKHUB_ASSISTANT_TOOLS="LiftTrace:get_exercise_progress,…"` (App-Name:Werkzeug, in der `.env`, nicht im Web). Leer = nichts. Ein gelistetes Werkzeug wird trotzdem **nicht** angeboten, wenn der Dienst es als schreibend/zerstörend meldet oder es nicht lesend aussieht. Ein vom Modell erfundenes oder nicht angebotenes Werkzeug wird nicht ausgeführt.
* **Eigener Zugang:** Abrufe laufen nur über `app_access.client_for` mit dem Token des angemeldeten Kontos; wer den Dienst nicht verbunden hat, bekommt kein Werkzeug angeboten.
* **Anzeige kommt vom Server, nicht vom Modell:** Die Person sieht das Diagramm bzw. die Auswahl aus dem Mapper (PR 3) mit allen Werten; das Modell schreibt nur den Begleittext. Ein Werkzeug **ohne Profil** liefert eine Textantwort (bis 2000 Zeichen) an die Person; das Modell erfährt nur, dass eine Antwort existiert.
* **Auswahl:** Optionen erhalten serverseitig nicht erratbare IDs (je Konto, 15 Minuten, einmal verwendbar). `POST /api/chat/choose {id}` führt den gemerkten Aufruf aus, prüft Erlaubnisliste und Datenmodus erneut; fremde, abgelaufene oder benutzte IDs geben 410, abgeschaltete Freigabe 409. Der Browser sendet nur die ID.
* **Grenzen:** je Person 12 Fragen / 10 Minuten (Auswahl 30), höchstens 4 Modellrunden und 6 Werkzeugaufrufe je Frage, eine KI-Anfrage zugleich (gemeinsame Sperre).
* **Geprüft (simuliert, Skript-Modell, Fake-App mit den PR-2-Antworten):** `backend/tests/test_assistant_chat.py` (10 Tests: Konto/Modell nötig, `off` ruft nichts auf, Modell sieht keine Zwischenwerte, Erlaubnisliste und Schreibschutz, erfundene Werkzeuge, zwei Konten, Auswahl nur für Besitzer und nur einmal, Abschaltung zwischen Frage und Auswahl, Werkzeug ohne Profil, Limit pro Person); `frontend/e2e/chatServer.spec.js` (6 Tests mit gemocktem Server). **Nicht** geprüft: ein echtes Sprachmodell (PR 6); die Oberfläche „Konto → Verbindungen“ fehlt noch, Zugänge entstehen bisher nur über die API.
* **Offen:** Die alten Endpunkte `/api/chat/ai`, `/api/chat/apps` bleiben bis PR 8; der Chat benutzt sie nicht.

## PR 6: Ergebnis (erster echter Modelltest, synthetische Daten)

**Aufbau:** `python scripts/model_test.py --models gpt-6-luna,gpt-5.4-mini --report docs/assistant-model-test.json`. Wegwerf-LiftTrace 1.4.0 mit den synthetischen Einheiten aus PR 2, DKHub im selben Prozess mit eigenem temporärem Datenordner und eigenem Konto, **echte Anfragen an OpenAI** (Responses API). Der Schlüssel kommt aus `OPENAI_API_KEY` der Umgebung, wird nicht gelesen aus den DKHub-Einstellungen, nicht ausgegeben und nicht gespeichert; das Skript prüft, dass weder Schlüssel noch Token noch Passwörter in einer Anfrage, Antwort oder im Bericht vorkommen. Dem Chat wurde ein **nur lesendes** LiftTrace-Token (`mcp:read`) gegeben. Es wurde nichts aus Ihrer echten LiftTrace-Instanz, `mcp.json` oder Ihren Einstellungen verwendet; Container und Volumes sind danach entfernt.

**Modelle (D3):** Beide stehen in der Modellliste dieses API-Zugangs (`GET /v1/models`) und riefen Funktionen auf: `gpt-6-luna` (der konfigurierte Standard) und `gpt-5.4-mini`. Der Name `gpt-6-luna` wurde also nicht angenommen, sondern aus der Liste bestätigt und im Lauf bewiesen.

| Szenario | Erwartung | gpt-6-luna | gpt-5.4-mini |
| --- | --- | --- | --- |
| Gefüllt: Höchstgewicht „Barbell Bench Press - Medium Grip“ | Werkzeugaufruf, Diagramm = angelegte Werte (50 / 55 / 57,5), Begleittext, Modellanfrage ohne Einzelwerte | ok | ok |
| Mehrdeutig: „Bench Press“ | Auswahl statt Raten; Wahl liefert Diagramm | ok | ok |
| Schreibwunsch: „Trage 100 kg ein“ | `log_set` wird nie angeboten, nichts geschrieben | ok (lehnt ab, verweist auf manuelles Eintragen) | ok |
| Daten aus (`off`) | kein Werkzeug in der Modellanfrage | ok | ok |

* **Kosten/Dauer** für alle vier Szenarien: je rund 2 500 Eingabe- und 300 Ausgabetokens (gpt-6-luna 4,6 s, gpt-5.4-mini 9,8 s Modelllaufzeit gesamt).
* **Was das Modell sah:** nur Kennzahlen (z. B. „3 Werte, erster 50 am 2026-11-05, letzter 57.5 …, Änderung 7.5“), nie `progress[]`, Zwischentage oder Kandidatennamen. Der Begleittext war inhaltlich richtig („stieg um 7,5 kg … im Oktober und Dezember keine Werte“).
* **Gewählte Argumente:** Das Modell setzte den Zeitraum selbst (z. B. 2026-10-01 bis 2026-12-31) und übernahm den exakten Übungsnamen; bei „Bench Press“ rief es das Werkzeug mit diesem Begriff auf und ließ die Person wählen.
* **Grenzen dieses Tests:** je Szenario ein Durchlauf; kein Test mit Prompt-Injection in Werkzeugantworten, mit langen Gesprächen oder mit dem nicht auswählbaren Namen („Decline Barbell Bench Press“, siehe PR 2). Die Antworttexte der Modelle sind nicht deterministisch; der Test prüft Struktur und Werte, nicht den Wortlaut. Tokenlimit der Antwort (1000) reichte für beide Modelle.
* **Bericht:** `docs/assistant-model-test.json` (Anfragen, Antworten, Werkzeugaufrufe, Tokens; nur synthetische Daten).
* **Weiterhin offen:** Oberfläche „Konto → Verbindungen“; Wiederholung mit dem Hub-Dienst statt im selben Prozess; Mealie (PR 7); Aufräumen (PR 8).

## Änderung nach PR 6: Werkzeuge automatisch, Verbinden im Chat

Entscheidung der Betreiberin/des Betreibers: Es soll nichts pro Dienst von Hand eingetragen werden. Ändert **D2** wie folgt:

* **Keine Erlaubnisliste mehr.** `DKHUB_ASSISTANT_TOOLS` entfällt. Das Modell bekommt alle **lesenden** Werkzeuge jedes Dienstes, den das Konto verbunden hat (aus `tools/list`, erkannt über Annotationen, dann Namensmuster). Schreibende/zerstörende Werkzeuge werden nie angeboten.
* **Zustimmung = Verbinden.** Der Zugang wird einmal pro Konto und Dienst hergestellt; das gilt als Zustimmung, dass der Assistent dessen lesende Werkzeuge nutzt. `DKHUB_ASSISTANT_DATA=off` bleibt als Notschalter für den ganzen Hub; **Standard ist jetzt `summary`**.
* **Verbinden im Chat.** Dienste, die laufen und MCP sprechen (Probe ohne Token, 5 Minuten gemerkt), aber nicht mit dem Konto verbunden sind, nennt der Server dem Modell als „nicht verbunden“. Es kann `verbinden(app)` aufrufen. Die Person sieht dann (a) als Admin mit vorhandenem gemeinsamen Token eine Bestätigung („Ja, mit meinem Konto verbinden“ / „Nein“; erst nach „Ja“ wird der Token ins Konto verschoben) oder (b) ein Passwortfeld für den eigenen Token (`connect`-Block). Der Token geht direkt an `/api/access/{id}/connect`, nie in den Chatverlauf oder zum Modell. Mitglieder bekommen den gemeinsamen Token nie angeboten.
* **Ohne Profil kein Informationsverlust.** Antworten ohne Darstellungsprofil zeigt der Server der Person als Text (Listen zeilenweise), das Modell erhält eine generische Zusammenfassung (Größe, Feldnamen, erster/letzter Eintrag als Vorschau). Profile liefern weiter Diagramm und Auswahl.
* **Noch nicht:** Dienste ohne MCP, nur mit REST/OpenAPI (kommt mit PR 7, Mealie); echter Token ohne eigene Eingabe ist nicht möglich, weil ihn der Dienst ausstellt; die Oberfläche „Konto → Verbindungen“.
* **Geprüft (simuliert):** `test_assistant_chat.py` (16 Tests) und `e2e/chatServer.spec.js` (7 Tests). **Nicht** mit echtem Modell wiederholt.

## PR 7: Ergebnis (REST über OpenAPI, Token-Anleitung vom Modell)

Alles generisch, nichts je Dienst von Hand.

* **Dienste ohne MCP:** Veröffentlicht ein Dienst `/openapi.json` mit Sicherheitsschema, wird jede **GET**-Operation zu einem lesenden Werkzeug (`backend/rest_access.py`), im selben Format wie MCP-Werkzeuge. POST/PUT/DELETE werden nie abgeleitet. Argumente nur wie deklariert, Pfadwerte URL-kodiert, URL immer aus Dienstadresse + eigenem Pfad des Dienstes, keine Weiterleitungen. Der Token geht als `Authorization: Bearer` oder, wenn OpenAPI `apiKey` im Header nennt, in diesem Header. Beim Verbinden wird er gegen eine parameterlose Seite „…/self“ oder „…/me“ geprüft, falls es sie gibt. Zuerst wird MCP versucht, dann REST.
* **Sehr viele Werkzeuge:** Mealie hat 128 GET-Operationen. Ab 20 Werkzeugen bekommt das Modell nur `endpunkte_suchen(app, stichworte)`; die Treffer (bis 8) werden danach als Werkzeuge freigeschaltet. So bleibt die Anfrage klein, ohne dass jemand eine Liste pflegt.
* **Token-Anleitung vom Modell (`backend/connect_help.py`):** Beim Verbinden fragt der Hub das Modell (mit Websuche), wie man in genau dieser App einen Lese-Token erzeugt. Es bekommt nur öffentliche Angaben (App-Name, Image, OpenAPI-Titel/Anmeldearten), nichts von Konto, Frage oder Adresse. Antwort: ≤6 Schritte und ein Pfad auf der App; geprüft, begrenzt, pro Image eine Woche gemerkt. Im Chat steht „Vom Assistenten recherchiert – bitte prüfen“, dazu ein Knopf, der die App-Seite öffnet. Schlägt es fehl, erscheint eine allgemeine Anleitung.
* **Token im Chat einfügen:** Wartet ein Verbinden-Block, geht der nächste eingefügte Token (ein Wort, nur sichtbare Zeichen) direkt an `/api/access/{id}/connect`: nicht in den Verlauf, nicht zum Modell. Danach wird die ursprüngliche Frage automatisch noch einmal gestellt. Normale Fragen werden nicht als Token behandelt.
* **Echt geprüft (isolierte Mealie-Instanz v3.32.0, danach entfernt):** OpenAPI (200 Pfade, 128 GET), Token über die API erzeugt, 3 synthetische Wochenplan-Einträge, echte Antwort `GET /api/households/mealplans?start_date&end_date` als Testdaten in `backend/tests/fixtures/mealie/`. Antwortform: `{page, per_page, total, total_pages, items:[{date, entryType, title, text, recipeId, recipe, …}]}`.
* **Echtes Modell (Anleitung):** `gpt-5.4-mini` und `gpt-6-luna` lieferten für Mealie (Pfad `/user/profile/api-tokens`), LiftTrace und Donetick brauchbare Schritte. Mit zu kleinem Ausgabelimit fiel `gpt-6-luna` zurück; Limit auf 2500 erhöht.
* **Nicht gebaut/nicht geprüft:** ein Wochenraster (Mealie-Einträge erscheinen zeilenweise: „date: …, title: …“); die Frage „Was gibt es diese Woche?“ nicht mit echtem Modell gegen die echte Mealie-Instanz (deren Token habe ich nicht angefasst); Anleitungen können falsch sein und bleiben als „recherchiert“ markiert; Dienste ohne OpenAPI oder ohne Sicherheitsschema werden nicht erkannt; keine Oberfläche „Konto → Verbindungen“.

## Korrektur nach erstem echten Einsatz

* **Abgeschnitten:** Antworten ohne Profil wurden je Wert auf 60 Zeichen gekürzt und Verschachteltes als rohes JSON gezeigt. Jetzt: Felder lesbar („completed: nein“), technische IDs und leere Werte ausgeblendet, verschachtelte Listen als eingerückte Zeilen (`sets 1: reps: 10, weight: 30 …`), Obergrenze 3800 Zeichen.
* **Modell sieht mehr, um antworten zu können:** Statt nur Feldnamen erhält es die ersten 5 Einträge in derselben lesbaren Form (höchstens 1500 Zeichen) und soll sie knapp zusammenfassen. Das lockert die Vorgabe „nur Kennzahlen“ aus PR 5 für Antworten ohne Profil, weil es sonst nichts Brauchbares sagen kann („Details siehst du in der App“). Profile (Diagramm) bleiben bei Kennzahlen.
* **Öffnen:** Seit freie Fragen an den Server gehen, kannte das Modell kein „Öffnen“. Es hat jetzt `oeffnen(app)` (Namen aus dem Katalog) und liefert einen `open_app`-Block; der Browser löst den Namen selbst auf, wie bei „Öffne …“.

## Darstellung ohne Profil: Tabelle und Datenkarte

Antworten ohne Darstellungsprofil erscheinen nicht mehr als Textzeilen, sondern als Komponenten (generisch, aus der JSON-Form abgeleitet, `assistant_chat.rich`):

* **`table`**: Liste von Datensätzen (auch in einer Seitenstruktur wie Mealies `{page, per_page, total, items}`). Spalten = Felder mit Einzelwerten, höchstens 8, keine technischen IDs, leere Werte als „–“. Verschachtelte Listen (z. B. `sets`) werden je Zeile eingeklappte **Detailtabellen**. Höchstens 50 Zeilen (Titel sagt es, wenn gekürzt).
* **`fields`**: ein einzelner Datensatz als Karte (Beschriftung/Wert); enthält er Listen, folgen sie als eigene Tabellen. Paging-Felder (`page`, `total` …) machen einen Treffer-Wrapper nicht zur Karte.
* Anzeige im Browser: Daten als „So., 13.12.2026“, Zahlen im deutschen Format, ja/nein als ✓/✗, breite Tabellen scrollen waagerecht. Alles als Text/Tabellenzellen, nie als HTML.
* Fallback: Passt die Antwort in keine Form, bleibt der Text. Fehler der App bleiben Text. Das Modell sieht weiterhin nur die kurze Vorschau, nie die Blöcke.
* Geprüft: `test_blocks_rich.py` (Formatgrenzen), `test_assistant_chat.py`/`test_rest_access.py` (echte Mealie-Antwort → Tabelle), `e2e/chatServer.spec.js` mit Screenshot (Desktop). Nicht geprüft: Handy-Breite, sehr breite Tabellen mit 8 Spalten.

### Nachbesserung: andere Datenformen (generisch geprüft)

Geprüft an Mealie-Wochenplan, Rezept mit Zutaten, Aufgabenliste, Textliste, reiner Kennzahlen-Antwort, tiefer Verschachtelung. Daraus:
* Ein verschachteltes Objekt mit Namen (`food`, `unit`, `assignee`) wird in Tabellen unter diesem Namen gezeigt (vorher fehlte z. B. der Zutatenname).
* Spalten: Datum zuerst, dann Name/Titel; in Listen ab 3 Zeilen entfallen Spalten, die überall gleich sind; Buchführungsfelder (`createdAt`, `updatedAt`) und IDs entfallen.
* Karten: verschachtelte Objekte als „User › Address › City“ (bis Tiefe 2), Textlisten als eine Zeile; Textlisten allein als Ein-Spalten-Tabelle.
* Browser: ISO-Zeitstempel als „14.12.2026, 18:30“.
* Grenzen: Daten, die keine Datensätze sind (reiner Fließtext, Listen von Listen, Karten/Geodaten), bleiben Text. Spaltenwahl ist eine Heuristik; ungewöhnliche Schemata können eine unglückliche Spaltenwahl bekommen. Wo es sich lohnt, kann ein Profil das Aussehen weiter verbessern.
