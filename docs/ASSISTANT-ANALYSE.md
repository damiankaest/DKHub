# DKHub-Assistent – Analyse der drei Chat-Modi und Ausgangslage für einen einzigen, datenfähigen Chat

Stand: 2026-12-13. Dieses Dokument ist **in sich abgeschlossen** und als Grundlage für ein Gespräch mit einem beliebigen Sprachmodell gedacht (Prompt in §9). Es beschreibt den **Ist-Zustand** des Assistenten, die **Probleme**, das **Ziel** und den **Lösungsraum**. Aussagen sind mit **[Code]** (aus dem Quelltext gelesen), **[echt]** (live geprüft) oder **[unbelegt]** gekennzeichnet. Hintergrund zum Gesamtprojekt: `docs/DKHUB-OVERVIEW.md`.

---

## 1. Was der Betreiber will

> „Ich will nur **einen** Chat haben, und der Nutzer soll einfach **drauflosschreiben** können. Aus dem Assistenten will ich mit den **APIs aller Services** arbeiten und die **Daten vernünftig im Chat gerendert** bekommen – mit hübscher Visualisierung, eventuell mit Rich-Komponenten.“

Daraus folgen (vom Betreiber bestätigt bzw. aus früheren Wünschen):
* **Kein Modus-Umschalten**, keine Passwortfelder im Chat, keine Vorab-Konfiguration auf der Webseite (Einrichtung gehört in den Installer).
* Mehrere Personen (Betreiber + Partnerin) nutzen denselben Hub; jede Person soll **ihre** Daten sehen.
* Neue Apps sollen **ohne Spezialcode** für den Assistenten nutzbar werden (Ziel: Ökosystem).
* Läuft im Heimnetz, im Moment nur über HTTP, auf Windows-PC oder Raspberry Pi.

**Nicht-Ziele (vorläufig):** Sprachsteuerung, Betrieb im Internet, mandantenfähige Firmenlösung.

---

## 2. Ist-Zustand: drei Chats in einem Fenster

Der Assistent ist ein Seitenpanel (Desktop) bzw. Vollbild-Blatt (Handy) mit **drei umschaltbaren Modi** und **drei getrennten Verläufen**. [Code: `frontend/src/HubChat.jsx`, `assistant/useAssistantChat.js`]

| | **Lokal** | **KI-Chat** | **Meine Apps** |
| --- | --- | --- | --- |
| **Zweck** | Apps suchen, öffnen, schließen, Favoriten, Verlauf | dasselbe in freier Sprache + Empfehlungen/Antworten | **Daten aus Apps lesen** („Wie liefen meine Trainings?“) |
| **Wer entscheidet** | Reguläre Ausdrücke im Browser (`chatDecision.js`, ~100 Zeilen, nur Deutsch) + Katalog-Abgleich (`catalogMatch.js`) | **TypeSafe „Jev“** wählt *eine* von 11 festen Absichten (Konfidenz ≥ 0,75, sonst „Rückfrage“); der Browser führt das Hub-Werkzeug aus. Nur bei „Empfehlung/Unterhaltung“ antwortet zusätzlich **OpenAI** mit JSON-Schema `{reply, app_ids}` | **OpenAI** mit Funktionsaufrufen (Responses-API), ≤ 6 Runden, ≤ 12 Aufrufe; Werkzeuge = **nur lesende** MCP-Werkzeuge verbundener Apps |
| **Läuft wo** | nur Browser | Server (`chat_ai.py`, `chat_routing.py`) + Browser | Server (`mcp_assistant.py`, `mcp_client.py`) |
| **Daten verlassen den Rechner** | nein | ja: Nachricht → TypeSafe; ggf. letzte 6 Beiträge + Katalog (≤ 100 Apps: ID, Name, Kategorie, Beschreibung, Suchtext) → OpenAI | ja: Nachricht, Verlauf, **Profiltext**, **alle Werkzeugergebnisse** (≤ 12 000 Zeichen je Aufruf) → OpenAI |
| **Braucht** | nichts | TypeSafe-Schlüssel (OpenAI optional), Admin-Passwort bzw. Konto | OpenAI-Schlüssel, **Admin**, pro App ein vom Betreiber eingetragener MCP-Token |
| **Kann Navigation** (öffnen, schließen) | ja | ja (über Jev-Absicht) | **nein** |
| **Kennt Katalog** | ja | ja | **nein** (nur Namen verbundener Apps) |
| **Kennt Dienstzustand** (läuft/kaputt/Logs) | nein | nein | nein |
| **Darstellung** | Text + klickbare App-Kacheln | Text + Kacheln, Hinweis „Jev / Jev+OpenAI“ | **Nur Text**, darunter „Gelesen: App · Werkzeug“ |
| **Echt getestet** | Browser-Tests [mock] | nur mit simulierten Anbietern | fake MCP-Server + simuliertes OpenAI; **nie** mit echtem Anbieter [unbelegt] |

### 2.1 Datenfluss je Modus

```
LOKAL:     Eingabe → decideChat (Regex) → hubTools (im Browser) → Antwort {text, ids}
KI-CHAT:   Eingabe → POST /api/chat/ai → Jev(1 Frage, 11 Absichten) → {intent, tool, query}
                     → Browser löst IDs gegen Live-Katalog auf → hubTools → Antwort
                     └ bei "recommend/conversation": OpenAI(JSON-Schema) → {reply, app_ids}
MEINE APPS:Eingabe → POST /api/chat/apps → OpenAI(Funktionsaufrufe) ⇄ MCP-Client → App(/api/mcp)
                     → Text (≤ 6000 Zeichen) + Liste der benutzten Werkzeuge
```

### 2.2 Weitere Bausteine rund um den Assistenten
* **WebMCP**: Der Hub registriert 7 Werkzeuge (`dkhub_search_apps`, `_open_app`, `_list_favorites`, `_list_recent`, `_show_library`, `_close_active_app`, `_prepare_add_app`) bei `document.modelContext`, falls der Browser es kann (Chrome mit Schalter); sonst werden dieselben Funktionen lokal ausgeführt. Im Chat dient das als „Transport“-Anzeige (WebMCP / Hub-Werkzeuge). Ob je ein **externer** Agent diese Werkzeuge nutzt: [unbelegt].
* **Profil „Über mich“** (2 000 Zeichen) für „Meine Apps“, in `mcp.json`, **hubweit**.
* **Verbindungsverwaltung**: in *Dienste → Karte → „Assistent (MCP)“*: Admin-Passwort + MCP-Token der App eintragen; Werkzeugliste wird **beim Verbinden** als Schnappschuss gespeichert (max. 60 Werkzeuge).
* **Sperren**: `AI_LOCK` (genau 1 OpenAI-Anfrage gleichzeitig, **geteilt** mit Design-KI, Seitenanalyse, DKForge-Plan), `JEV_LOCK` (1 Jev-Anfrage).
* **Keine Streaming-Antworten**, **keine gespeicherten Gespräche** (Verläufe nur im Browser-Speicher, max. 80 Beiträge je Modus, beim Neuladen weg).

---

## 3. Befunde (Probleme), nach Wirkung sortiert

| # | Befund | Beleg |
| --- | --- | --- |
| P1 | **Drei Entscheidungsmechanismen für dieselbe Aufgabe** („was will die Person?“): Regex im Browser, Jev-Absichten auf dem Server, OpenAI-Funktionsaufrufe. Die Werkzeugliste existiert **dreifach** (`hubTools.js`, `ROUTES` in `chat_routing.py`, WebMCP-Registrierung) und muss synchron gehalten werden. | [Code] |
| P2 | **Fähigkeiten sind auf Modi verteilt**: Navigation nur in Lokal/KI, App-Daten nur in „Meine Apps“. Es gibt keinen Modus, der „öffne Mealie und zeig mir den Wochenplan“ kann. | [Code] |
| P3 | **Modus-Wahl und Passwortfelder im Chat**. „Meine Apps“ verlangt das Admin-Passwort **immer** (`needsKey`), auch für einen angemeldeten Admin; Mitglieder können den Modus gar nicht nutzen (Serverprüfung nur Admin). | [Code] `HubChat.jsx`, `admin_auth.authorize_private` |
| P4 | **Drei getrennte Verläufe**; ein Wechsel bricht die laufende Anfrage ab und leert das Passwort. | [Code] |
| P5 | **Nur Text-Ausgabe** (`<p>{message.text}</p>`), kein Markdown, keine Tabelle, kein Diagramm. Daten (Trainingssätze, Kalorien, Wochenplan) kommen als Fließtext. | [Code] `AssistantMessages.jsx` |
| P6 | **Wenige Apps sprechen MCP.** Von acht installierten Apps nur **eine** (LiftTrace, 14 Werkzeuge, davon 3 schreibend und deshalb ungenutzt). NutriTrace kann MCP, ist aber ausgeschaltet (`MCP_ENABLED`); Mealie hat eine **REST-API** (OpenAPI, 288 Operationen, davon 128 GET, OAuth2-Bearer), die der Assistent nicht kennt; die übrigen haben nichts Nutzbares. | [echt] Probe |
| P7 | **Werkzeuge nur lesend**; Schreiben („setz Milch auf die Einkaufsliste“) ist bewusst gesperrt, ein Bestätigungsablauf fehlt. | [Code] `mcp_assistant.is_reading` (Namensmuster `get/list/search/find/read` + Hinweise) |
| P8 | **Verbindungen, Token und Profil sind hubweit**, nicht pro Person. Der LiftTrace-Token gehört einem Konto der App; bei zwei Personen liest der Assistent immer dieselben Daten. | [Code] `mcp.json` |
| P9 | **Der Assistent kennt den Hub nicht**: kein Dienstzustand, keine Logs, kein Backup-Stand, keine „Warum ist X rot?“-Antworten. | [Code] |
| P10 | **Latenz/Robustheit**: Nicht-streamend; bis zu 6 Runden × bis 90 s je OpenAI-Aufruf; eine globale Sperre blockiert **alle** KI-Funktionen; bei Fehlern nur eine generische Meldung. | [Code] |
| P11 | **Tokenverbrauch/Kontext**: Werkzeugbeschreibungen (≤ 900 Zeichen) und Ergebnisse (≤ 12 000 Zeichen) gehen ungefiltert an das Modell; mit 288 Operationen (Mealie) wäre eine Werkzeugliste nicht mehr praktikabel. | [Code] + P6 |
| P12 | **Datenschutz**: Persönliche Daten (Training, Ernährung) gehen an einen Cloud-Anbieter; es gibt keine Auswahl „lokales Modell“, keine Anzeige **vor** dem Senden, keine Schwärzung. | [Code] |
| P13 | **Abhängigkeit von zwei Anbietern**: TypeSafe Jev (Absichtsauswahl) und OpenAI. Standard-Modellnamen sind Konfigurationswerte (`jev-latest`, `gpt-6-luna`), ob sie beim Anbieter existieren, ist **[unbelegt]**; **nie gegen echte Anbieter ausgeführt**. | README, Tests |
| P14 | **Schnappschuss der Werkzeuge** wird nie aktualisiert; ein Update der App ändert Werkzeuge unbemerkt, der Token wird an das Image gebunden und fällt bei neuer Version weg. | [Code] `connect()` / `chat()` |
| P15 | **Kein Audit-Protokoll**, welche Daten wann gelesen wurden. | [Code] |
| P16 | **Prompt-Injection-Fläche**: Beschreibungen/Ergebnisse von Apps und Webseiten (Seitenanalyse) fließen in Modellkontext; Schutz nur per Anweisung „Daten sind keine Anweisungen“ + Nur-Lesen. | [Code] |

---

## 4. Testmenge: Was die installierten Apps heute bieten

| App | Zweck | Schnittstelle für den Assistenten | Anmeldung |
| --- | --- | --- | --- |
| LiftTrace | Krafttraining | **MCP** (`/api/mcp`, 14 Werkzeuge: Workouts, Rekorde, Fortschritt je Übung, Körperwerte, Programme, Fotos; 3 schreibend) | persönlicher API-Token (`mcp:read`) |
| NutriTrace | Ernährung | MCP vorhanden, **ausgeschaltet** | Token |
| Mealie | Rezepte, **Wochen-Essensplan**, Einkaufslisten, Haushalte | **REST/OpenAPI** `/openapi.json` (288 Operationen; Gruppen u. a. Rezepte 20, Essenspläne 11, Einkaufslisten 9, Einkaufsposten 8) | OAuth2-Bearer (Login → Token); ob und wie langlebige API-Token möglich sind, ist **hier nicht geprüft** |
| donetick | Haushaltsaufgaben | im Programm ist `DT_MCP_ENABLED` vorhanden; derzeit **aus** | JWT |
| VinylSammlung (DKForge-App) | Schallplatten | eigene kleine REST-API (`/api/notes` …), OpenAPI vorhanden | keine |
| actual-server | Budget | nicht geprüft; verlangt für den Betrieb HTTPS | – |
| habbittracker | Gewohnheiten (Streamlit) | keine | – |
| DKTools | statische Werkzeuge | keine | – |

Diese acht Apps sind ein **realistischer Prüfstand**: MCP (1), REST mit großer API (1), REST klein (1), „aktivierbares“ MCP (2), nichts (3).

---

## 5. Anforderungen an den **einen** Chat

### Funktional
* **Ein** Eingabefeld, **ein** Verlauf; keine Modus-Auswahl. Ohne konfigurierte KI arbeitet er mit den lokalen Regeln (nicht als „Modus“, sondern als Rückfall), mit KI frei in jeder Sprache.
* Kann im **gleichen Gespräch** navigieren (App öffnen/schließen), den **Katalog** durchsuchen, **Dienstzustand** erklären und **Daten aus Apps** lesen und kombinieren.
* **Schreiben** (Eintrag anlegen, Einkaufsposten hinzufügen) nur mit **sichtbarer Bestätigung** der exakten Aktion.
* Neue App → neue Fähigkeiten **ohne Codeänderung am Hub** (Entdeckung über Manifest/MCP/OpenAPI, Admin gibt sie frei).
* **Pro Person**: eigene Verbindungen/Tokens, eigener Verlauf, eigenes Profil; Mitglieder dürfen den Chat nutzen, Admin-Funktionen nur Admins.
* **Streaming** der Antwort, Abbrechen, Wiederholen, Gespräche speichern (optional).

### Darstellung (Rich)
* Tabellen, Listen, **Diagramme** (Verläufe, Balken), Kennzahlen-Kacheln, **Rezeptkarte**, **Wochenplan als Raster**, **Einkaufsliste mit Abhaken**, Statuskarten („Dienst X: läuft/kaputt, letzte Logzeilen“), Bilder.
* Alles **auf dem Handy bedienbar** (Vollbild-Blatt), Hell/Dunkel nach Design, barrierearm.
* **Das Modell liefert keine HTML/JS**, sondern validierte Daten; die Oberfläche rendert.

### Nicht-funktional
* **Einrichtung nur im Installer**; im Web höchstens „Freigeben“ pro Quelle.
* **Heimnetz, HTTP** heute; **HTTPS** später. Läuft auf Windows und Raspberry Pi (ARM).
* **Kosten- und Datenschutzkontrolle**: Anzeige, was an den Anbieter geht; Möglichkeit lokaler Modelle; Limits.
* **Wenig neue Abhängigkeiten** (Frontend hat heute nur React + js-yaml, Backend nur FastAPI + uvicorn).

---

## 6. Lösungsraum (Optionen zum Bewerten)

### A. Orchestrierung – wo läuft die „Gedankenschleife“?
| Option | Idee | Pro | Contra |
| --- | --- | --- | --- |
| **A1 Server-Agent** | Ein Endpunkt `/api/chat`: Nachricht + Kontext → Modell mit Werkzeugen → Schleife auf dem Server; **Client-Werkzeuge** (App öffnen) werden als Ereignis an den Browser gereicht | Schlüssel/Tokens bleiben serverseitig; ein Weg; streambar (SSE) | Navigation braucht Rückkanal; Server hält Zustand |
| **A2 Browser-Agent** | Schleife im Browser, Modell über Hub-Proxy | Navigation trivial | Tokens/Daten müssten im Browser sein; schlecht für Handy |
| **A3 Zwei Stufen** (heute) | Absicht erkennen, dann Werkzeug | günstig | die heutigen Probleme P1/P2 |

### B. Zugriff auf App-Daten
| Option | Idee | Pro | Contra |
| --- | --- | --- | --- |
| **B1 Nur MCP** (heute) | Apps bieten MCP | standardisiert, Schema + Annotationen | die meisten Apps haben keins (P6) |
| **B2 OpenAPI-Adapter** | Aus `/openapi.json` kuratierte Werkzeuge erzeugen (nur GET, Auswahl, Tag-Filter) | Mealie sofort nutzbar; generisch | 288 Operationen → **Auswahl/Kuratierung** nötig; Auth je App |
| **B3 Handgeschriebene Adapter** | kleine Funktionen je App (`mealie.week_plan`) | präzise, kompakte Antworten | Aufwand je App, nicht „ohne Code“ |
| **B4 Manifest je App** (Konzept im Audit) | `dkhub.json`: Fähigkeiten, Endpunkte, Anzeige-Typen, Auth | zentrale Freigabe/Anzeige | noch nicht gebaut; Henne-Ei bei Drittapps |
| **B5 Meta-Werkzeug „Werkzeuge suchen“** | Modell bekommt wenige Werkzeuge: `find_tools(Anliegen)`, `call(tool, args)` | skaliert auf viele Operationen | Modell muss zweistufig arbeiten |
Gemeinsam nötig: **Freigabe durch den Admin** je Quelle/Werkzeug, Typ lesen/schreiben, Token **pro Person**, Grenzen (Zeit, Größe, Anzahl).

### C. Darstellung
| Option | Idee | Pro | Contra |
| --- | --- | --- | --- |
| **C1 Markdown** | Modell schreibt Markdown (Tabellen, Listen) | sehr einfach, überall | keine Diagramme/Interaktion |
| **C2 Strukturierte Blöcke** | Antwort = Folge typisierter Blöcke (`text`, `table`, `chart`, `stat`, `list`, `recipe`, `plan`, `status`, `confirm`) per **JSON-Schema**, Frontend rendert mit eigenen React-Komponenten | sicher (kein HTML vom Modell), schön, mobil, testbar | Komponentenkatalog pflegen; Modelle müssen Schema einhalten |
| **C3 Werkzeug-gelieferte UI** | MCP-Werkzeuge liefern UI-Ressourcen (sandbox-iframe, „MCP Apps“-Ansatz) | App bestimmt Darstellung | Sicherheit (Sandbox), HTTPS/CSP, neue Spezifikation, ARM/Handy-Last |
| **C4 Renderer-Registry** | je Werkzeug-/Datentyp ein Renderer (z. B. `lifttrace.get_exercise_progress → Liniendiagramm`), Fallback = Tabelle | deterministisch, kein Modell nötig für die Optik | Aufwand je Datentyp |
Naheliegende Kombination (Hypothese): **C1 als Grundlage + C4 für bekannte Werkzeuge + C2 für Modell-erzeugte Zusammenfassungen**, C3 später.
Diagramme: derzeit **keine** Diagramm-Bibliothek im Projekt; Optionen: eigene kleine SVG-Komponenten (Linie/Balken/Heatmap) oder eine schlanke Bibliothek.

### D. Modell/Anbieter
* Reicht **ein** Modell mit Funktionsaufrufen (Jev entfällt)? Jev dient heute nur der billigen Absichtswahl und verhindert, dass ein Modell URLs/IDs erfindet (der Browser löst IDs auf).
* **Lokales Modell** (z. B. über Ollama auf dem Server/Pi): möglich für Navigation/Katalog, für Datenanalyse eher zu schwach – **unbelegt**.
* Kosten-/Tokenlimit je Person, Anzeige „Dieser Chat sendet … an …“.

### E. Rechte und Sicherheit
* Rollen: Mitglied darf lesen/chatten, Admin darf Verbindungen/Schreibfreigaben verwalten.
* Schreiben nur mit Bestätigungskarte (exakte Parameter), Protokoll (wer/was/wann/Ergebnis, ohne Nutzdaten).
* Ergebnisse als **Daten** markieren; keine Werkzeugbeschreibung der Apps ungeprüft ins Modell (Änderungen → erneute Freigabe); Größen- und Zeitlimits; keine Weitergabe von Tokens an das Modell.
* Tokens **verschlüsselt** ablegen (heute Klartext).

### F. Persistenz und Bedienung
* Verlauf **pro Person** auf dem Server (SQLite im Datenordner) vs. nur Browser; Titel/Suche; Löschen.
* Handy: Blatt über der Navigation; Eingabe mit Vorschlägen („Was esse ich diese Woche?“); Anzeige laufender Werkzeugaufrufe als Statuszeilen.

---

## 7. Vorläufige Richtung (Hypothese des Autors, bitte hinterfragen)

1. **Ein Endpunkt, ein Verlauf**: `/api/chat` als Server-Agent (A1) mit Streaming. Der heutige „Lokal“-Modus wird zum **Rückfall ohne KI**, der KI-Chat verschwindet als eigener Modus.
2. **Werkzeug-Register im Hub** (Datei/Tabelle): Hub-Werkzeuge (Katalog, Navigation, Dienstzustand) + App-Quellen (MCP, später OpenAPI-Adapter). Jede Quelle: Typ, Auth-Verweis (pro Person), freigegebene Werkzeuge, Anzeige-Hinweis.
3. **Darstellung zuerst klein**: Markdown + Tabelle + einfache Diagramm-Komponente; Renderer-Registry für LiftTrace-Werkzeuge als erster echter Test; danach Blöcke (C2).
4. **Mealie als zweiter Prüfstein** über OpenAPI-Adapter mit **kuratierten lesenden** Werkzeugen (Wochenplan, Einkaufsliste, Rezeptsuche), danach ein **schreibendes** mit Bestätigung („Auf Einkaufsliste setzen“).
5. **Pro-Person-Verbindungen** statt hubweit; Mitglieder dürfen chatten.
6. Danach erst: Gespräche speichern, lokale Modelle, MCP-UI-Ressourcen.

Begründung: kleinster Weg zu „drauflosschreiben“, deckt die Prüfmenge aus §4 ab, hält Tokens serverseitig, braucht kaum neue Abhängigkeiten.

---

## 8. Offene Fragen (Antworten ändern die Reihenfolge)

1. Welche **konkreten Fragen** soll der Chat in den ersten Wochen beantworten? (Training, Essensplan, Einkauf, Aufgaben, Dienstzustand?) → bestimmt Werkzeuge und Karten.
2. **Darf Daten-Analyse in die Cloud** (OpenAI), oder soll Privates lokal bleiben?
3. Reicht **lesen**, oder sind **Schreibaktionen** (Einkaufsliste, Training loggen) Pflicht?
4. Sollen **beide Personen** denselben Haushalt/dieselben Daten sehen (Mealie-Haushalt) oder getrennte (Training)?
5. Ist **Jev (TypeSafe)** gewünscht oder darf er entfallen?
6. Wie wichtig sind **Diagramme/Karten** gegenüber „einfach gute Antworten“?
7. Sollen **Gespräche gespeichert** werden?

---

## 9. Einstiegs-Prompt für ein anderes Sprachmodell (kopieren und dieses Dokument mitschicken)

> Du bist Software-Architekt und Produktberater. Lies das beigefügte Dokument **vollständig**. Es beschreibt den KI-Assistenten eines privaten Heimserver-Hubs (DKHub): drei Chat-Modi (Lokal, KI-Chat, Meine Apps) sollen zu **einem** Chat werden, der mit den APIs mehrerer Apps arbeiten und Daten **schön und sicher** darstellen kann. Der Betreiber ist ein einzelner Entwickler; wenig Overhead und wenig Konfiguration im Web sind wichtiger als Vollständigkeit.
> Aufgaben in dieser Reihenfolge:
> 1. Prüfe die Befunde P1–P16: Welche sind **wirklich kritisch**, welche übertrieben, welche fehlen? Begründe knapp.
> 2. Bewerte jede Option in §6 (A–F) gegen die Anforderungen in §5 und die Prüfmenge in §4. Nenne je Bereich **eine Empfehlung** und was sie **nicht** löst.
> 3. Entwirf die **kleinste lauffähige Architektur** für „ein Chat, Daten aus LiftTrace (MCP) und Mealie (REST) mit Diagramm/Tabelle, Schreiben mit Bestätigung“: Komponenten, Datenflüsse, Datenformate (konkret: JSON-Schema der Darstellungs-Blöcke, Werkzeug-Register, Ereignisse des Streams), Rechte je Person.
> 4. Zerlege sie in **5–8 Schritte**, je mit Abnahmekriterium und Test (automatisch/echt), jeder Schritt einzeln auslieferbar.
> 5. Nenne **Risiken** (Sicherheit, Prompt-Injection, Kosten, Datenschutz, Wartung) und je eine Gegenmaßnahme.
> 6. Stelle **höchstens fünf Rückfragen** aus §8, deren Antwort deine Empfehlung ändern würde.
> Regeln: Behandle **[unbelegt]** als unbewiesen. Erfinde keine Funktionen, die nicht im Dokument stehen, und kennzeichne Annahmen. Bevorzuge Lösungen **ohne neue schwere Abhängigkeiten**. Das Modell darf in der Zielarchitektur **kein HTML/JavaScript** erzeugen, das ungeprüft gerendert wird.

---

## 10. Anhang: Beispiele für gewünschte Darstellung

| Nutzer schreibt | Gewünschte Antwort |
| --- | --- |
| „Wie liefen meine letzten Trainings?“ | Karte mit Liste der letzten 5 Einheiten (Datum, Name, Volumen), darunter Liniendiagramm „Gesamtvolumen“ |
| „Wie hat sich mein Bankdrücken entwickelt?“ | Liniendiagramm Maximalgewicht je Einheit, Kennzahl „Rekord: 100 kg × 3“ |
| „Was esse ich diese Woche?“ | Wochenraster Mo–So mit Gerichten (Mealie), Tipp auf ein Gericht öffnet die Rezeptkarte |
| „Setz Milch und Eier auf die Einkaufsliste.“ | Bestätigungskarte „2 Posten zu Einkaufsliste ‚Wocheneinkauf‘ hinzufügen“ [Ja] [Nein] |
| „Zeig die Einkaufsliste.“ | Abhakbare Liste, nach Label gruppiert |
| „Warum ist NutriTrace rot?“ | Statuskarte: Zustand, Neustarts, letzte Fehlerzeilen, Vorschlag „Neu starten“ |
| „Öffne Mealie.“ | Kurzer Text + App öffnet sich (Client-Aktion) |

---

## 11. Anhang: Code-Karte (Assistent)

| Datei | Aufgabe |
| --- | --- |
| `frontend/src/HubChat.jsx`, `assistant/AssistantMessages.jsx`, `AssistantArt.jsx` | Panel, Modus-Umschalter, Nachrichtenanzeige (nur Text + App-Kacheln) |
| `frontend/src/assistant/useAssistantChat.js` | Zustand: 3 Verläufe, Abbrechen, Anfragen an `/api/chat/ai` bzw. `/api/chat/apps` |
| `frontend/src/chatDecision.js`, `assistant/catalogMatch.js` | lokale Regeln und Katalogabgleich (Regex, Deutsch) |
| `frontend/src/assistant/hubTools.js`, `webMcp.js`, `useHubTools.js` | 7 Hub-Werkzeuge, WebMCP-Anbindung mit lokalem Rückfall |
| `frontend/src/assistant/AppsAccess.jsx` | Passwort, Datenschutzhinweis, Profil („Meine Apps“) |
| `frontend/src/director/McpPanel.jsx` | Verbindung einer App (Token) |
| `backend/chat_ai.py`, `chat_routing.py` | Jev-Absichten (`ROUTES`, 11), OpenAI-Empfehlung mit JSON-Schema |
| `backend/mcp_assistant.py`, `mcp_client.py` | Verbindungsspeicher, OpenAI-Werkzeugschleife, MCP-Client (Streamable HTTP, Protokoll 2025-03-26) |
| `backend/admin_auth.py`, `accounts.py` | Rechte (`authorize_member` für `/api/chat/ai`, `authorize_private` für `/api/chat/apps`) |
| Tests | `backend/tests/test_chat_ai.py`, `test_mcp_assistant.py`; `frontend/e2e/assistant.spec.js`, `webmcp.spec.js`, `mcp.spec.js`; `frontend/integration/jev-control.spec.js` (echter Browser + FastAPI, Anbieter simuliert) |
