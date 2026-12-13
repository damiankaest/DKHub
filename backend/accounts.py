"""People in this DKHub: one household, personal accounts, invitations by link.

Roles: "admin" manages services, keys and people; "member" uses the library, the apps and the chat.
The first admin is created with the admin password from the .env (proof of owning the server).

Sessions travel in the X-DKHub-Session header, not in a cookie: cookies are not bound to a port, so
every app on http://<host>:<port> would receive a DKHub cookie and could take over a session.
The browser keeps the token in localStorage, which belongs to exactly one origin.
"""

import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import time
from collections import defaultdict, deque
from pathlib import Path
from threading import Lock
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from data_paths import hub_dir

LOCK = Lock()
SESSION_DAYS = 90
INVITE_DAYS = 7
NAME = r"^[^\x00-\x1f\x7f]{1,40}$"
FAILURES: dict[str, deque] = defaultdict(deque)
FAILURE_LIMIT, FAILURE_WINDOW = 5, 300


def store_path() -> Path:
    return Path(os.environ.get("DKHUB_ACCOUNTS_FILE", hub_dir() / "accounts.json"))


def load() -> dict:
    try:
        data = json.loads(store_path().read_text(encoding="utf-8-sig"))
        return {"users": list(data.get("users", [])), "invites": list(data.get("invites", [])),
                "sessions": dict(data.get("sessions", {}))}
    except FileNotFoundError:
        return {"users": [], "invites": [], "sessions": {}}
    except (OSError, ValueError, AttributeError) as exc:
        raise HTTPException(500, "Die Konten können nicht gelesen werden.") from exc


def save(data: dict) -> None:
    path = store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent)  # Readable for this account only.
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as output:
            json.dump(data, output, ensure_ascii=False, indent=1)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${key.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, key = stored.split("$")
        candidate = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(candidate.hex(), key)
    except (ValueError, TypeError):
        return False


def client(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def throttle(request: Request) -> None:
    """At most five wrong passwords per device in five minutes (logins and the admin password)."""
    attempts = FAILURES[client(request)]
    while attempts and attempts[0] < time.monotonic() - FAILURE_WINDOW:
        attempts.popleft()
    if len(attempts) >= FAILURE_LIMIT:
        raise HTTPException(429, "Zu viele falsche Passwörter. Warte ein paar Minuten.")


def failed(request: Request) -> None:
    FAILURES[client(request)].append(time.monotonic())


def public(user: dict) -> dict:
    return {"id": user["id"], "name": user["name"], "role": user["role"]}


def session_user(request: Request) -> dict | None:
    """The person behind X-DKHub-Session, or None."""
    token = request.headers.get("x-dkhub-session", "")
    if not token or len(token) > 200:
        return None
    data = load()
    entry = data["sessions"].get(digest(token))
    if not entry or entry.get("expires", 0) < time.time():
        return None
    return next((user for user in data["users"] if user["id"] == entry.get("user")), None)


def is_admin(request: Request) -> bool:
    user = session_user(request)
    return bool(user and user["role"] == "admin")


def same_origin(request: Request) -> None:
    expected = f"{request.url.scheme}://{request.headers.get('host', '')}"
    if request.headers.get("origin") != expected:
        raise HTTPException(403, "Invalid origin")


def start_session(data: dict, user: dict) -> str:
    token = secrets.token_urlsafe(32)
    now = time.time()
    data["sessions"] = {key: value for key, value in data["sessions"].items() if value.get("expires", 0) > now}
    data["sessions"][digest(token)] = {"user": user["id"], "expires": now + SESSION_DAYS * 86400, "created": now}
    return token


def find_by_name(data: dict, name: str) -> dict | None:
    wanted = name.strip().casefold()
    return next((user for user in data["users"] if user["name"].casefold() == wanted), None)


class Credentials(BaseModel):
    name: str = Field(pattern=NAME)
    password: str = Field(min_length=1, max_length=200)


class NewAccount(BaseModel):
    name: str = Field(pattern=NAME)
    password: str = Field(min_length=8, max_length=200)


class Setup(NewAccount):
    admin_password: str = Field(max_length=500)


class InviteRequest(BaseModel):
    role: Literal["admin", "member"] = "member"


class RoleChange(BaseModel):
    role: Literal["admin", "member"]


class Favorites(BaseModel):
    ids: list[str] = Field(max_length=50)


class PasswordChange(BaseModel):
    current: str = Field(max_length=200)
    new: str = Field(min_length=8, max_length=200)


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api/accounts")

    def require_user(request: Request) -> dict:
        user = session_user(request)
        if not user:
            raise HTTPException(401, "Bitte melde dich an.")
        return user

    def require_admin(request: Request) -> dict:
        user = require_user(request)
        if user["role"] != "admin":
            raise HTTPException(403, "Nur Admins dürfen das.")
        same_origin(request)
        return user

    @router.get("/session")
    def session(request: Request):
        user = session_user(request)
        return {"setup_required": not load()["users"], "user": public(user) if user else None}

    @router.post("/setup")
    def setup(payload: Setup, request: Request):
        """The first admin. Proves ownership of the server with DKHUB_ADMIN_PASSWORD."""
        same_origin(request)
        throttle(request)
        configured = os.environ.get("DKHUB_ADMIN_PASSWORD", "")
        if not configured:
            raise HTTPException(503, "Setze zuerst DKHUB_ADMIN_PASSWORD in der .env und starte DKHub neu.")
        if not secrets.compare_digest(payload.admin_password.encode(), configured.encode()):
            failed(request)
            raise HTTPException(403, "Das Admin-Passwort aus der .env ist nicht richtig.")
        with LOCK:
            data = load()
            if data["users"]:
                raise HTTPException(409, "Es gibt bereits Konten. Melde dich an.")
            user = {"id": uuid4().hex, "name": payload.name.strip(), "role": "admin",
                    "password": hash_password(payload.password), "created": time.time()}
            data["users"].append(user)
            token = start_session(data, user)
            save(data)
        return {"token": token, "user": public(user)}

    @router.post("/login")
    def login(payload: Credentials, request: Request):
        same_origin(request)
        throttle(request)
        with LOCK:
            data = load()
            user = find_by_name(data, payload.name)
            if not user or not check_password(payload.password, user["password"]):
                failed(request)
                raise HTTPException(403, "Name oder Passwort stimmt nicht.")
            token = start_session(data, user)
            save(data)
        return {"token": token, "user": public(user)}

    @router.post("/logout")
    def logout(request: Request):
        token = request.headers.get("x-dkhub-session", "")
        with LOCK:
            data = load()
            if data["sessions"].pop(digest(token), None) is not None:
                save(data)
        return {"user": None}

    @router.post("/password")
    def change_password(payload: PasswordChange, request: Request):
        user = require_user(request)
        same_origin(request)
        throttle(request)
        with LOCK:
            data = load()
            stored = next(item for item in data["users"] if item["id"] == user["id"])
            if not check_password(payload.current, stored["password"]):
                failed(request)
                raise HTTPException(403, "Das bisherige Passwort stimmt nicht.")
            stored["password"] = hash_password(payload.new)
            # Other devices of this person sign in again; this one stays signed in.
            current = digest(request.headers.get("x-dkhub-session", ""))
            data["sessions"] = {key: value for key, value in data["sessions"].items()
                                if value.get("user") != user["id"] or key == current}
            save(data)
        return {"user": public(stored)}

    @router.get("/favorites")
    def favorites(request: Request):
        """This person's favorite apps, the same on every device. `stored` is false until first saved."""
        user = require_user(request)
        return {"ids": list(user.get("favorites", [])), "stored": "favorites" in user}

    @router.put("/favorites")
    def save_favorites(payload: Favorites, request: Request):
        user = require_user(request)
        same_origin(request)
        if any(not re.fullmatch(r"[a-z0-9-]{1,80}", item) for item in payload.ids):
            raise HTTPException(422, "Ungültige App-ID.")
        ids = list(dict.fromkeys(payload.ids))
        with LOCK:
            data = load()
            stored = next(item for item in data["users"] if item["id"] == user["id"])
            stored["favorites"] = ids
            save(data)
        return {"ids": ids, "stored": True}

    @router.get("/people")
    def people(request: Request):
        require_admin(request)
        data = load()
        now = time.time()
        return {"users": [public(user) for user in data["users"]],
                "invites": [{"id": invite["id"], "role": invite["role"], "expires": invite["expires"]}
                            for invite in data["invites"] if invite["expires"] > now]}

    @router.post("/invites")
    def invite(payload: InviteRequest, request: Request):
        admin = require_admin(request)
        token = secrets.token_urlsafe(24)
        with LOCK:
            data = load()
            now = time.time()
            data["invites"] = [item for item in data["invites"] if item["expires"] > now]
            entry = {"id": uuid4().hex, "token": digest(token), "role": payload.role,
                     "expires": now + INVITE_DAYS * 86400, "created_by": admin["id"]}
            data["invites"].append(entry)
            save(data)
        # The token is shown once; only its hash is stored.
        return {"id": entry["id"], "token": token, "role": entry["role"], "expires": entry["expires"]}

    @router.delete("/invites/{invite_id}")
    def withdraw(invite_id: str, request: Request):
        require_admin(request)
        with LOCK:
            data = load()
            data["invites"] = [item for item in data["invites"] if item["id"] != invite_id]
            save(data)
        return {"ok": True}

    def open_invite(data: dict, token: str) -> dict:
        entry = next((item for item in data["invites"] if hmac.compare_digest(item["token"], digest(token))), None)
        if not entry or entry["expires"] < time.time():
            raise HTTPException(404, "Diese Einladung ist abgelaufen oder wurde schon benutzt.")
        return entry

    @router.get("/invites/{token}")
    def invitation(token: str):
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", token):
            raise HTTPException(404, "Diese Einladung ist abgelaufen oder wurde schon benutzt.")
        entry = open_invite(load(), token)
        return {"role": entry["role"], "expires": entry["expires"]}

    @router.post("/invites/{token}/accept")
    def accept(token: str, payload: NewAccount, request: Request):
        same_origin(request)
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", token):
            raise HTTPException(404, "Diese Einladung ist abgelaufen oder wurde schon benutzt.")
        with LOCK:
            data = load()
            entry = open_invite(data, token)
            if find_by_name(data, payload.name):
                raise HTTPException(409, "Diesen Namen gibt es schon. Wähle einen anderen.")
            user = {"id": uuid4().hex, "name": payload.name.strip(), "role": entry["role"],
                    "password": hash_password(payload.password), "created": time.time()}
            data["users"].append(user)
            data["invites"] = [item for item in data["invites"] if item["id"] != entry["id"]]
            session = start_session(data, user)
            save(data)
        return {"token": session, "user": public(user)}

    def keep_an_admin(data: dict, changed: str, role: str | None) -> None:
        admins = [user for user in data["users"] if user["role"] == "admin"
                  and not (user["id"] == changed and role != "admin")]
        if not admins:
            raise HTTPException(409, "Es muss mindestens ein Admin bleiben.")

    @router.post("/people/{user_id}/role")
    def change_role(user_id: str, payload: RoleChange, request: Request):
        require_admin(request)
        with LOCK:
            data = load()
            user = next((item for item in data["users"] if item["id"] == user_id), None)
            if not user:
                raise HTTPException(404, "Diese Person gibt es nicht.")
            keep_an_admin(data, user_id, payload.role)
            user["role"] = payload.role
            save(data)
        return public(user)

    @router.delete("/people/{user_id}")
    def remove(user_id: str, request: Request):
        require_admin(request)
        with LOCK:
            data = load()
            if not any(item["id"] == user_id for item in data["users"]):
                raise HTTPException(404, "Diese Person gibt es nicht.")
            keep_an_admin(data, user_id, None)
            data["users"] = [item for item in data["users"] if item["id"] != user_id]
            data["sessions"] = {key: value for key, value in data["sessions"].items() if value.get("user") != user_id}
            save(data)
        import app_access  # Late: app_access imports this module.
        app_access.forget_account(user_id)
        return {"ok": True}

    return router
