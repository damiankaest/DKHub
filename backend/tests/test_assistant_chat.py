"""/api/chat: account, allow-list, data mode, aggregates for the model, server-side choices, limits."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from fastapi.testclient import TestClient

import assistant_chat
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
                else:
                    text = RECORDS
                result = {"content": [{"type": "text", "text": text}]}
            elif method == "tools/list":
                result = {"tools": [
                    {"name": "get_exercise_progress", "description": "Progress", "inputSchema": {"type": "object", "properties": {"exercise_name": {"type": "string"}}}},
                    {"name": "get_records", "description": "Records", "inputSchema": {"type": "object", "properties": {}}},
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


def tool_name(body, tool):
    return next((t["name"] for t in body.get("tools", []) if t["name"].endswith("__" + tool)), None)


@pytest.fixture
def hub(monkeypatch, tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), App)
    Thread(target=server.serve_forever, daemon=True).start()
    App.calls = []
    assistant_chat.RECENT.clear()
    assistant_chat.CHOICES.clear()
    for name, value in {"DKHUB_ADMIN_PASSWORD": "env-secret", "DKHUB_NO_AUTH": "0", "DKDIRECTOR_BIND_IP": "127.0.0.1",
                        "DKHUB_MCP_FILE": str(tmp_path / "mcp.json"), "DKHUB_ASSISTANT_DATA": "summary",
                        "DKHUB_ASSISTANT_TOOLS": "LiftTrace:get_exercise_progress, LiftTrace:log_set, LiftTrace:get_and_wipe"}.items():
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
    monkeypatch.delenv("DKHUB_ASSISTANT_DATA")  # the default
    model = Model(says("Ich habe keinen Zugriff auf deine Apps."))
    answer = talk(hub["damian"], model, monkeypatch).json()
    assert answer["data"] == "off" and answer["blocks"][0]["text"].startswith("Ich habe keinen Zugriff")
    assert "tools" not in model.bodies[0] and App.calls == []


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


def test_only_allow_listed_reading_tools_are_offered(hub, monkeypatch):
    connect(hub["damian"], "token-of-damian")
    model = Model(says("ok"))
    talk(hub["damian"], model, monkeypatch)
    # get_records is not on the list; log_set and get_and_wipe are, but they could write or delete.
    assert [t["name"].split("__")[1] for t in model.bodies[0]["tools"]] == ["get_exercise_progress"]


def test_a_tool_the_model_invents_or_that_was_not_offered_is_not_called(hub, monkeypatch):
    connect(hub["damian"], "token-of-damian")
    model = Model(asks("a0__log_set", {"x": 1}), asks("a0__get_records", {}, "c2"), says("Fertig."))
    talk(hub["damian"], model, monkeypatch)
    assert App.calls == []
    assert "nicht verfügbar" in json.dumps(model.bodies[1], ensure_ascii=False)


def test_two_accounts_get_their_own_data_and_a_person_without_connection_gets_no_tool(hub, monkeypatch):
    connect(hub["damian"], "token-of-damian")
    lena_model = Model(says("Ohne Verbindung."))
    talk(hub["lena"], lena_model, monkeypatch)
    assert "tools" not in lena_model.bodies[0]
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


def test_a_tool_without_profile_is_shown_as_text_and_the_model_does_not_see_it(hub, monkeypatch):
    connect(hub["damian"], "token-of-damian")
    monkeypatch.setenv("DKHUB_ASSISTANT_TOOLS", "LiftTrace:get_records")
    model = Model(lambda body: asks(tool_name(body, "get_records"), {})(body), says("Hier ist es."))
    answer = talk(hub["damian"], model, monkeypatch).json()
    assert answer["blocks"][1] == {"type": "text", "text": RECORDS}
    assert RECORDS not in json.dumps(model.bodies[1], ensure_ascii=False)


def test_each_person_has_a_limit(hub, monkeypatch):
    monkeypatch.setattr(assistant_chat, "CHAT_LIMIT", (2, 600))
    model = Model(says("1"), says("2"), says("3"))
    codes = [talk(hub["damian"], model, monkeypatch).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert talk(hub["lena"], Model(says("hi")), monkeypatch).status_code == 200  # the limit is per person
