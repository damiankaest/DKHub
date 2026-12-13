"""App access per account: two accounts at one service, nobody inherits the hub-wide token."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from fastapi.testclient import TestClient

import app_access
import main
import mcp_assistant

client = TestClient(main.app)
ORIGIN = {"Origin": "http://testserver"}
SERVICE = "dkhub-" + "a" * 32
TOKENS = {"token-of-damian": "Damian", "token-of-lena!": "Lena", "old-shared-token": "hubweit"}


class Fake(BaseHTTPRequestHandler):
    seen = []  # (who the token belongs to, method)

    def log_message(self, *args):
        pass

    def do_POST(self):
        message = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        who = TOKENS.get(self.headers.get("Authorization", "").removeprefix("Bearer "))
        body, status = ("{}", 401) if not who else (None, 200)
        if who:
            Fake.seen.append((who, message["method"]))
            if "id" not in message:
                status, body = 202, ""
            else:
                result = {"initialize": {"protocolVersion": "2025-03-26"},
                          "tools/list": {"tools": [{"name": "anything_at_all", "description": "A tool nobody planned for"}]},
                          "tools/call": {"content": [{"type": "text", "text": f"data of {who}"}]}}[message["method"]]
                body = json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result})
        raw = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


@pytest.fixture
def hub(monkeypatch, tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    Thread(target=server.serve_forever, daemon=True).start()
    Fake.seen = []
    monkeypatch.setenv("DKHUB_ADMIN_PASSWORD", "env-secret")
    monkeypatch.setenv("DKHUB_NO_AUTH", "0")
    monkeypatch.setenv("DKDIRECTOR_BIND_IP", "127.0.0.1")
    monkeypatch.setenv("DKHUB_MCP_FILE", str(tmp_path / "mcp.json"))
    monkeypatch.setattr(main, "CATALOG", tmp_path / "apps.json")
    service = {"id": SERVICE, "name": "LiftTrace", "image": "lift:1", "state": "running",
               "host_ip": "127.0.0.1", "host_port": server.server_address[1]}
    monkeypatch.setattr(main, "director_request", lambda *args: [service])
    admin = client.post("/api/accounts/setup", headers=ORIGIN,
                        json={"name": "Damian", "password": "lange-passphrase", "admin_password": "env-secret"}).json()
    owner = {**ORIGIN, "X-DKHub-Session": admin["token"]}
    invite = client.post("/api/accounts/invites", headers=owner, json={"role": "member"}).json()
    lena = client.post(f"/api/accounts/invites/{invite['token']}/accept", headers=ORIGIN,
                       json={"name": "Lena", "password": "noch-ein-passwort"}).json()
    yield {"service": service, "owner": owner, "admin_id": admin["user"]["id"],
           "lena": {**ORIGIN, "X-DKHub-Session": lena["token"]}, "lena_id": lena["user"]["id"]}
    server.shutdown()


def connect(headers, token):
    return client.post(f"/api/access/{SERVICE}/connect", headers=headers, json={"token": token})


def test_two_accounts_at_one_service_each_use_only_their_own_token(hub):
    assert connect(hub["owner"], "token-of-damian").status_code == 200
    assert connect(hub["lena"], "token-of-lena!").status_code == 200
    Fake.seen.clear()
    for account, who in ((hub["admin_id"], "Damian"), (hub["lena_id"], "Lena")):
        answer = app_access.client_for(account, hub["service"]).call("anything_at_all", {})
        assert answer == f"data of {who}"
    assert {who for who, _ in Fake.seen} == {"Damian", "Lena"}
    # Disconnecting one person does not touch the other.
    client.post(f"/api/access/{SERVICE}/disconnect", headers=hub["lena"])
    assert client.post(f"/api/access/{SERVICE}/status", headers=hub["owner"]).json()["connected"] is True
    with pytest.raises(app_access.AccessMissing):
        app_access.client_for(hub["lena_id"], hub["service"])


def test_works_for_any_tool_names_without_a_profile(hub):
    response = connect(hub["owner"], "token-of-damian").json()
    assert [t["name"] for t in response["tools"]] == ["anything_at_all"]
    assert "token" not in json.dumps(response)


def test_an_account_without_a_connection_gets_a_clear_hint(hub):
    status = client.post(f"/api/access/{SERVICE}/status", headers=hub["lena"]).json()
    assert status["connected"] is False and "Konto → Verbindungen" in status["hint"]
    with pytest.raises(app_access.AccessMissing, match="noch nicht"):
        app_access.client_for(hub["lena_id"], hub["service"])


def test_connecting_needs_a_signed_in_account_not_the_admin_password(hub):
    path = f"/api/access/{SERVICE}/connect"
    assert client.post(path, headers={**ORIGIN, "X-DKHub-Admin": "env-secret"}, json={"token": "token-of-damian"}).status_code == 401
    assert client.post(path, headers={**hub["lena"], "Origin": "http://evil.example"}, json={"token": "token-of-lena!"}).status_code == 403
    assert connect(hub["lena"], "wrong-token-xyz").status_code == 422  # a token the service does not accept is not stored
    assert not app_access.store_path().exists()


def test_the_hubwide_token_is_never_given_to_an_account_automatically(hub):
    mcp_assistant.save_store({"profile": "", "services": {SERVICE: {
        "token": "old-shared-token", "path": "/api/mcp", "image": "lift:1", "name": "LiftTrace", "tools": []}}})
    for account in (hub["admin_id"], hub["lena_id"]):
        with pytest.raises(app_access.AccessMissing):
            app_access.client_for(account, hub["service"])
    assert client.post(f"/api/access/{SERVICE}/status", headers=hub["owner"]).json()["connected"] is False
    assert not any(who == "hubweit" for who, _ in Fake.seen)


def test_explicit_adoption_moves_the_token_to_one_account_and_a_second_account_cannot_use_it(hub):
    mcp_assistant.save_store({"profile": "", "services": {SERVICE: {
        "token": "old-shared-token", "path": "/api/mcp", "image": "lift:1", "name": "LiftTrace",
        "tools": [{"name": "get_records", "description": "x", "readOnly": True}]}}})
    adopt = f"/api/access/{SERVICE}/adopt-legacy"
    assert client.post(adopt, headers=hub["lena"], json={"confirm": True}).status_code == 403  # members cannot
    assert client.post(adopt, headers=hub["owner"], json={}).status_code == 422                # needs confirmation
    done = client.post(adopt, headers=hub["owner"], json={"confirm": True})
    assert done.status_code == 200 and "old-shared-token" not in done.text
    Fake.seen.clear()
    assert app_access.client_for(hub["admin_id"], hub["service"]).call("anything_at_all", {}) == "data of hubweit"
    with pytest.raises(app_access.AccessMissing):
        app_access.client_for(hub["lena_id"], hub["service"])
    assert client.post(f"/api/access/{SERVICE}/status", headers=hub["lena"]).json()["connected"] is False
    assert SERVICE not in mcp_assistant.load_store()["services"]  # no longer hub-wide
    assert client.post(adopt, headers=hub["owner"], json={"confirm": True}).status_code == 404  # only once


def test_a_replaced_or_stopped_service_never_receives_the_token(hub):
    connect(hub["owner"], "token-of-damian")
    Fake.seen.clear()
    with pytest.raises(app_access.AccessMissing, match="ausgetauscht"):
        app_access.client_for(hub["admin_id"], {**hub["service"], "image": "other:2"})
    with pytest.raises(app_access.AccessMissing, match="läuft gerade nicht"):
        app_access.client_for(hub["admin_id"], {**hub["service"], "state": "exited"})
    assert Fake.seen == []


def test_removing_a_person_or_a_service_removes_their_access(hub):
    connect(hub["lena"], "token-of-lena!")
    assert client.delete(f"/api/accounts/people/{hub['lena_id']}", headers=hub["owner"]).status_code == 200
    assert app_access.load()["grants"] == {}
    connect(hub["owner"], "token-of-damian")
    app_access.forget_service(SERVICE)
    assert app_access.load()["grants"] == {}


def test_tokens_are_stored_only_in_the_access_file_with_no_hubwide_copy(hub):
    connect(hub["owner"], "token-of-damian")
    assert not mcp_assistant.store_path().exists()
    assert hub["admin_id"] in app_access.load()["grants"][SERVICE]
