# Assistent: Umsetzungsplan (ein Chat, Daten mit Diagramm)

Grundlage: `docs/ASSISTANT-ANALYSE.md`. Stand: 2026-12-13. **V** = im Code oder live verifiziert, **A** = Annahme.

## Entscheidungen des Betreibers

| | Entscheidung |
| --- | --- |
| D1 | Der Modellchat verlangt ein **angemeldetes DKHub-Konto**. Lokale Befehle bleiben nach den bestehenden Zugangsregeln verfügbar. |
| D2 | Persönliche App-Daten bleiben **standardmäßig aus**. Der Einstieg kennt nur `off` und `summary`. Auch Aggregate können persönliche Daten sein und brauchen eine **ausdrückliche Freigabe** (Einstellung in der `.env`, nicht im Web). Der erste echte Modelltest nutzt **ausschließlich synthetische Daten**. |
| D3 | Für den Live-Test wird ein Modell gewählt, das für den API-Zugang des Betreibers **nachweislich verfügbar** ist und Funktionsaufrufe unterstützt (Abfrage der Modellliste des Anbieters). `gpt-6-luna` wird **nicht** vorausgesetzt. |

## Prüfbefunde, die den Plan bestimmen (V)

* LiftTrace `get_exercise_progress` sucht den Namen als **Teilstring**; selbst der exakte Name „Barbell Bench Press“ liefert `{ambiguous: true, candidates: [7 Namen]}`. Bei Eindeutigkeit kommt `{exercise_name, start, end, progress: [...]}` (`structuredContent`).
* Das Konto des Betreibers hat für Bankdrücken **keine** Einträge (`progress: []`). Die Feldnamen innerhalb von `progress[]` sind **nicht verifiziert** (**A**: laut Beschreibung Datum, Maximalgewicht, Gesamtvolumen, Arbeitssätze, mittlere RPE).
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
| **7** | **Mealie**: eine freigegebene REST-Operation (Wochenplan), gleicher Ablauf wie MCP. | Wochenraster mit echten Einträgen | simuliert, dann echt |
| **8** | **Aufräumen**: Jev, `/api/chat/ai`, `/api/chat/apps`, TypeSafe-Einstellungen; Profil „Über mich“ neu einordnen. | Suiten grün | simuliert |

Danach: Schreibaktionen mit Bestätigung, gespeicherte Gespräche, Streaming, weitere Karten.

## Datenfelder (Stand der Annahmen, nach PR 2 zu korrigieren)

| Feld | Diagramm (DKHub direkt) | Modell: `summary` |
| --- | --- | --- |
| Übungsname (Katalog) | ja | ja |
| Datum je Einheit (**A**) | ja | nur erstes und letztes |
| Maximalgewicht je Einheit (**A**) | ja | erstes, letztes, Höchstwert, Änderung, Anzahl Einheiten |
| Gesamtvolumen (**A**) | optional | nein |
| Arbeitssätze, RPE (**A**) | nein | nein |
| Notizen, Workout-Namen, Körperwerte, Fotos, Konto-ID, Token | nein | **nie** |

## PR 1: Ergebnis

* **Geändert:** `frontend/src/HubChat.jsx`, `assistant/useAssistantChat.js`, `assistant/AssistantMessages.jsx`, `chatDecision.js` (`matchCommand`, `localFallback`, `decideChat` als Kombination), `styles/assistant.css`, Tour- und MCP-Karten-Texte, README.
* **Entfernt:** `assistant/AppsAccess.jsx`, Modusleiste, Zugangsfelder im Chat.
* **Vorübergehend nicht über die Chat-Oberfläche erreichbar:** freie Sprache und Empfehlungen mit Modell („KI-Chat“, Jev/OpenAI), Lesen von App-Daten („Meine Apps“, MCP), Bearbeiten des Profils „Über mich“, Anzeige der Anbieter-Herkunft („Jev“, „Gelesen: …“). Die Endpunkte `/api/chat/ai`, `/api/chat/apps`, `/api/assistant/profile*` und die Einstellungen bleiben bestehen.
