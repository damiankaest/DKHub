"""App access per DKHub account: which signed-in person may talk to which service, with whose token.

A grant is keyed by (service id, account id). It holds the person's own token for that service. Nothing here
knows tool names, answer shapes or display profiles, so a new service works the moment someone connects it.
Whatever later reads from a service (the chat) must get its client from `client_for`; there is no other path
to a token, and in particular no fallback to the hub-wide token in mcp.json. That token reaches an account
only when an admin explicitly adopts it (`adopt-legacy`), and then it leaves the hub-wide store.
"""

import json
import os
import re
import tempfile
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import accounts
import mcp_assistant
import mcp_client
import rest_access
from admin_auth import check_origin
from data_paths import hub_dir

LOCK = Lock()
SERVICE_ID = re.compile(r"dkhub-[a-f0-9]{32}")
NOT_CONNECTED = "Du hast diesen Dienst noch nicht mit deinem Konto verbunden. Öffne Konto → Verbindungen und hinterlege dort deinen Zugang."


class AccessMissing(Exception):
    """The account has no usable connection to the service. The message is meant for the person."""


def store_path() -> Path:
    return Path(os.environ.get("DKHUB_APP_ACCESS_FILE", hub_dir() / "app_access.json"))


def load() -> dict:
    try:
        grants = json.loads(store_path().read_text(encoding="utf-8")).get("grants", {})
        return {"grants": {sid: dict(users) for sid, users in dict(grants).items()}}
    except FileNotFoundError:
        return {"grants": {}}
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(500, "Die gespeicherten Zugänge sind nicht lesbar.") from exc


def save(data: dict) -> None:
    path = store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent)  # Created readable for this user only.
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as output:
            json.dump(data, output, ensure_ascii=False)
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def grant_of(account_id: str, service_id: str) -> dict | None:
    return load()["grants"].get(service_id, {}).get(account_id)


def forget_service(service_id: str) -> None:
    with LOCK:
        data = load()
        if data["grants"].pop(service_id, None) is not None:
            save(data)


def forget_account(account_id: str) -> None:
    with LOCK:
        data = load()
        changed = False
        for users in data["grants"].values():
            changed = users.pop(account_id, None) is not None or changed
        data["grants"] = {sid: users for sid, users in data["grants"].items() if users}
        if changed:
            save(data)


def client_for(account_id: str, service: dict) -> mcp_client.Client:
    """The MCP client that uses this account's own token for this running service. Raises AccessMissing."""
    entry = grant_of(account_id, service["id"])
    if not entry:
        raise AccessMissing(NOT_CONNECTED)
    if service.get("state") != "running":
        raise AccessMissing(f"{service.get('name') or 'Der Dienst'} läuft gerade nicht. Starte ihn unter Dienste.")
    # A different image under the same ID would be a different app; never send it this token.
    if entry.get("image") != service.get("image"):
        raise AccessMissing("Der Dienst wurde ausgetauscht. Verbinde ihn neu mit deinem Konto.")
    if entry.get("kind") == "rest":
        return rest_access.RestClient(lambda path: mcp_assistant.service_address(service, path), entry["token"], entry["tools"], entry.get("auth"))
    client = mcp_client.Client(mcp_assistant.service_address(service, entry["path"]), entry["token"])
    client.connect()
    return client


def public(entry: dict | None) -> dict:
    tools = [{"name": tool["name"], "description": tool["description"][:200]} for tool in (entry or {}).get("tools", [])]
    return {"connected": bool(entry), "kind": (entry or {}).get("kind", "mcp") if entry else None, "tools": tools} | ({} if entry else {"hint": NOT_CONNECTED})


def describe_tools(tools: list[dict]) -> list[dict]:
    """Tool metadata exactly as the service reports it. Whether a tool may be used is decided where it is used."""
    return [{"name": str(tool.get("name"))[:100], "description": str(tool.get("description") or "")[:600],
             "schema": tool.get("inputSchema") if isinstance(tool.get("inputSchema"), dict) else None,
             "annotations": tool.get("annotations") if isinstance(tool.get("annotations"), dict) else {}}
            for tool in tools if tool.get("name")]


def legacy_service(service_id: str) -> dict | None:
    """The old hub-wide connection of this service, if one still exists."""
    return mcp_assistant.load_store()["services"].get(service_id)


def adopt_legacy_token(user: dict, item: dict) -> dict:
    """Move the hub-wide token of a service into the admin's own account. Afterwards it is no longer hub-wide:
    the old store forgets it and no other account can use it. Callers must have asked the person first."""
    if user["role"] != "admin":
        raise HTTPException(403, "Nur ein Admin kann den bisherigen gemeinsamen Zugang übernehmen.")
    with mcp_assistant.STORE_LOCK:
        old = mcp_assistant.load_store()
        legacy = old["services"].get(item["id"])
        if not legacy:
            raise HTTPException(404, "Für diesen Dienst gibt es keinen gemeinsamen Zugang.")
        if legacy.get("image") != item.get("image"):
            raise HTTPException(409, "Der Dienst wurde ausgetauscht. Der alte Zugang gilt dafür nicht mehr.")
        entry = {"token": legacy["token"], "path": legacy.get("path", "/api/mcp"), "image": legacy.get("image"),
                 "name": legacy.get("name"), "tools": [
                     {"name": t["name"], "description": t.get("description", ""), "schema": t.get("schema"), "annotations": {}}
                     for t in legacy.get("tools", [])]}
        with LOCK:
            data = load()
            data["grants"].setdefault(item["id"], {})[user["id"]] = entry
            save(data)
        del old["services"][item["id"]]
        mcp_assistant.save_store(old)
    return entry


def new_entry(item: dict, payload) -> dict:
    """The grant for a pasted token: over MCP if the service speaks it, otherwise over its OpenAPI description."""
    base = {"token": payload.token, "image": item.get("image"), "name": item.get("name")}
    client = mcp_client.Client(mcp_assistant.service_address(item, payload.path), payload.token)
    try:
        client.connect()
        return base | {"kind": "mcp", "path": payload.path, "tools": describe_tools(client.tools())}
    except mcp_client.McpError as exc:
        spec = rest_access.fetch_spec(item)
        if not spec:
            raise HTTPException(422, str(exc)) from exc
    tools = rest_access.tools_from_openapi(spec)
    check = rest_access.own_page(tools)
    auth = rest_access.auth_of(spec)
    rest = rest_access.RestClient(lambda path: mcp_assistant.service_address(item, path), payload.token, tools, auth)
    if check and rest.call(check["name"], {}).startswith("Fehler des Werkzeugs"):
        raise HTTPException(422, "Der Dienst hat diesen Token nicht akzeptiert. Prüfe, ob du ihn vollständig kopiert hast.")
    return base | {"kind": "rest", "path": "/openapi.json", "auth": auth, "tools": tools}


class Connect(BaseModel):
    token: str = Field(min_length=8, max_length=500, pattern=r"^[!-~]+$")
    path: str = Field(default="/api/mcp", max_length=200, pattern=r"^/[A-Za-z0-9._~/-]*$")


class Adopt(BaseModel):
    confirm: bool = False


def build_router(director_request) -> APIRouter:
    router = APIRouter(prefix="/api/access")

    def person(request: Request) -> dict:
        user = accounts.session_user(request)
        if not user:
            raise HTTPException(401, "Melde dich mit deinem DKHub-Konto an, um Apps zu verbinden.")
        check_origin(request)
        return user

    def service(service_id: str) -> dict:
        found = next((item for item in director_request("/services") if item["id"] == service_id), None) \
            if SERVICE_ID.fullmatch(service_id) else None
        if not found:
            raise HTTPException(404, "Service not found")
        return found

    @router.post("/{service_id}/status")
    def status(service_id: str, user: dict = Depends(person)):
        service(service_id)
        return public(grant_of(user["id"], service_id))

    @router.post("/{service_id}/connect")
    def connect(service_id: str, payload: Connect, user: dict = Depends(person)):
        item = service(service_id)
        entry = new_entry(item, payload)
        with LOCK:
            data = load()
            data["grants"].setdefault(service_id, {})[user["id"]] = entry
            save(data)
        return public(entry)

    @router.post("/{service_id}/disconnect")
    def disconnect(service_id: str, user: dict = Depends(person)):
        with LOCK:
            data = load()
            data["grants"].get(service_id, {}).pop(user["id"], None)
            data["grants"] = {sid: users for sid, users in data["grants"].items() if users}
            save(data)
        return public(None)

    @router.post("/{service_id}/adopt-legacy")
    def adopt_legacy(service_id: str, payload: Adopt, user: dict = Depends(person)):
        """An admin moves the hub-wide token of this service into their own account, once and on purpose."""
        if not payload.confirm:
            raise HTTPException(422, "Bestätige, dass der gemeinsame Zugang nur noch zu deinem Konto gehören soll.")
        return public(adopt_legacy_token(user, service(service_id)))

    return router
