"""The server under DKDirector: is Docker installed and running, can DKHub start it, does DKHub start by itself.

Windows: Docker Desktop is started with its own CLI (`docker desktop start`); DKHub's autostart is the
"DKHub" task of deploy/windows/install-autostart.ps1, which starts at logon and also starts Docker Desktop.
Linux: Docker and DKHub run as systemd services; changing them needs root, so DKHub only reports them.
"""

import os
import shutil
import subprocess

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from .data_paths import REPO

TASK = "DKHub"
WINDOWS = os.name == "nt"


def run(args, timeout=30):
    try:
        return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None


def ok(result) -> bool:
    return result is not None and result.returncode == 0


def docker_state() -> str:
    if not shutil.which("docker"):
        return "missing"
    result = run(["docker", "version", "--format", "{{.Server.Version}}"], timeout=15)
    return "running" if ok(result) and result.stdout.strip() else "stopped"


def can_start_docker() -> bool:
    if WINDOWS:
        return ok(run(["docker", "desktop", "version"], timeout=15))
    return bool(shutil.which("systemctl"))


# What a hanging Docker Desktop leaves behind: the window runs, the engine does not (seen 2026-12-12:
# com.docker.backend crashed, `docker desktop start` and `restart` could not recover it).
DESKTOP_PROCESSES = ("Docker Desktop.exe", "com.docker.backend.exe", "com.docker.build.exe", "docker-sandbox.exe")


def repair_docker_desktop() -> None:
    """End all Docker Desktop processes and its WSL machine, so the next start begins clean.

    Running containers stop with it; Docker starts the ones with autostart again.
    """
    for name in DESKTOP_PROCESSES:
        run(["taskkill", "/IM", name, "/T", "/F"], timeout=30)
    run(["wsl.exe", "--terminate", "docker-desktop"], timeout=60)


def start_docker(repair: bool = False) -> None:
    if WINDOWS and repair:
        repair_docker_desktop()
    if WINDOWS:
        result = run(["docker", "desktop", "start", "--detach"], timeout=90)
    else:
        # Works when the account may start services (root or a polkit rule); otherwise the error explains.
        result = run(["systemctl", "start", "docker"], timeout=90)
    if not ok(result):
        detail = ((result.stderr or result.stdout).strip()[-300:] if result else "keine Antwort") or "unbekannter Fehler"
        hint = "Starte Docker Desktop selbst." if WINDOWS else "Starte Docker mit: sudo systemctl start docker"
        raise HTTPException(502, f"Docker ließ sich nicht starten ({detail}). {hint}")


def autostart() -> dict:
    if WINDOWS:
        return {"supported": True, "enabled": ok(run(["schtasks", "/Query", "/TN", TASK], timeout=15)),
                "how": "Aufgabe „DKHub“: startet DKHub und Docker Desktop nach deiner Anmeldung."}
    result = run(["systemctl", "is-enabled", "dkhub.service"], timeout=15)
    return {"supported": False, "enabled": bool(result and result.stdout.strip() == "enabled"),
            "how": "systemd: sudo systemctl enable --now dkdirector dkhub (siehe deploy/linux)."}


def set_autostart(enabled: bool) -> None:
    if not WINDOWS:
        raise HTTPException(409, "Unter Linux wird der Autostart mit systemd eingerichtet: sudo systemctl "
                                 + ("enable" if enabled else "disable") + " dkdirector dkhub")
    script = REPO / "deploy" / "windows" / "install-autostart.ps1"
    result = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script),
                  *([] if enabled else ["-Unregister"])], timeout=60)
    if not ok(result):
        detail = ((result.stderr or result.stdout).strip()[-300:] if result else "keine Antwort")
        raise HTTPException(502, f"Der Autostart konnte nicht geändert werden: {detail}")


class Autostart(BaseModel):
    enabled: bool


class DockerStart(BaseModel):
    # Only on request: ends a hanging Docker Desktop first.
    repair: bool = False


def host_router(check_token) -> APIRouter:
    def authenticate(x_director_token: str = Header(default="")):
        check_token(x_director_token)

    router = APIRouter(prefix="/host", dependencies=[Depends(authenticate)])

    @router.get("")
    def status():
        state = docker_state()
        return {"platform": "windows" if WINDOWS else "linux", "docker": state,
                "docker_can_start": state == "stopped" and can_start_docker(), "autostart": autostart()}

    @router.post("/docker/start")
    def start(payload: DockerStart | None = None):
        state = docker_state()
        if state == "missing":
            raise HTTPException(409, "Docker ist nicht installiert. Starte DKHub mit start.ps1 bzw. start.sh neu: "
                                     "das Skript installiert Docker.")
        if state == "stopped":
            start_docker(repair=bool(payload and payload.repair))
        # Docker Desktop needs a while; the page asks again until the engine answers.
        return {"docker": docker_state() if state == "running" else "starting"}

    @router.post("/autostart")
    def change_autostart(payload: Autostart):
        set_autostart(payload.enabled)
        return autostart()

    return router
