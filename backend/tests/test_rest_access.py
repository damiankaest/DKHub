"""Services without MCP: their OpenAPI description becomes reading tools; checked against real Mealie answers."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient

import assistant_chat
import connect_help
import main
import rest_access

client = TestClient(main.app)
ORIGIN = {"Origin": "http://testserver"}
SERVICE = "dkhub-" + "c" * 32
FIXTURES = Path(__file__).parent / "fixtures" / "mealie"
SPEC = json.loads((FIXTURES / "openapi_trimmed.json").read_text(encoding="utf-8"))
PLAN = json.loads((FIXTURES / "mealplans.json").read_text(encoding="utf-8"))["data"]
TOKEN = "mealie-token-of-damian"
SEEN = []


class Mealie(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, body, kind="application/json"):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):  # no MCP here: the MCP probe and the MCP handshake both fail like on a real REST-only app
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send(404, {"detail": "Not Found"})

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/openapi.json":
            return self.send(200, SPEC)
        SEEN.append((self.headers.get("Authorization"), self.path))
        if self.headers.get("Authorization") != f"Bearer {TOKEN}":
            return self.send(401, {"detail": "Unauthorized"})
        if url.path == "/api/users/self":
            return self.send(200, {"id": "u1", "username": "test"})
        if url.path == "/api/households/mealplans":
            return self.send(200, PLAN)
        self.send(404, {"detail": "nope"})


@pytest.fixture
def hub(monkeypatch, tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Mealie)
    Thread(target=server.serve_forever, daemon=True).start()
    SEEN.clear()
    assistant_chat.SEEN.clear()
    connect_help.CACHE.clear()
    for name, value in {"DKHUB_ADMIN_PASSWORD": "env-secret", "DKHUB_NO_AUTH": "0", "DKDIRECTOR_BIND_IP": "127.0.0.1",
                        "DKHUB_MCP_FILE": str(tmp_path / "mcp.json")}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("DKHUB_ASSISTANT_DATA", raising=False)
    monkeypatch.setattr(main, "CATALOG", tmp_path / "apps.json")
    monkeypatch.setattr(assistant_chat.settings, "config", lambda: {"enabled": True, "openai_key": "sk-test", "openai_model": "m"})
    service = {"id": SERVICE, "name": "Mealie", "image": "ghcr.io/mealie-recipes/mealie:v3", "state": "running",
               "host_ip": "127.0.0.1", "host_port": server.server_address[1]}
    monkeypatch.setattr(main, "director_request", lambda *args: [service])
    admin = client.post("/api/accounts/setup", headers=ORIGIN,
                        json={"name": "Damian", "password": "lange-passphrase", "admin_password": "env-secret"}).json()
    yield {"service": service, "damian": {**ORIGIN, "X-DKHub-Session": admin["token"]}}
    server.shutdown()


def test_every_get_operation_becomes_a_reading_tool_and_nothing_else():
    tools = {tool["name"]: tool for tool in rest_access.tools_from_openapi(SPEC)}
    assert {"get_all_api_households_mealplans_get", "get_one_api_households_mealplans__item_id__get"} <= set(tools) or len(tools) >= 5
    plans = next(tool for tool in tools.values() if tool["http"]["path"] == "/api/households/mealplans")
    assert set(plans["schema"]["properties"]) >= {"start_date", "end_date"} and plans["annotations"] == {"readOnlyHint": True}
    one = next(tool for tool in tools.values() if tool["http"]["path"] == "/api/households/mealplans/{item_id}")
    assert one["schema"]["required"] == ["item_id"]
    assert all(tool["http"]["method"] == "GET" for tool in tools.values())  # POST and DELETE of the same paths are never derived


def test_a_named_header_is_used_when_the_openapi_says_so_and_bearer_otherwise():
    assert rest_access.auth_of(SPEC) == {"header": "Authorization", "prefix": "Bearer "}
    keyed = {"components": {"securitySchemes": {"k": {"type": "apiKey", "in": "header", "name": "secretkey"}}}}
    assert rest_access.auth_of(keyed) == {"header": "secretkey", "prefix": ""}
    evil = {"components": {"securitySchemes": {"k": {"type": "apiKey", "in": "header", "name": "x\r\nHost: evil"}}}}
    assert rest_access.auth_of(evil)["header"] == "Authorization"


def test_a_service_without_mcp_connects_over_openapi_and_the_pasted_token_is_checked(hub):
    wrong = client.post(f"/api/access/{SERVICE}/connect", headers=hub["damian"], json={"token": "falscher-token-123"})
    assert wrong.status_code == 422 and "nicht akzeptiert" in wrong.json()["detail"]
    done = client.post(f"/api/access/{SERVICE}/connect", headers=hub["damian"], json={"token": TOKEN})
    assert done.status_code == 200 and done.json()["connected"] is True and done.json()["kind"] == "rest"
    assert any(tool["name"].endswith("mealplans_get") or "mealplans" in tool["name"] for tool in done.json()["tools"])


def test_the_client_only_sends_declared_arguments_with_the_persons_token_and_quotes_path_values(hub):
    client.post(f"/api/access/{SERVICE}/connect", headers=hub["damian"], json={"token": TOKEN})
    import app_access
    account = client.get("/api/accounts/session", headers=hub["damian"]).json()["user"]["id"]
    rest = app_access.client_for(account, hub["service"])
    plans = next(name for name, tool in rest.tools.items() if tool["http"]["path"] == "/api/households/mealplans")
    answer = json.loads(rest.call(plans, {"start_date": "2026-12-14", "end_date": "2026-12-20"}))
    assert [row["title"] for row in answer["items"]] == ["Linsensuppe", "Pasta Test", "Gemüsepfanne"]
    assert SEEN[-1] == (f"Bearer {TOKEN}", "/api/households/mealplans?start_date=2026-12-14&end_date=2026-12-20")
    for bad in ({"start_date": "x", "other": "1"}, {"start_date": {"a": 1}}):
        with pytest.raises(Exception):
            rest.call(plans, bad)
    one = next(name for name, tool in rest.tools.items() if tool["http"]["path"].endswith("{item_id}"))
    assert "404" in rest.call(one, {"item_id": "../../etc/passwd"})
    assert SEEN[-1][1] == "/api/households/mealplans/..%2F..%2Fetc%2Fpasswd"


def test_a_rejected_token_later_says_so_in_plain_words(hub):
    client.post(f"/api/access/{SERVICE}/connect", headers=hub["damian"], json={"token": TOKEN})
    import app_access
    account = client.get("/api/accounts/session", headers=hub["damian"]).json()["user"]["id"]
    stored = app_access.load()
    stored["grants"][SERVICE][account]["token"] = "abgelaufen-und-ungueltig"
    app_access.save(stored)
    rest = app_access.client_for(account, hub["service"])
    plans = next(name for name, tool in rest.tools.items() if tool["http"]["path"] == "/api/households/mealplans")
    assert rest.call(plans, {"start_date": "2026-12-14", "end_date": "2026-12-20"}).startswith("Fehler des Werkzeugs: Der Dienst hat den Zugang abgelehnt")


def test_the_chat_searches_a_big_service_and_answers_with_the_week_plan(hub, monkeypatch):
    client.post(f"/api/access/{SERVICE}/connect", headers=hub["damian"], json={"token": TOKEN})
    monkeypatch.setattr(assistant_chat, "BIG", 2)  # the trimmed spec has few tools; treat this one as big
    plans = next(tool["name"] for tool in rest_access.tools_from_openapi(SPEC) if tool["http"]["path"] == "/api/households/mealplans")
    sent = []

    def model(key, body):
        sent.append(json.loads(json.dumps(body)))
        step = len(sent)
        names = [t["name"] for t in body.get("tools", [])]
        if step == 1:
            assert [n for n in names if n != "oeffnen"] == ["endpunkte_suchen"]  # a big service is searched, not offered whole
            return {"output": [{"type": "function_call", "name": "endpunkte_suchen", "call_id": "s",
                                "arguments": json.dumps({"app": "Mealie", "stichworte": "meal plan"})}]}
        if step == 2:
            call = next(n for n in names if n.endswith(plans))
            return {"output": [{"type": "function_call", "name": call, "call_id": "c",
                                "arguments": json.dumps({"start_date": "2026-12-14", "end_date": "2026-12-20"})}]}
        return {"output": [{"type": "message", "content": [{"type": "output_text", "text": "Am Montag gibt es Linsensuppe."}]}]}

    monkeypatch.setattr(assistant_chat, "call_model", model)
    answer = client.post("/api/chat", headers=hub["damian"], json={"message": "Was gibt es diese Woche zu essen?"}).json()
    assert answer["used"] == [{"app": "Mealie", "tool": plans}]
    table = answer["blocks"][1]
    assert table["type"] == "table" and table["title"] == "3 Einträge" and "Title" in table["columns"] and "Group" not in " ".join(table["columns"])
    assert [row["cells"][table["columns"].index("Title")] for row in table["rows"]] == ["Linsensuppe", "Pasta Test", "Gemüsepfanne"]
    assert "Linsensuppe" in json.dumps(sent[2], ensure_ascii=False)  # the model learns the preview, not the whole answer
    assert "c9cb37de" not in json.dumps(sent[2])  # ids of the household stay out of the preview
