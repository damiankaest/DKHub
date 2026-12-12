"""Same-origin administrator operations, password-protected unless DKHUB_NO_AUTH=1."""
import ipaddress
import os
import secrets
import socket

from fastapi import Header, HTTPException, Request


def password_required() -> bool:
    return os.environ.get("DKHUB_NO_AUTH") != "1"


def local_host(hostname: str) -> bool:
    """Without a password, reject foreign domains that resolve to this server (DNS rebinding)."""
    own = socket.gethostname().lower()
    public = os.environ.get("DKHUB_PUBLIC_HOST", "").strip().lower()
    if hostname in {"localhost", own, f"{own}.local", f"{own}.fritz.box"} or (public and hostname == public):
        return True
    try:
        ipaddress.ip_address(hostname)
        return True
    except ValueError:
        return False


def authorize(request: Request, password: str) -> None:
    if password_required():
        configured = os.environ.get("DKHUB_ADMIN_PASSWORD", "")
        if not configured:
            raise HTTPException(503, "Admin password not configured")
        if not secrets.compare_digest(password.encode(), configured.encode()):
            raise HTTPException(403, "Incorrect admin password")
    elif not local_host(request.url.hostname or ""):
        raise HTTPException(403, "Open DKHub by IP address or localhost")
    expected = f"{request.url.scheme}://{request.headers.get('host', '')}"
    if request.headers.get("origin") != expected:
        raise HTTPException(403, "Invalid origin")


def require_password(request: Request, password: str, missing: str) -> None:
    """The password is checked even when DKHUB_NO_AUTH=1."""
    configured = os.environ.get("DKHUB_ADMIN_PASSWORD", "")
    if not configured:
        raise HTTPException(503, missing)
    if not secrets.compare_digest(password.encode(), configured.encode()):
        raise HTTPException(403, "Das Admin-Passwort ist nicht richtig.")
    expected = f"{request.url.scheme}://{request.headers.get('host', '')}"
    if request.headers.get("origin") != expected:
        raise HTTPException(403, "Invalid origin")


def authorize_privileged(request: Request, password: str) -> None:
    """Docker, API keys, server-side fetches and Forge builds always need the password.

    The Origin check only stops browsers. Any device or container in the network can send
    whatever headers it likes, so without a password it could run images on this server.
    """
    require_password(request, password,
                     "Für Dienste, Einstellungen und DKForge setze DKHUB_ADMIN_PASSWORD in der .env und starte DKHub neu.")


def authorize_private(request: Request, password: str) -> None:
    """Personal app data needs the password, even when the rest of the Hub runs without one."""
    if os.environ.get("DKHUB_MCP_NO_AUTH") == "1":
        authorize(request, password)
        return
    require_password(request, password,
                     "Für den Assistenten mit App-Daten setze DKHUB_ADMIN_PASSWORD in der .env und starte DKHub neu.")


def require_admin(request: Request, password: str = Header(default="", alias="X-DKHub-Admin")) -> None:
    authorize(request, password)


def require_privileged(request: Request, password: str = Header(default="", alias="X-DKHub-Admin")) -> None:
    authorize_privileged(request, password)
