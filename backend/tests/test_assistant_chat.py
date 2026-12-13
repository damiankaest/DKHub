"""/api/chat: account, automatic tool discovery, data switch, summaries for the model, server-side choices, connecting in the chat, limits."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from fastapi.testclient import TestClient

import assistant_chat
import connect_help
import main

client = TestClient(main.app)
ORIGIN = {"Origin": "http://testserver"}
SERVICE = "dkhub-" + "b" * 32
FIXTURES = Path(__file__).parent / "fixtures" / "lifttrace"
TOKENS = {"token-of-damian": "Damian", "token-of-lena!": "Lena"}
RECORDS = "Rekord 82 kg, privat"


def fixture(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))["data"]


class App(BaseHTTPRequestHandler):
    calls = []  # (person, tool, arguments)

    def log_message(self, *args):
        pass

    def do_POST(self):
        message = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        who = TOKENS.get(self.headers.get("Authorization", "").removeprefix("Bearer "))
        status, body = 200, None
        if not who:
            status, body = 401, "{}"
        elif "id" not in message:
            status, body = 202, ""
        else:
            method, params = message["method"], message.get("params") or {}
            if method == "tools/call":
                App.calls.append((who, params["name"], params["arguments"]))
                name = params["arguments"].get("exercise_name")
                if params["name"] == "get_exercise_progress":
                    text = json.dumps(fixture("progress_filled" if name == "Barbell Bench Press - Medium Grip" else "progress_ambiguous_partial"))
                elif params["name"] == "get_workouts":
                    text = json.dumps({"workouts": [{"date": "2026-12-10", "name": "Push", "sets": 12}, {"date": "2026-12-12", "name": "Pull", "sets": 14}]})
                else:
                    text = RECORDS
                result = {"content": [{"type": "text", "text": text}]}
            elif method == "tools/list":
                result = {"tools": [
                    {"name": "get_exercise_progress", "description": "Progress", "inputSchema": {"type": "object", "properties": {"exercise_name": {"type": "string"}}}},
                    {"name": "get_records", "description": "Records", "inputSchema": {"type": "object", "properties": {}}},
                    {"name": "get_workouts", "description": "Workouts", "inputSchema": {"type": "object", "properties": {}}},
                    {"name": "log_set", "description": "Write a set"},
                    {"name": "get_and_wipe", "description": "Looks like reading", "annotations": {"destructiveHint": True}}]}
            else:
                result = {"protocolVersion": "2025-03-26"}
            body = json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result})
        raw = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class Model:
    """A scripted model: each step gets the request body and returns the response."""

    def __init__(self, *steps):
        self.steps, self.bodies = list(steps), []

    def __call__(self, key, body):
        self.bodies.append(json.loads(json.dumps(body)))
        return self.steps.pop(0)(body)


def asks(name, arguments, call_id="c1"):
    return lambda body: {"output": [{"type": "function_call", "name": name, "arguments": json.dumps(arguments), "call_id": call_id}]}


def says(text):
    return lambda body: {"output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}]}


HELP = says(json.dumps({"steps": ["Öffne die Einstellungen der App.", "Erzeuge einen Token mit Leserechten.", "Füge ihn hier im Chat ein."], "open_path": "/#/settings"}))


def tool_name(body, tool):
    return next((t["name"] for t in body.get("tools", []) if t["name"].endswith("__" + tool)), None)


@pytest.fixture
def hub(monkeypatch, tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), App)
    Thread(target=server.serve_forever, daemon=True).start()
    App.calls = []
    assistant_chat.RECENT.clear()
    assistant_chat.CHOICES.clear()
    assistant_chat.SEEN.clear()
    connect_help.CACHE.clear()
    monkeypatch.delenv("DKHUB_ASSISTANT_DATA", raising=False)  # the default is on
    for name, value in {"DKHUB_ADMIN_PASSWORD": "env-secret", "DKHUB_NO_AUTH": "0", "DKDIRECTOR_BIND_IP": "127.0.0.1",
                        "DKHUB_MCP_FILE": str(tmp_path / "mcp.json")}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(main, "CATALOG", tmp_path / "apps.json")
    monkeypatch.setattr(assistant_chat.settings, "config", lambda: {"enabled": True, "openai_key": "sk-test", "openai_model": "m"})
    service = {"id": SERVICE, "name": "LiftTrace", "image": "traceapps/lifttrace:1", "state": "running",
               "host_ip": "127.0.0.1", "host_port": server.server_address[1]}
    monkeypatch.setattr(main, "director_request", lambda *args: [service])
    admin = client.post("/api/accounts/setup", headers=ORIGIN,
                        json={"name": "Damian", "password": "lange-passphrase", "admin_password": "env-secret"}).json()
    owner = {**ORIGIN, "X-DKHub-Session": admin["token"]}
    invite = client.post("/api/accounts/invites", headers=owner, json={"role": "member"}).json()
    lena = client.post(f"/api/accounts/invites/{invite['token']}/accept", headers=ORIGIN,
                       json={"name": "Lena", "password": "noch-ein-passwort"}).json()
    yield {"service": service, "damian": owner, "lena": {**ORIGIN, "X-DKHub-Session": lena["token"]}}
    server.shutdown()


def connect(headers, token):
    assert client.post(f"/api/access/{SERVICE}/connect", headers=headers, json={"token": token}).status_code == 200


def talk(headers, model, monkeypatch, message="Wie entwickelt sich mein Bankdrücken?"):
    monkeypatch.setattr(assistant_chat, "call_model", model)
    return client.post("/api/chat", headers=headers, json={"message": message})


def test_the_chat_needs_an_account_and_a_model(hub, monkeypatch):
    assert client.post("/api/chat", headers=ORIGIN, json={"message": "Hallo"}).status_code == 401
    assert client.post("/api/chat", headers={**ORIGIN, "X-DKHub-Admin": "env-secret"}, json={"message": "Hallo"}).status_code == 401
    monkeypatch.setattr(assistant_chat.settings, "config", lambda: {"enabled": False, "openai_key": "", "openai_model": "m"})
    assert client.post("/api/chat", headers=hub["damian"], json={"message": "Hallo"}).status_code == 503


def test_with_data_off_no_tool_is_offered_and_no_app_is_called(hub, monkeypatch):
    connect(hub["damian"], "token-of-damian")
    monkeypatch.setenv("DKHUB_ASSISTANT_DATA", "off")  # the hub-wide emergency switch
    model = Model(says("Ich habe keinen Zugriff auf deine Apps."))
    answer = talk(hub["damian"], model, monkeypatch).json()
    assert answer["data"] == "off" and answer["blocks"][0]["text"].startswith("Ich habe keinen Zugriff")
    assert [t["name"] for t in model.bodies[0]["tools"]] == ["oeffnen"] and App.calls == []  # opening an app is no app data


def test_summary_mode_shows_the_person_the_chart_and_gives_the_model_only_aggregates(hub, monkeypatch):
    connect(hub["damian"], "token-of-damian")
    model = Model(lambda body: asks(tool_name(body, "get_exercise_progress"), {"exercise_name": "Barbell Bench Press - Medium Grip"})(body),
                  says("Das Höchstgewicht steigt."))
    answer = talk(hub["damian"], model, monkeypatch).json()
    text, chart = answer["blocks"]
    assert text["text"] == "Das Höchstgewicht steigt." and chart["type"] == "line_chart"
    assert [p["y"] for p in chart["series"][0]["points"]] == [50, 55, 57.5]  # the person sees every value
    assert answer["used"] == [{"app": "LiftTrace", "tool": "get_exercise_progress"}]
    sent = json.dumps(model.bodies[1], ensure_ascii=False)
    assert "3 Werte" in sent and "57.5" in sent and "höchster 57.5" in sent
    assert '"progress"' not in sent and "2026-11-12" not in sent and "55" not in sent  # nothing from the middle
    assert App.calls == [("Damian", "get_exercise_progress", {"exercise_name": "Barbell Bench Press - Medium Grip"})]


def test_every_reading_tool_is_offered_without_any_list_and_writing_tools_never(hub, monkeypatch):
    connect(hub["damian"], "token-of-damian")
    model = Model(says("ok"))
    talk(hub["damian"], model, monkeypatch)
    # Nothing was configured. log_set could write and get_and_wipe says it destroys, so neither is offered.
    assert [t["name"].split("__")[1] for t in model.bodies[0]["tools"] if "__" in t["name"]] == ["get_exercise_progress", "get_records", "get_workouts"]


def test_a_tool_the_model_invents_or_that_was_not_offered_is_not_called(hub, monkeypatch):
    connect(hub["damian"], "token-of-damian")
    model = Model(asks("a0__log_set", {"x": 1}), asks("a0__get_and_wipe", {}, "c2"), says("Fertig."))
    talk(hub["damian"], model, monkeypatch)
    assert App.calls == []
    assert "nicht verfügbar" in json.dumps(model.bodies[1], ensure_ascii=False)


def test_two_accounts_get_their_own_data_and_a_person_without_connection_gets_no_tool(hub, monkeypatch):
    connect(hub["damian"], "token-of-damian")
    lena_model = Model(says("Ohne Verbindung."))
    talk(hub["lena"], lena_model, monkeypatch)
    assert [t["name"] for t in lena_model.bodies[0]["tools"]] == ["oeffnen", "verbinden"]  # she can only open apps or be asked to connect
    assert App.calls == []
    connect(hub["lena"], "token-of-lena!")
    for headers in (hub["damian"], hub["lena"]):
        model = Model(lambda body: asks(tool_name(body, "get_exercise_progress"), {"exercise_name": "Barbell Bench Press - Medium Grip"})(body), says("."))
        talk(headers, model, monkeypatch)
    assert [who for who, _, _ in App.calls] == ["Damian", "Lena"]


def test_an_ambiguous_answer_becomes_a_choice_only_its_owner_can_use_once(hub, monkeypatch):
    connect(hub["damian"], "token-of-damian")
    connect(hub["lena"], "token-of-lena!")
    model = Model(lambda body: asks(tool_name(body, "get_exercise_progress"), {"exercise_name": "bench press"})(body), says("Bitte wähle."))
    choice = talk(hub["damian"], model, monkeypatch).json()["blocks"][1]
    assert choice["type"] == "choice"
    assert "Die Person sieht eine Auswahl" in json.dumps(model.bodies[1], ensure_ascii=False)
    assert "Barbell Bench Press - Medium Grip" not in json.dumps(model.bodies[1])  # candidates stay with the person
    option = choice["options"][0]["id"]
    assert all("tool" not in o for o in choice["options"])
    assert client.post("/api/chat/choose", headers=hub["lena"], json={"id": option}).status_code == 410  # not hers
    App.calls.clear()
    picked = client.post("/api/chat/choose", headers=hub["damian"], json={"id": option})
    assert picked.status_code == 200 and picked.json()["blocks"][0]["type"] == "line_chart"
    assert App.calls == [("Damian", "get_exercise_progress", {"exercise_name": "Barbell Bench Press - Medium Grip"})]
    assert client.post("/api/chat/choose", headers=hub["damian"], json={"id": option}).status_code == 410  # once


def test_a_choice_is_refused_when_data_access_was_switched_off_meanwhile(hub, monkeypatch):
    connect(hub["damian"], "token-of-damian")
    model = Model(lambda body: asks(tool_name(body, "get_exercise_progress"), {"exercise_name": "bench press"})(body), says("."))
    option = talk(hub["damian"], model, monkeypatch).json()["blocks"][1]["options"][0]["id"]
    monkeypatch.setenv("DKHUB_ASSISTANT_DATA", "off")
    App.calls.clear()
    assert client.post("/api/chat/choose", headers=hub["damian"], json={"id": option}).status_code == 409
    assert App.calls == []


def test_a_tool_without_profile_still_answers_with_text_and_a_generic_summary(hub, monkeypatch):
    connect(hub["damian"], "token-of-damian")
    model = Model(lambda body: asks(tool_name(body, "get_records"), {})(body), says("Hier ist es."))
    answer = talk(hub["damian"], model, monkeypatch).json()
    assert answer["blocks"][1] == {"type": "text", "text": RECORDS}
    assert "Die Person sieht die Antwort selbst" in json.dumps(model.bodies[1], ensure_ascii=False)


def test_a_list_without_profile_is_shown_as_a_table_and_the_model_gets_size_and_a_preview(hub, monkeypatch):
    connect(hub["damian"], "token-of-damian")
    model = Model(lambda body: asks(tool_name(body, "get_workouts"), {})(body), says("Zuletzt Pull."))
    answer = talk(hub["damian"], model, monkeypatch, "Was war mein letztes Workout?").json()
    assert answer["blocks"][1] == {"type": "table", "title": "2 Einträge", "columns": ["Date", "Name", "Sets"],
                                   "rows": [{"cells": ["2026-12-10", "Push", 12]}, {"cells": ["2026-12-12", "Pull", 14]}]}
    sent = json.dumps(model.bodies[1], ensure_ascii=False)
    assert "2 Einträge. Die ersten:" in sent and "name: Pull" in sent


def test_nested_lists_become_folded_detail_tables_and_a_single_record_a_card():
    rows = [{"exercise_id": 2044, "exercise_name": "Cable Bench Press", "superset_id": None, "sets": [
        {"reps": 10, "weight": 30, "completed": False, "warmup": False, "rpe": None},
        {"reps": 10, "weight": 32.5, "completed": True, "warmup": False, "rpe": 8}]}]
    (table,) = assistant_chat.rich({"exercises": rows})
    assert table["columns"] == ["Exercise name"] and table["rows"][0]["cells"] == ["Cable Bench Press"]
    detail = table["rows"][0]["details"][0]
    assert detail["title"] == "Sets (2)" and detail["columns"] == ["Reps", "Weight", "Completed", "Warmup", "Rpe"]
    assert detail["rows"] == [[10, 30, False, False, None], [10, 32.5, True, False, 8]]
    card, sets = assistant_chat.rich({"date": "2026-12-13", "name": "Chest Day", "completed": True, "user_id": "x", "sets": [{"reps": 5}]})
    assert card == {"type": "fields", "title": None, "items": [{"label": "Date", "value": "2026-12-13"}, {"label": "Name", "value": "Chest Day"}, {"label": "Completed", "value": True}]}
    assert sets["type"] == "table" and sets["title"] == "Sets"
    assert assistant_chat.rich("just text") is None and assistant_chat.rich({"a": [], "b": {}}) is None and assistant_chat.rich([{"tags": ["a"]}]) is None
    assert len(assistant_chat.rich([{"n": i} for i in range(80)])[0]["rows"]) == 50  # a long list is cut, and the title says so


def test_nested_lists_are_readable_untruncated_and_without_technical_ids(hub, monkeypatch):
    rows = [{"exercise_id": 2044, "exercise_name": "Cable Bench Press", "superset_id": None, "sets": [
        {"reps": 10, "weight": 30, "completed": False, "warmup": False, "rpe": None},
        {"reps": 10, "weight": 32.5, "completed": True, "warmup": False, "rpe": 8}]}]
    text = assistant_chat.plain({"exercises": rows}, "")
    assert text.splitlines() == ["1 Einträge:", "• exercise_name: Cable Bench Press",
                                 "   sets 1: reps: 10, weight: 30, completed: nein, warmup: nein",
                                 "   sets 2: reps: 10, weight: 32.5, completed: ja, warmup: nein, rpe: 8"]
    assert "…" not in text and "2044" not in text and "null" not in text and "None" not in text


def test_the_model_can_open_an_app_of_the_hub_and_only_one_that_exists(hub, monkeypatch):
    names = [a["name"] for a in client.get("/api/apps").json()]
    ok = talk(hub["damian"], Model(asks("oeffnen", {"app": names[0]}), says("Ich öffne sie.")), monkeypatch, "öffne mir die Ansicht").json()
    assert {"type": "open_app", "name": names[0]} in ok["blocks"]
    no = talk(hub["damian"], Model(asks("oeffnen", {"app": "Gibt es nicht"}), says("Hm.")), monkeypatch).json()
    assert all(b["type"] != "open_app" for b in no["blocks"])


def test_a_missing_connection_is_asked_for_in_the_chat_with_a_field_for_the_token(hub, monkeypatch):
    model = Model(lambda body: asks("verbinden", {"app": "LiftTrace"})(body), HELP, says("Ich warte auf deinen Zugang."))
    answer = talk(hub["lena"], model, monkeypatch, "Was war mein letztes Workout?").json()
    block = answer["blocks"][1]
    assert block["type"] == "connect" and block["service_id"] == SERVICE and block["researched"] is True
    assert block["steps"][0] == "Öffne die Einstellungen der App." and block["open"] == {"port": hub["service"]["host_port"], "path": "/#/settings"}
    # The research asked for how to get a token: only public facts about the app, never the person or the question.
    research = json.dumps(model.bodies[1], ensure_ascii=False)
    assert "traceapps/lifttrace:1" in research and "web_search" in research
    assert "Lena" not in research and "Workout" not in research
    assert App.calls == []


def test_the_instructions_come_from_the_model_for_any_service_and_a_bad_answer_falls_back_to_generic_steps(hub, monkeypatch):
    model = Model(lambda body: asks("verbinden", {"app": "LiftTrace"})(body), says("kein JSON, nur Text"), says("noch einmal kein JSON"), says("Warte."))
    block = talk(hub["lena"], model, monkeypatch).json()["blocks"][1]
    assert block["researched"] is False and block["steps"][-1].endswith("hier ein.") and "open" not in block
    # A path that leaves the app is dropped, the steps stay.
    connect_help.CACHE.clear()
    evil = says(json.dumps({"steps": ["Öffne die Einstellungen.", "Füge den Token hier ein."], "open_path": "//evil.example/x"}))
    block = talk(hub["lena"], Model(lambda body: asks("verbinden", {"app": "LiftTrace"})(body), evil, says("Warte.")), monkeypatch).json()["blocks"][1]
    assert block["researched"] is True and "open" not in block


def test_the_admin_confirms_the_old_shared_access_in_the_chat_and_nobody_else_gets_it(hub, monkeypatch):
    import mcp_assistant
    mcp_assistant.save_store({"services": {SERVICE: {"token": "token-of-damian", "path": "/api/mcp", "image": "traceapps/lifttrace:1",
                                                      "name": "LiftTrace", "tools": [{"name": "get_workouts", "description": "Workouts"}]}}})
    ask = lambda body: asks("verbinden", {"app": "LiftTrace"})(body)
    lena = talk(hub["lena"], Model(ask, HELP, says("Warte.")), monkeypatch).json()["blocks"][1]
    assert lena["type"] == "connect"  # a member is never offered the shared token
    damian = talk(hub["damian"], Model(ask, says("Warte.")), monkeypatch).json()["blocks"][1]
    assert damian["type"] == "choice" and [o["label"][:2] for o in damian["options"]] == ["Ja", "Ne"]
    assert mcp_assistant.load_store()["services"].get(SERVICE)  # nothing moved until the person agreed
    done = client.post("/api/chat/choose", headers=hub["damian"], json={"id": damian["options"][0]["id"]})
    assert done.status_code == 200 and "verbunden" in done.json()["blocks"][0]["text"]
    assert not mcp_assistant.load_store()["services"].get(SERVICE)
    assert client.post(f"/api/access/{SERVICE}/status", headers=hub["lena"]).json()["connected"] is False


def test_declining_connects_nothing(hub, monkeypatch):
    import mcp_assistant
    mcp_assistant.save_store({"services": {SERVICE: {"token": "token-of-damian", "path": "/api/mcp", "image": "traceapps/lifttrace:1",
                                                      "name": "LiftTrace", "tools": []}}})
    block = talk(hub["damian"], Model(asks("verbinden", {"app": "LiftTrace"}), says("Warte.")), monkeypatch).json()["blocks"][1]
    answer = client.post("/api/chat/choose", headers=hub["damian"], json={"id": block["options"][1]["id"]})
    assert answer.status_code == 200 and mcp_assistant.load_store()["services"].get(SERVICE)


def test_asking_to_connect_an_unknown_app_does_nothing(hub, monkeypatch):
    answer = talk(hub["lena"], Model(asks("verbinden", {"app": "Gibt es nicht"}), says("Hm.")), monkeypatch).json()
    assert [b["type"] for b in answer["blocks"]] == ["text"]


def test_each_person_has_a_limit(hub, monkeypatch):
    monkeypatch.setattr(assistant_chat, "CHAT_LIMIT", (2, 600))
    model = Model(says("1"), says("2"), says("3"))
    codes = [talk(hub["damian"], model, monkeypatch).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert talk(hub["lena"], Model(says("hi")), monkeypatch).status_code == 200  # the limit is per person


def test_other_services_and_other_shapes_look_good_too():
    """Generic by construction: nothing below is about the app the data came from."""
    recipe = {"name": "Linsensuppe", "rating": 4.5, "updatedAt": "2026-12-01T10:00:00Z", "tags": ["Suppe", "Vegan"],
              "recipeIngredient": [{"quantity": 200, "unit": {"name": "g"}, "food": {"name": "Linsen"}, "note": ""},
                                   {"quantity": 1, "unit": None, "food": {"name": "Zwiebel"}, "note": "gewürfelt"}]}
    card, ingredients = assistant_chat.rich(recipe)
    assert [(i["label"], i["value"]) for i in card["items"]] == [("Name", "Linsensuppe"), ("Rating", 4.5), ("Tags", "Suppe, Vegan")]  # no bookkeeping
    assert ingredients["columns"] == ["Quantity", "Unit", "Food", "Note"]
    food = ingredients["columns"].index("Food")
    assert [row["cells"][food] for row in ingredients["rows"]] == ["Linsen", "Zwiebel"]  # an object with a name is shown by its name
    tasks = [{"id": 1, "title": "Müll raus", "dueDate": "2026-12-14", "done": False, "kind": "chore"},
             {"id": 2, "title": "Einkaufen", "dueDate": "2026-12-15", "done": True, "kind": "chore"},
             {"id": 3, "title": "Steuer", "dueDate": "2026-12-20", "done": False, "kind": "chore"}]
    (table,) = assistant_chat.rich(tasks)
    assert table["columns"] == ["Due date", "Title", "Done"]  # dates first, then names; "kind" is the same everywhere and left out
    (words,) = assistant_chat.rich(["Äpfel", "Brot"])
    assert words["columns"] == ["Wert"] and [r["cells"] for r in words["rows"]] == [["Äpfel"], ["Brot"]]
    (nested,) = assistant_chat.rich({"user": {"name": "Damian", "address": {"city": "X"}}, "stats": {"visits": 3}})
    assert [(i["label"], i["value"]) for i in nested["items"]] == [("User › Name", "Damian"), ("User › Address › City", "X"), ("Stats › Visits", 3)]
