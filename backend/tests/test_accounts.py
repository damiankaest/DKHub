import json

import pytest
from fastapi.testclient import TestClient

import accounts
import main

client = TestClient(main.app)
ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture
def owner(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "CATALOG", tmp_path / "apps.json")
    monkeypatch.setenv("DKHUB_ADMIN_PASSWORD", "env-secret")
    monkeypatch.setenv("DKHUB_NO_AUTH", "0")
    response = client.post("/api/accounts/setup", headers=ORIGIN,
                           json={"name": "Damian", "password": "lange-passphrase", "admin_password": "env-secret"})
    assert response.status_code == 200, response.text
    return {**ORIGIN, "X-DKHub-Session": response.json()["token"]}


def test_first_admin_needs_the_env_password_and_only_once(monkeypatch):
    monkeypatch.setenv("DKHUB_ADMIN_PASSWORD", "env-secret")
    assert client.get("/api/accounts/session").json() == {"setup_required": True, "user": None}
    body = {"name": "Damian", "password": "lange-passphrase", "admin_password": "falsch"}
    assert client.post("/api/accounts/setup", headers=ORIGIN, json=body).status_code == 403
    created = client.post("/api/accounts/setup", headers=ORIGIN, json={**body, "admin_password": "env-secret"})
    assert created.json()["user"]["role"] == "admin"
    assert client.post("/api/accounts/setup", headers=ORIGIN, json={**body, "admin_password": "env-secret"}).status_code == 409
    stored = json.loads(accounts.store_path().read_text())
    assert "lange-passphrase" not in json.dumps(stored) and created.json()["token"] not in json.dumps(stored)


def test_an_admin_session_replaces_the_password_everywhere(owner, monkeypatch):
    monkeypatch.setenv("DKHUB_NO_AUTH", "1")
    assert client.get("/api/auth", headers=owner).json() == {"password_required": False, "privileged_password_required": False}
    assert client.get("/api/auth").json()["privileged_password_required"] is True
    assert client.post("/api/admin/settings/read", headers=owner).status_code == 200
    assert client.post("/api/apps", headers=owner, json={"name": "X", "url": "https://example.com"}).status_code == 201
    # The Origin check stays: a page of another site cannot use a stolen header blindly.
    assert client.post("/api/admin/settings/read", headers={**owner, "Origin": "http://evil.example"}).status_code == 403
    assert client.post("/api/admin/settings/read", headers={**ORIGIN, "X-DKHub-Session": "erfunden"}).status_code == 403


def test_invite_a_member_who_signs_in_but_cannot_manage(owner):
    invite = client.post("/api/accounts/invites", headers=owner, json={"role": "member"}).json()
    assert client.get(f"/api/accounts/invites/{invite['token']}").json()["role"] == "member"
    joined = client.post(f"/api/accounts/invites/{invite['token']}/accept", headers=ORIGIN,
                         json={"name": "Lena", "password": "noch-ein-passwort"})
    assert joined.status_code == 200 and joined.json()["user"]["role"] == "member"
    member = {**ORIGIN, "X-DKHub-Session": joined.json()["token"]}
    assert client.post(f"/api/accounts/invites/{invite['token']}/accept", headers=ORIGIN,
                       json={"name": "Jemand", "password": "noch-ein-passwort"}).status_code == 404
    assert client.post("/api/admin/settings/read", headers=member).status_code == 403
    assert client.post("/api/director/list", headers=member).status_code == 403
    assert client.get("/api/accounts/people", headers=member).status_code == 403
    assert client.get("/api/auth", headers=member).json()["privileged_password_required"] is True
    names = [user["name"] for user in client.get("/api/accounts/people", headers=owner).json()["users"]]
    assert names == ["Damian", "Lena"]
    login = client.post("/api/accounts/login", headers=ORIGIN, json={"name": "lena", "password": "noch-ein-passwort"})
    assert login.status_code == 200


def test_the_last_admin_stays_and_removed_people_lose_their_sessions(owner):
    me = client.get("/api/accounts/session", headers=owner).json()["user"]
    assert client.post(f"/api/accounts/people/{me['id']}/role", headers=owner, json={"role": "member"}).status_code == 409
    assert client.delete(f"/api/accounts/people/{me['id']}", headers=owner).status_code == 409
    invite = client.post("/api/accounts/invites", headers=owner, json={"role": "member"}).json()
    joined = client.post(f"/api/accounts/invites/{invite['token']}/accept", headers=ORIGIN,
                         json={"name": "Lena", "password": "noch-ein-passwort"}).json()
    assert client.delete(f"/api/accounts/people/{joined['user']['id']}", headers=owner).status_code == 200
    assert client.get("/api/accounts/session", headers={"X-DKHub-Session": joined["token"]}).json()["user"] is None


def test_wrong_passwords_are_slowed_down(owner):
    for _ in range(5):
        assert client.post("/api/accounts/login", headers=ORIGIN, json={"name": "Damian", "password": "falsch"}).status_code == 403
    assert client.post("/api/accounts/login", headers=ORIGIN, json={"name": "Damian", "password": "lange-passphrase"}).status_code == 429
    accounts.FAILURES.clear()
    for _ in range(5):
        client.post("/api/director/list", headers={**ORIGIN, "X-DKHub-Admin": "rate"})
    assert client.post("/api/director/list", headers={**ORIGIN, "X-DKHub-Admin": "env-secret"}).status_code == 429


def test_password_change_and_logout(owner):
    assert client.post("/api/accounts/password", headers=owner, json={"current": "falsch", "new": "neues-passwort"}).status_code == 403
    assert client.post("/api/accounts/password", headers=owner, json={"current": "lange-passphrase", "new": "neues-passwort"}).status_code == 200
    assert client.post("/api/accounts/logout", headers=owner).status_code == 200
    assert client.get("/api/accounts/session", headers=owner).json()["user"] is None
    assert client.post("/api/accounts/login", headers=ORIGIN, json={"name": "Damian", "password": "neues-passwort"}).status_code == 200


def test_signed_in_members_may_chat(owner, monkeypatch):
    monkeypatch.setenv("DKHUB_NO_AUTH", "0")
    invite = client.post("/api/accounts/invites", headers=owner, json={}).json()
    joined = client.post(f"/api/accounts/invites/{invite['token']}/accept", headers=ORIGIN,
                         json={"name": "Lena", "password": "noch-ein-passwort"}).json()
    response = client.post("/api/chat/ai", headers={**ORIGIN, "X-DKHub-Session": joined["token"]}, json={"message": "Hallo"})
    assert response.status_code == 503  # Past authorization: the AI is just not configured in tests.
    assert client.post("/api/chat/ai", headers=ORIGIN, json={"message": "Hallo"}).status_code == 403


def test_favorites_belong_to_each_person(owner):
    assert client.get("/api/accounts/favorites", headers=owner).json() == {"ids": [], "stored": False}
    assert client.put("/api/accounts/favorites", headers=owner, json={"ids": ["mealie", "donetick", "mealie"]}).json()["ids"] == ["mealie", "donetick"]
    invite = client.post("/api/accounts/invites", headers=owner, json={}).json()
    joined = client.post(f"/api/accounts/invites/{invite['token']}/accept", headers=ORIGIN,
                         json={"name": "Lena", "password": "noch-ein-passwort"}).json()
    lena = {**ORIGIN, "X-DKHub-Session": joined["token"]}
    assert client.get("/api/accounts/favorites", headers=lena).json() == {"ids": [], "stored": False}
    client.put("/api/accounts/favorites", headers=lena, json={"ids": ["nutritrace"]})
    assert client.get("/api/accounts/favorites", headers=owner).json() == {"ids": ["mealie", "donetick"], "stored": True}
    assert client.get("/api/accounts/favorites").status_code == 401
    assert client.put("/api/accounts/favorites", headers={**lena, "Origin": "http://evil.example"}, json={"ids": []}).status_code == 403
    assert client.put("/api/accounts/favorites", headers=lena, json={"ids": ["../etc"]}).status_code == 422


def test_invitation_links_in_path_form_open_the_app(monkeypatch):
    if not main.FRONTEND.is_dir():
        pytest.skip("frontend not built")
    token = "x" * 24
    assert b'id="root"' in client.get(f"/einladung/{token}").content
    assert client.get("/einladung/kurz").status_code == 404
    assert client.get("/einladung/" + "a" * 100).status_code == 404
