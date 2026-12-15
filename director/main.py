"""DKDirector: loopback-only API for a small set of managed Docker services."""

import http.client
from contextlib import nullcontext
import ipaddress
import json
import os
import random
import re
import secrets
import socket
import subprocess
import tempfile
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from uuid import uuid4

from dataclasses import asdict
from types import SimpleNamespace

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator

from .service_data import (MountRequest, backup_router, definition_path, load_definition, save_definition, write_definition,
                           service_data_operation, set_definition_image, storage_issue, volume_engine, volume_view)
from .volumes import BackupError, Volume, validate_mounts
from .recipes import recipe_for
from .forge_postgres import Postgres
from .lifecycle import after_boot, lifecycle_router
from .host import host_router

@asynccontextmanager
async def lifespan(_app):
    # Repair a settings change or release that a crash or power cut interrupted (see lifecycle.py).
    if os.environ.get("DKDIRECTOR_SKIP_RECOVERY") != "1":
        after_boot(lifecycle.recover_interrupted, lifecycle.start_failed)
    yield


app = FastAPI(title="DKDirector", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
LABEL = "io.dkhub.director=managed"
FORGE_LABEL = "io.dkhub.forge"
IMAGE = re.compile(r"^[a-z0-9]+(?:[._/-][a-z0-9]+)*(?::[A-Za-z0-9_][A-Za-z0-9_.-]{0,127})$")
SERVICE = re.compile(r"^dkhub-[a-f0-9]{32}$")
# Below the ephemeral ranges of Linux and Windows, so outgoing connections do not occupy these ports.
PORT_RANGE = range(20000, 30000)
INSTALL_LOCK = threading.Lock()
# Stays below the Hub's 320 s request timeout together with the following run.
PULL_TIMEOUT = 270
PORT_CONFLICTS = ("port is already allocated", "ports are not available", "address already in use")
# What the docker CLI prints when no daemon answers (Docker Desktop closed, service stopped).
DAEMON_DOWN = ("failed to connect to the docker api", "cannot connect to the docker daemon",
               "is the docker daemon running", "error during connect")


def check_token(token: str) -> None:
    expected = os.environ.get("DKDIRECTOR_TOKEN", "")
    if not expected or not secrets.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(403, "Director access denied")


def docker(*args: str, timeout: int = 30) -> str:
    try:
        # Docker writes UTF-8; the Windows default code page would garble umlauts in service names.
        result = subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise HTTPException(503, "Docker antwortet nicht. Läuft Docker Desktop? Prüfe die Dienstliste, bevor du es erneut versuchst.") from exc
    if result.returncode != 0:
        if any(text in (result.stderr or "").lower() for text in DAEMON_DOWN):
            raise HTTPException(503, "Docker läuft nicht. Starte Docker Desktop (Linux: systemctl start docker) und aktualisiere die Liste.")
        error = HTTPException(502, "Docker konnte die Aktion nicht ausführen. Prüfe, ob Docker läuft.")
        error.stderr = result.stderr or ""
        raise error
    return result.stdout


def port_conflict(error: HTTPException) -> bool:
    return any(text in getattr(error, "stderr", "").lower() for text in PORT_CONFLICTS)


def binding_ip() -> str:
    raw = os.environ.get("DKDIRECTOR_BIND_IP", "127.0.0.1")
    try:
        ip = ipaddress.ip_address(raw)
        if ip.version != 4 or ip.is_unspecified or ip.is_multicast:
            raise ValueError()
        return str(ip)
    except ValueError as exc:
        raise HTTPException(503, "Set DKDIRECTOR_BIND_IP to one explicit IPv4 address") from exc


def fixed_binding(item: dict, port: str) -> dict | None:
    """The assigned host address. Docker Desktop hides it for stopped containers, so labels come first."""
    labels = item.get("Config", {}).get("Labels") or {}
    if labels.get("io.dkhub.host-port"):
        return {"HostIp": labels.get("io.dkhub.host-ip"), "HostPort": labels["io.dkhub.host-port"]}
    configured = ((item.get("HostConfig") or {}).get("PortBindings") or {}).get(f"{port}/tcp") or []
    return configured[0] if configured and configured[0].get("HostPort") else None


def service_view(item: dict) -> dict:
    labels = item.get("Config", {}).get("Labels") or {}
    if labels.get("io.dkhub.director") != "managed":
        raise HTTPException(404, "Service not found")
    name = item.get("Name", "").lstrip("/")
    if not SERVICE.fullmatch(name):
        raise HTTPException(404, "Service not found")
    port = labels.get("io.dkhub.port", "")
    host_config = item.get("HostConfig") or {}
    actual = ((item.get("NetworkSettings") or {}).get("Ports") or {}).get(f"{port}/tcp") or []
    configured = fixed_binding(item, port)
    fixed = configured is not None
    state = item.get("State", {}).get("Status", "unknown")
    # What Docker really publishes wins; only a service that is not running falls back to its fixed port.
    # Docker Desktop starts a container without publishing it when the port is taken.
    # A crash loop looks similar for a moment, but has restarted before.
    blocked = state == "running" and fixed and not actual and not item.get("RestartCount")
    binding = actual or ([configured] if fixed and state != "running" else [])
    mapped = binding[0].get("HostPort") if binding else None
    volumes = []
    for mount in item.get("Mounts") or []:
        source = mount.get("Name", "")
        if mount.get("Type") == "volume" and mount.get("RW") and source.startswith(name + "."):
            try:
                volume = Volume(name, source[len(name) + 1:], mount.get("Destination"))
            except BackupError:
                continue
            volumes.append(volume_view(volume))
    return {"id": name, "name": labels.get("io.dkhub.name", name),
            "image": item.get("Config", {}).get("Image", ""),
            "state": state,
            "port_blocked": blocked,
            "container_port": int(port) if port.isdigit() else None,
            "fixed_port": fixed,
            "autostart": (host_config.get("RestartPolicy") or {}).get("Name") in {"always", "unless-stopped"},
            # Docker sets this when a start failed, e.g. a missing bind address at boot; never after a manual stop.
            "start_error": (item.get("State") or {}).get("Error") or None,
            "host_port": int(mapped) if mapped and mapped.isdigit() else None,
            "host_ip": binding[0].get("HostIp") if binding else None,
            "volumes": sorted(volumes, key=lambda entry: entry["key"]),
            **({"forge_project": labels[FORGE_LABEL],
                "forge_postgres": labels.get("io.dkhub.forge-database") == "postgres"}
               if FORGE_LABEL in labels else {})}


def inspect_service(service_id: str) -> dict:
    if not SERVICE.fullmatch(service_id):
        raise HTTPException(404, "Service not found")
    try:
        data = json.loads(docker("inspect", "--", service_id))
        if len(data) != 1:
            raise ValueError()
        return service_view(data[0])
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(502, "Invalid Docker response") from exc


def reserved_ports() -> set[int]:
    """Fixed host ports of managed containers, including stopped ones that are not listening."""
    ids = docker("ps", "-aq", "--filter", f"label={LABEL}").split()
    if not ids:
        return set()
    try:
        ports = set()
        for item in json.loads(docker("inspect", "--", *ids)):
            labels = item.get("Config", {}).get("Labels") or {}
            if labels.get("io.dkhub.host-port"):
                ports.add(int(labels["io.dkhub.host-port"]))
            ports.update(int(binding["HostPort"])
                         for bindings in ((item.get("HostConfig") or {}).get("PortBindings") or {}).values()
                         for binding in bindings or [] if binding.get("HostPort"))
        return ports
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise HTTPException(502, "Invalid Docker response") from exc


def port_is_free(ip: str, port: int) -> bool:
    # The wildcard check also finds programs on other addresses; Windows would allow the specific bind.
    for address in (ip, "0.0.0.0"):
        with socket.socket() as sock:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                sock.bind((address, port))
            except OSError:
                return False
    return True


def free_port(ip: str, excluded: set[int] = frozenset()) -> int:
    taken = reserved_ports() | excluded
    for port in random.sample(PORT_RANGE, 100):
        if port not in taken and port_is_free(ip, port):
            return port
    raise HTTPException(503, "Kein freier Port gefunden. Stimmt die IP-Adresse in DKDIRECTOR_BIND_IP noch?")


def image_ports(image: str) -> list[int]:
    """TCP ports declared by the image, loading it first if it is not on this machine."""
    inspect = ("image", "inspect", "--format", "{{json .Config.ExposedPorts}}", image)
    try:
        raw = docker(*inspect)
    except HTTPException:
        try:
            docker("pull", "--quiet", image, timeout=PULL_TIMEOUT)
        except HTTPException as exc:
            if exc.status_code != 502:
                raise
            raise HTTPException(502, "Image konnte nicht geladen werden. Prüfe Name, Version, Internetverbindung und Docker.") from exc
        raw = docker(*inspect)
    try:
        declared = json.loads(raw) or {}
        return sorted({int(key.split("/")[0]) for key in declared if key.endswith("/tcp")})
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(502, "Invalid Docker response") from exc


def discard_failed_install(service_id: str) -> None:
    """Remove the container this very request created if it never started."""
    try:
        if docker("inspect", "--format", "{{.State.Status}}", service_id).strip() == "created":
            docker("rm", service_id)
    except HTTPException:
        pass


def port_stays_blocked(service_id: str) -> bool:
    if not inspect_service(service_id)["port_blocked"]:
        return False
    time.sleep(1)
    return inspect_service(service_id)["port_blocked"]


def launch_service(service_id, name, image, port, ip, host_port, volumes, *, forge_id=None, runtime=()):
    mounts = [arg for volume in volumes for arg in ("--mount", volume.mount())]
    forge_label = ("--label", f"{FORGE_LABEL}={forge_id}") if forge_id else ()
    docker("run", "-d", "--pull", "never", "--restart", "unless-stopped",
           "--name", service_id, "--label", LABEL,
           "--label", f"io.dkhub.name={name}", "--label", f"io.dkhub.port={port}",
           "--label", f"io.dkhub.host-ip={ip}", "--label", f"io.dkhub.host-port={host_port}",
           "--publish", f"{ip}:{host_port}:{port}", *forge_label, *mounts, *runtime, "--", image, timeout=30)


def run_service(service_id: str, name: str, image: str, port: int, ip: str, volumes=(), env=(), *, forge_id=None, runtime=()) -> int:
    """Start a new service and return the host port assigned to it."""
    with env_file(env) as env_args:
        return start_container(service_id, name, image, port, ip, volumes, env_args, forge_id=forge_id, runtime=runtime)


@contextmanager
def env_file(env):
    """Pass settings through a short-lived file, so secrets never appear in a process list."""
    if not env:
        yield []
        return
    handle, path = tempfile.mkstemp(prefix="dkhub-env-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as output:
            output.writelines(f"{key}={value}\n" for key, value in env)
        yield ["--env-file", path]
    finally:
        os.unlink(path)


def start_container(service_id: str, name: str, image: str, port: int, ip: str, volumes, env_args,
                    *, forge_id=None, runtime=()) -> int:
    rejected: set[int] = set()
    # The lock stops parallel installs from picking the same port.
    with INSTALL_LOCK:
        if container_exists(service_id):
            # A repeated request with the same install ID: the first one already created it.
            return existing_host_port(service_id)
        for _ in range(5):
            # A fixed host port keeps the Hub tile valid across container and Docker restarts.
            host_port = free_port(ip, rejected)
            try:
                # Generated names, fixed labels and no user-supplied Docker flags or host mounts.
                launch_service(service_id, name, image, port, ip, host_port, volumes,
                               forge_id=forge_id, runtime=(*runtime, *env_args))
            except HTTPException as exc:
                if exc.status_code != 502:
                    raise
                discard_failed_install(service_id)
                if not port_conflict(exc):
                    raise HTTPException(502, "Der Container konnte nicht gestartet werden. Das Image braucht vermutlich zusätzliche Einstellungen.") from exc
            else:
                if not port_stays_blocked(service_id):
                    return host_port
                # Created by this request a moment ago and unreachable: replace it.
                docker("rm", "-f", service_id)
            rejected.add(host_port)
    raise HTTPException(409, "Docker hat mehrere Ports als belegt abgelehnt. Bitte später erneut versuchen.")


def existing_host_port(service_id: str) -> int:
    labels = json.loads(docker("inspect", "--format", "{{json .Config.Labels}}", service_id)) or {}
    if not str(labels.get("io.dkhub.host-port", "")).isdigit():
        raise HTTPException(409, f"Dienst-ID {service_id} ist bereits anderweitig belegt.")
    return int(labels["io.dkhub.host-port"])


def probe(ip: str, port: int, path="/") -> int | None:
    """HTTP status of the start page, without following redirects. None means no HTTP answer."""
    connection = http.client.HTTPConnection(ip, port, timeout=3)
    try:
        connection.request("GET", path)
        return connection.getresponse().status
    except (OSError, http.client.HTTPException):
        return None
    finally:
        connection.close()


class EnvRequest(BaseModel):
    # One line per variable; line breaks would smuggle further variables into the file.
    key: str = Field(max_length=128, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    value: str = Field(max_length=4096, pattern=r"^[^\r\n\x00]*$")


class ImageRequest(BaseModel):
    image: str = Field(min_length=3, max_length=200)


class InstallRequest(BaseModel):
    # Chosen by the install form once; a retry after a timeout reuses it and finds the same service.
    install_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    name: str = Field(min_length=1, max_length=60)
    image: str = Field(min_length=3, max_length=200)
    port: int | None = Field(default=None, ge=1, le=65535)
    volumes: list[MountRequest] = Field(default_factory=list, max_length=16)
    env: list[EnvRequest] = Field(default_factory=list, max_length=64)


@app.get('/health')
def health(x_director_token: str = Header(default="")):
    check_token(x_director_token)
    return {"status": "ok"}


@app.get('/search')
def search(q: str, x_director_token: str = Header(default="")):
    check_token(x_director_token)
    if not re.fullmatch(r"[a-z0-9][a-z0-9._/-]{1,99}", q):
        raise HTTPException(422, "Invalid search term")
    raw = docker("search", "--limit", "10", "--format", "{{json .}}", q, timeout=30)
    try:
        return [{"name": row["Name"], "description": row.get("Description", ""),
                 "stars": row.get("StarCount", "0"), "official": row.get("IsOfficial") == "[OK]"}
                for row in (json.loads(line) for line in raw.splitlines())]
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(502, "Invalid registry response") from exc


@app.get('/services')
def list_services(x_director_token: str = Header(default="")):
    check_token(x_director_token)
    raw = docker("ps", "-a", "--filter", f"label={LABEL}", "--format", "{{.Names}}")
    services = [inspect_service(name) for name in raw.splitlines() if SERVICE.fullmatch(name)]
    for service in services:
        backfill_definition(service)
        issue = storage_issue(service)
        if issue:
            service["volume_issue"] = issue
    return services


def backfill_definition(service: dict) -> None:
    """Services installed before every install wrote a definition get one from what Docker reports.

    Only fixed-port services: the definition records the address the library tile points to.
    DKForge services are described by their project.
    """
    if "forge_project" in service or not service.get("fixed_port") or not service.get("host_port"):
        return
    if definition_path(service["id"]).exists() or not service.get("container_port"):
        return
    try:
        volumes = [Volume(service["id"], item["key"], item["target"]) for item in service.get("volumes", [])]
        save_definition(service["id"], service["name"], service["image"], service["container_port"],
                        service["host_ip"], service["host_port"], volumes,
                        "unless-stopped" if service.get("autostart") else "no")
    except (OSError, BackupError, KeyError, TypeError):
        pass  # The service still works; the next listing tries again.


def check_image(image: str) -> None:
    if not IMAGE.fullmatch(image) or '..' in image or '//' in image:
        raise HTTPException(422, "Use a Docker Hub image with an explicit tag")


@app.post('/image')
def image_requirements(payload: ImageRequest, x_director_token: str = Header(default="")):
    """What an image asks for, loading it first. Values of image defaults are not returned."""
    check_token(x_director_token)
    check_image(payload.image)
    ports = image_ports(payload.image)
    try:
        config = json.loads(docker("image", "inspect", "--format", "{{json .Config}}", payload.image)) or {}
        volumes = sorted(config.get("Volumes") or {})
        names = [entry.split("=", 1)[0] for entry in config.get("Env") or []]
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(502, "Invalid Docker response") from exc
    return {"ports": ports, "volumes": volumes, "env": [name for name in names if name not in {"PATH", "HOSTNAME"}],
            "recipe": recipe_for(payload.image)}


@app.post('/services', status_code=201)
def install(payload: InstallRequest, x_director_token: str = Header(default="")):
    check_token(x_director_token)
    check_image(payload.image)
    name = payload.name.strip()
    if not name or any(ord(char) < 32 for char in name):
        raise HTTPException(422, "Invalid service name")
    service_id = f"dkhub-{payload.install_id or uuid4().hex}"
    mounts = [(item.key, item.target) for item in payload.volumes]
    try:
        validate_mounts([Volume(service_id, key, target) for key, target in mounts])
    except BackupError as exc:
        raise HTTPException(422, str(exc)) from exc
    if payload.install_id and container_exists(service_id):
        existing = inspect_service(service_id)
        if existing["image"] != payload.image or "forge_project" in existing:
            raise HTTPException(409, f"Dienst-ID {service_id} ist bereits anderweitig belegt.")
        return {**existing, "existing": True}
    ip = binding_ip()
    port = payload.port
    if port is None:
        declared = image_ports(payload.image)
        if len(declared) != 1:
            return JSONResponse({"port_required": True, "ports": declared})
        port = declared[0]
    else:
        image_ports(payload.image)
    volumes = []
    if mounts:
        try:
            volumes = volume_engine().provision(service_id, mounts)
        except BackupError as exc:
            raise HTTPException(502, f"Could not provision volumes for {service_id}: {exc}") from exc
    if len({item.key for item in payload.env}) != len(payload.env):
        raise HTTPException(422, "Each setting may only be given once")
    host_port = run_service(service_id, name, payload.image, port, ip, volumes, [(item.key, item.value) for item in payload.env])
    if load_definition(service_id, required=False) is None:
        try:
            save_definition(service_id, name, payload.image, port, ip, host_port, volumes)
        except OSError as exc:
            raise HTTPException(502, f"Service {service_id} was created, but its definition could not be saved: {exc}") from exc
    # A crashing app has no live mapping; its tile still belongs to the assigned port.
    return {**inspect_service(service_id), "host_port": host_port, "host_ip": ip}


def port_taken_message(port) -> str:
    return f"Der feste Port {port or ''} ist belegt. Beende das andere Programm und starte den Dienst erneut."


@app.get('/services/{service_id}/health')
def service_health(service_id: str, wait: int = Query(0, ge=0, le=30), x_director_token: str = Header(default="")):
    check_token(x_director_token)
    deadline = time.monotonic() + wait
    while True:
        service = inspect_service(service_id)
        state = service["state"]
        if service.get("port_blocked"):
            return {"status": "port_blocked", "http_status": None}
        if state in {"exited", "dead", "created", "paused"}:
            return {"status": "stopped", "http_status": None}
        if state == "running" and service["host_port"]:
            code = probe(service["host_ip"], service["host_port"])
            if code is not None:
                return {"status": "reachable", "http_status": code}
        if time.monotonic() >= deadline:
            return {"status": "restarting" if state == "restarting" else "unreachable", "http_status": None}
        time.sleep(1)


app.include_router(backup_router(check_token, inspect_service))

# Looked up per call, so tests can replace docker() and friends on this module.
lifecycle = lifecycle_router(SimpleNamespace(
    check_token=lambda token: check_token(token),
    docker=lambda *args, **kwargs: docker(*args, **kwargs),
    inspect_service=lambda service_id: inspect_service(service_id),
    install_lock=INSTALL_LOCK,
    port_free=lambda ip, port: port_is_free(ip, port),
))
app.include_router(lifecycle)
app.include_router(host_router(lambda token: check_token(token)))



SECRET_NAME = re.compile(r"SECRET|PASSWORD|PASSWD|TOKEN|PRIVATE|API_?KEY|_KEY$|_PASS$", re.I)
URL_PASSWORD = re.compile(r"://[^/\s]*:[^/\s]*@")
# Files an app may write that nobody would miss.
THROWAWAY = re.compile(r"^/(tmp|run|var/run|var/tmp|var/cache|var/log|proc|sys|dev|root/\.npm|root/\.cache)(/|$)|\.(pid|sock)$")


class ConfigEntry(BaseModel):
    key: str = Field(max_length=128, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    # None keeps the stored value, so secrets never have to travel to the browser.
    value: str | None = Field(default=None, max_length=4096, pattern=r"^[^\r\n\x00]*$")


class ConfigRequest(BaseModel):
    env: list[ConfigEntry] = Field(default_factory=list, max_length=64)
    accept_data_loss: bool = False


def container_details(service_id: str) -> dict:
    inspect_service(service_id)  # Only containers managed by DKHub.
    try:
        item, = json.loads(docker("inspect", "--", service_id))
        item["ImageEnv"] = json.loads(docker("image", "inspect", "--format", "{{json .Config.Env}}", item["Image"])) or []
        return item
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(502, "Invalid Docker response") from exc


def own_env(item: dict) -> dict:
    """Settings given to this container, without what the image brings along."""
    return dict(entry.split("=", 1) for entry in item["Config"].get("Env") or []
                if "=" in entry and entry not in item["ImageEnv"])


def managed_mounts(item: dict) -> list:
    prefix = item["Name"].lstrip("/") + "."
    return [mount for mount in item.get("Mounts") or []
            if mount.get("Type") == "volume" and str(mount.get("Name", "")).startswith(prefix)]


def unsaved_data(item: dict) -> list[str]:
    """Paths a recreated container would not have: files in its own layer and unmanaged volumes."""
    name = item["Name"].lstrip("/")
    managed = [mount["Destination"] for mount in managed_mounts(item)]
    other = [mount["Destination"] for mount in item.get("Mounts") or [] if mount["Destination"] not in managed]
    added = [line[2:] for line in docker("diff", name).splitlines() if line.startswith("A ")]
    parents = {path.rsplit("/", 1)[0] for path in added}
    files = [path for path in added
             if path not in parents and not THROWAWAY.search(path)
             and not any(path == target or path.startswith(target + "/") or target.startswith(path + "/") for target in managed)]
    return sorted(set(files + other))[:20]


@app.get('/services/{service_id}/config')
def read_config(service_id: str, x_director_token: str = Header(default="")):
    check_token(x_director_token)
    item = container_details(service_id)
    if (item["Config"].get("Labels") or {}).get(FORGE_LABEL):
        return {"editable": False, "reason": "Eigene DKForge-Projekte werden über ihr Projekt konfiguriert.",
                "env": [], "data": [], "suggestions": []}
    env = []
    for key, value in own_env(item).items():
        secret = bool(SECRET_NAME.search(key) or URL_PASSWORD.search(value))
        env.append({"key": key, "value": None if secret else value, "secret": secret})
    suggestions = [entry.split("=", 1)[0] for entry in item["ImageEnv"]]
    return {"editable": True, "reason": "", "env": env, "data": unsaved_data(item),
            "suggestions": [key for key in suggestions if key not in {"PATH", "HOSTNAME"}]}


def recreate(item: dict, env: list, keep_previous: bool, extra_volumes=(), start=None) -> str | None:
    """Replace the container with one using new settings. On any failure the old one comes back.

    `extra_volumes` are mounted in addition to the managed ones; `start` overrides whether the new
    container keeps running (default: as the old one was).
    """
    labels = item["Config"]["Labels"]
    service_id = item["Name"].lstrip("/")
    port = labels["io.dkhub.port"]
    ip = binding_ip()
    published = ((item.get("NetworkSettings") or {}).get("Ports") or {}).get(f"{port}/tcp") or []
    binding = fixed_binding(item, port) or (published[0] if published else None)
    host_port = int(binding["HostPort"]) if binding and binding.get("HostPort") else free_port(ip)
    mounts = [arg for mount in managed_mounts(item) for arg in
              ("--mount", f"type=volume,src={mount['Name']},dst={mount['Destination']},volume-nocopy")]
    mounts += [arg for volume in extra_volumes for arg in ("--mount", volume.mount())]
    running = item["State"]["Status"] in {"running", "restarting"}
    start_after = running if start is None else start
    previous = f"{service_id}-alt-{uuid4().hex[:8]}"
    if running:
        docker("stop", "--", service_id, timeout=60)
    renamed = False
    try:
        docker("rename", service_id, previous)
        renamed = True
        with env_file(env) as env_args:
            launch_service(service_id, labels["io.dkhub.name"], item["Config"]["Image"], int(port), ip, host_port, (),
                           runtime=(*mounts, *env_args))
        if port_stays_blocked(service_id):
            raise HTTPException(409, port_taken_message(host_port))
    except (HTTPException, OSError) as exc:
        if renamed:
            if container_exists(service_id):
                docker("rm", "-f", service_id)
            docker("rename", previous, service_id)
        if start_after:
            docker("start", "--", service_id, timeout=60)
        detail = exc.detail if isinstance(exc, HTTPException) else "Die Einstellungen konnten nicht übergeben werden."
        raise HTTPException(getattr(exc, "status_code", 502), f"{detail} Die bisherige Konfiguration läuft weiter.") from exc
    if not start_after:
        docker("stop", "--", service_id, timeout=60)
    definition = load_definition(service_id, required=False)
    if definition and (definition[0]["host_ip"], definition[0]["host_port"]) != (ip, host_port):
        write_definition(definition_path(service_id), {**definition[0], "host_ip": ip, "host_port": host_port}, replace=True)
    if keep_previous:
        return previous
    docker("rm", previous)
    return None


@app.post('/services/{service_id}/config')
def change_config(service_id: str, payload: ConfigRequest, x_director_token: str = Header(default="")):
    check_token(x_director_token)
    if len({entry.key for entry in payload.env}) != len(payload.env):
        raise HTTPException(422, "Jede Einstellung darf nur einmal vorkommen.")
    with service_data_operation(), INSTALL_LOCK:
        item = container_details(service_id)
        if (item["Config"].get("Labels") or {}).get(FORGE_LABEL):
            raise HTTPException(409, "Eigene DKForge-Projekte werden über ihr Projekt konfiguriert.")
        current = own_env(item)
        env = []
        for entry in payload.env:
            if entry.value is None and entry.key not in current:
                raise HTTPException(422, f"Für {entry.key} fehlt ein Wert.")
            env.append((entry.key, current[entry.key] if entry.value is None else entry.value))
        issue = storage_issue(service_view(item))
        if issue:
            raise HTTPException(409, issue)
        data = unsaved_data(item)
        if data and not payload.accept_data_loss:
            raise HTTPException(409, "Die App hat Daten außerhalb eines Volumes. Bestätige das, bevor sie neu erstellt wird.")
        previous = recreate(item, env, keep_previous=bool(data))
    return {**inspect_service(service_id), "previous": previous}


SOURCE_PATH = re.compile(r"/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")
# SQLite side files: a clean shutdown may remove them, so they are copied only if they still exist.
SQLITE_SIDECAR = re.compile(r"-(wal|shm|journal)$")


class AdoptVolume(BaseModel):
    key: str = Field(max_length=32)
    target: str = Field(max_length=255)
    # Files or folders in the current container whose content moves into this volume.
    sources: list[str] = Field(min_length=1, max_length=16)


class AdoptRequest(BaseModel):
    volumes: list[AdoptVolume] = Field(min_length=1, max_length=8)
    # Settings that point the app at the new paths, e.g. DB_PATH. Other settings stay as they are.
    env: list[EnvRequest] = Field(default_factory=list, max_length=16)


@app.post('/services/{service_id}/volumes/adopt')
def adopt_volumes(service_id: str, payload: AdoptRequest, x_director_token: str = Header(default="")):
    """Move data from the container's own filesystem into new managed volumes, then recreate with them.

    The old container stays stopped as `<id>-alt-<hex>`: it still holds the original data.
    """
    check_token(x_director_token)
    for spec in payload.volumes:
        for source in spec.sources:
            if not SOURCE_PATH.fullmatch(source) or {".", ".."}.intersection(source.split("/")):
                raise HTTPException(422, f"Ungültiger Quellpfad: {source}")
    if len({entry.key for entry in payload.env}) != len(payload.env):
        raise HTTPException(422, "Jede Einstellung darf nur einmal vorkommen.")
    with service_data_operation(), INSTALL_LOCK:
        item = container_details(service_id)
        if (item["Config"].get("Labels") or {}).get(FORGE_LABEL):
            raise HTTPException(409, "Eigene DKForge-Projekte werden über ihr Projekt konfiguriert.")
        issue = storage_issue(service_view(item))
        if issue:
            raise HTTPException(409, issue)
        prefix = service_id + "."
        try:
            existing = [Volume(service_id, mount["Name"][len(prefix):], mount["Destination"]) for mount in managed_mounts(item)]
            new = [Volume(service_id, spec.key, spec.target) for spec in payload.volumes]
            validate_mounts(existing + new)
        except BackupError as exc:
            raise HTTPException(422, str(exc)) from exc
        engine = volume_engine()
        if engine.names().intersection(volume.name for volume in new):
            raise HTTPException(409, "Ein Volume mit diesem Schlüssel existiert bereits.")
        running = item["State"]["Status"] in {"running", "restarting"}
        if running:
            docker("stop", "--", service_id, timeout=60)  # Lets databases write everything out first.
        created, recreating = [], False
        try:
            present = {line[2:] for line in docker("diff", service_id).splitlines() if line[:2] in {"A ", "C "}}
            for spec, volume in zip(payload.volumes, new):
                engine.create(volume)
                created.append(volume)
                for source in spec.sources:
                    if SQLITE_SIDECAR.search(source) and source not in present:
                        continue
                    engine.fill_from_container(volume, service_id, source)
            env = {**own_env(item), **{entry.key: entry.value for entry in payload.env}}
            recreating = True  # From here on recreate() puts the old container back by itself.
            previous = recreate(container_details(service_id), list(env.items()), keep_previous=True,
                                extra_volumes=new, start=running)
        except (BackupError, HTTPException) as exc:
            for volume in created:
                try:
                    engine.run("volume", "rm", "--", volume.name)
                except BackupError:
                    pass
            if running and not recreating:
                docker("start", "--", service_id, timeout=60)
            detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
            raise HTTPException(502, f"Die Daten wurden nicht übernommen, der Dienst läuft wie vorher. {detail}") from exc
        record = load_definition(service_id, required=False)
        volumes = existing + new
        if record:
            write_definition(definition_path(service_id), {**record[0], "volumes": [asdict(v) for v in volumes]}, replace=True)
        else:
            service = inspect_service(service_id)
            save_definition(service_id, service["name"], service["image"], service["container_port"],
                            service["host_ip"], service["host_port"], volumes)
    return {**inspect_service(service_id), "previous": previous, "adopted": [volume_view(v) for v in new]}


ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
# Best effort only: apps may print secrets in any form.
SENSITIVE = re.compile(r"""((?:password|passwd|secret|token|authorization|api[_-]?key|cookie)["']?\s*[=:]\s*["']?(?:bearer\s+)?)[^\s"',;&}]+""", re.I)


@app.get('/services/{service_id}/logs')
def service_logs(service_id: str, lines: int = Query(300, ge=1, le=1000), x_director_token: str = Header(default="")):
    check_token(x_director_token)
    inspect_service(service_id)  # Only containers managed by DKHub.
    try:
        # Apps write to both streams; keep their order.
        result = subprocess.run(["docker", "logs", "--timestamps", "--tail", str(lines), service_id],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                errors="replace", timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise HTTPException(503, "Docker antwortet nicht. Läuft Docker Desktop?") from exc
    if result.returncode != 0:
        raise HTTPException(502, "Das Protokoll konnte nicht gelesen werden.")
    text = SENSITIVE.sub(r"\1***", ANSI.sub("", result.stdout[-200_000:]))
    return {"lines": [line[:2000] for line in text.splitlines()]}


class AutostartRequest(BaseModel):
    enabled: bool


@app.post('/services/{service_id}/autostart')
def change_autostart(service_id: str, payload: AutostartRequest, x_director_token: str = Header(default="")):
    """Whether Docker starts the service with the server. No recreate: the container and its data stay."""
    check_token(x_director_token)
    policy = "unless-stopped" if payload.enabled else "no"
    with service_data_operation():
        inspect_service(service_id)  # Only containers managed by DKHub.
        docker("update", "--restart", policy, "--", service_id)
        definition = load_definition(service_id, required=False)
        if definition and definition[0].get("restart_policy") != policy:
            write_definition(definition_path(service_id), {**definition[0], "restart_policy": policy}, replace=True)
        return inspect_service(service_id)


@app.post('/services/{service_id}/{action}')
def change_state(service_id: str, action: str, x_director_token: str = Header(default="")):
    check_token(x_director_token)
    if action not in {"start", "stop"}:
        raise HTTPException(404, "Unknown action")
    with service_data_operation():
        return apply_state_change(service_id, action)


def apply_state_change(service_id: str, action: str):
    service = inspect_service(service_id)
    if action == "start":
        issue = storage_issue(service, verify=True)
        if issue:
            raise HTTPException(409, issue)
        if (service["state"] in {"exited", "created", "dead"} and service["fixed_port"]
                and service["host_ip"] and service["host_port"]
                and not port_is_free(service["host_ip"], service["host_port"])):
            raise HTTPException(409, port_taken_message(service["host_port"]))
    try:
        docker(action, "--", service_id, timeout=60)
    except HTTPException as exc:
        if action == "start" and port_conflict(exc):
            raise HTTPException(409, port_taken_message(service["host_port"])) from exc
        raise
    result = inspect_service(service_id)
    if action == "start" and result.get("port_blocked"):
        # Without its port the service is useless; leave it stopped as before.
        docker("stop", "--", service_id, timeout=60)
        raise HTTPException(409, port_taken_message(service["host_port"]))
    return result


class ForgeInstall(BaseModel):
    name: str = Field(min_length=1, max_length=60, pattern=r"^[^\x00-\x1f\x7f]+$")
    sqlite: bool
    postgres: bool = False

    @model_validator(mode="after")
    def one_database(self):
        if self.sqlite and self.postgres:
            raise ValueError("Wähle SQLite oder PostgreSQL.")
        return self


class ForgeRelease(ForgeInstall):
    release: str = Field(pattern=r"^r[a-f0-9]{32}$")


def forge_identity(project_id, release="v1"):
    if not re.fullmatch(r"[a-f0-9]{32}", project_id):
        raise HTTPException(404, "DKForge-Projekt existiert nicht.")
    return f"dkhub-{project_id}", f"dkforge/project-{project_id}:{release}"


def inspect_forge_service(project_id, service_id, image=None):
    service = inspect_service(service_id)
    if (service.get("forge_project") != project_id
            or not re.fullmatch(rf"dkforge/project-{project_id}:(?:v1|r[a-f0-9]{{32}})", service["image"])
            or (image is not None and service["image"] != image)):
        raise HTTPException(409, f"Dienst-ID {service_id} ist bereits anderweitig belegt.")
    return service


def forge_runtime(project_id, payload):
    return Postgres().project_args(project_id) if payload.postgres else nullcontext(())


def forge_volumes(service_id, payload, image, current=None):
    """Only allow the project-owned /data mount, never an image-selected host path."""
    data = Volume(service_id, "data", "/data")
    if payload.sqlite:
        return [data]
    if not payload.postgres:
        return []
    if current and current["volumes"] == [volume_view(data)]:
        return [data]  # Preserve an existing mount even when rolling back to an older image.
    enabled = docker("image", "inspect", "--format",
                     '{{index .Config.Labels "io.dkforge.media"}}', image).strip()
    return [data] if enabled == "true" else []


def record_forge_release(service, volumes):
    sid = service["id"]
    definition = load_definition(sid, required=False)
    if volumes and not definition:
        save_definition(sid, service["name"], service["image"], 8000, service["host_ip"],
                        service["host_port"], volumes)
    elif definition and definition[1] != volumes:
        write_definition(definition_path(sid), {**definition[0], "image": service["image"],
                         "volumes": [asdict(v) for v in volumes]}, replace=True)
    else:
        set_definition_image(sid, service["image"])


def forge_storage(service, payload, volumes):
    if (service["volumes"] != list(map(volume_view, volumes))
            or service.get("forge_postgres", False) != payload.postgres):
        raise HTTPException(409, "Die Datenbank- oder Volume-Zuordnung weicht vom Projektplan ab.")


def container_exists(name):
    containers = docker("ps", "-a", "--filter", f"name=^/{name}$", "--format", "{{.Names}}")
    return name in containers.splitlines()


@app.post("/forge/{project_id}/start")
def start_forge(project_id: str, payload: ForgeInstall, x_director_token: str = Header(default="")):
    check_token(x_director_token)
    service_id, image = forge_identity(project_id)
    ip = binding_ip()
    volumes = forge_volumes(service_id, payload, image)
    with service_data_operation():
        if container_exists(service_id):
            service = inspect_forge_service(project_id, service_id, image)
        else:
            docker("image", "inspect", image)  # Forge only launches the locally built tag.
            if volumes:
                try:
                    volumes = volume_engine().provision(service_id, [("data", "/data")])
                except BackupError as exc:
                    raise HTTPException(502, f"Volume für {service_id} konnte nicht bereitgestellt werden: {exc}") from exc
            with forge_runtime(project_id, payload) as runtime:
                run_service(service_id, payload.name, image, 8000, ip, volumes, forge_id=project_id, runtime=runtime)
            service = inspect_forge_service(project_id, service_id, image)
        forge_storage(service, payload, volumes)
        if volumes and load_definition(service_id, required=False) is None:
            try:
                volume_engine().verify(volumes[0])
                save_definition(service_id, service["name"], image, 8000,
                                service["host_ip"], service["host_port"], volumes)
            except (OSError, BackupError) as exc:
                raise HTTPException(502, f"Dienst {service_id} existiert, seine Definition konnte nicht gespeichert werden: {exc}") from exc
        if service["state"] in {"created", "exited", "dead"}:
            return apply_state_change(service_id, "start")
        return service


@app.get("/forge/{project_id}/health")
def forge_health(project_id: str, x_director_token: str = Header(default="")):
    check_token(x_director_token)
    service_id, _ = forge_identity(project_id)
    service = inspect_forge_service(project_id, service_id)
    if service["state"] != "running" or not service["host_port"]:
        return {"status": service["state"] if service["state"] != "running" else "port_blocked"}
    code = probe(service["host_ip"], service["host_port"], "/health")
    return {"status": "reachable" if code == 200 else "unreachable", "http_status": code}


def wait_for_forge(project_id, service_id, image=None, *, seconds=25):
    deadline = time.monotonic() + seconds
    while True:
        service = inspect_forge_service(project_id, service_id, image)
        if (service["state"] == "running" and service["host_port"]
                and probe(service["host_ip"], service["host_port"], "/health") == 200):
            return service
        if service["state"] in {"dead", "exited"} or time.monotonic() >= deadline:
            raise HTTPException(502, "Die neue Version besteht den Health-Check nicht.")
        time.sleep(.5)


@app.post("/forge/{project_id}/release")
def release_forge(project_id: str, payload: ForgeRelease, x_director_token: str = Header(default="")):
    check_token(x_director_token)
    service_id, image = forge_identity(project_id, payload.release)
    previous = service_id + "-rollback"

    def restore_previous():
        if container_exists(service_id):
            inspect_forge_service(project_id, service_id)
            docker("rm", "-f", "--", service_id)
        docker("rename", previous, service_id)
        docker("start", "--", service_id)
        old = wait_for_forge(project_id, service_id, seconds=10)
        set_definition_image(service_id, old["image"])

    with service_data_operation():
        if container_exists(previous):
            label = docker("inspect", "--format", '{{index .Config.Labels "io.dkhub.forge"}}', previous)
            if label.strip() != project_id:
                raise HTTPException(409, "Der Rollback-Containername ist bereits belegt.")
            try:
                serving = wait_for_forge(project_id, service_id, seconds=2) if container_exists(service_id) else None
            except HTTPException:
                serving = None
            if serving:
                recovered = forge_volumes(service_id, payload, serving["image"], serving)
                forge_storage(serving, payload, recovered)
                record_forge_release(serving, recovered)
                docker("rm", "--", previous)
            else:
                restore_previous()
        old = inspect_forge_service(project_id, service_id)
        if old["image"] == image:
            return wait_for_forge(project_id, service_id, image)
        if old["state"] != "running" or not old["fixed_port"] or not old["host_port"]:
            raise HTTPException(409, "Starte den Dienst mit seinem festen Port vor der Neuveröffentlichung.")
        docker("image", "inspect", image)
        volumes = forge_volumes(service_id, payload, image, old)
        add_media = bool(payload.postgres and volumes and not old["volumes"])
        forge_storage(old, payload, [] if add_media else volumes)
        issue = storage_issue(old, verify=True)
        if issue:
            raise HTTPException(409, issue)
        if add_media:
            try:
                volumes = volume_engine().provision(service_id, [("data", "/data")])
            except BackupError as exc:
                raise HTTPException(502, f"Medienvolume nicht verfügbar: {exc}") from exc
        with forge_runtime(project_id, payload) as runtime:
            docker("rename", service_id, previous)
            try:
                docker("stop", "--", previous, timeout=60)
                launch_service(service_id, old["name"], image, 8000, old["host_ip"], old["host_port"],
                               volumes, forge_id=project_id, runtime=runtime)
                service = wait_for_forge(project_id, service_id, image)
                record_forge_release(service, volumes)
            except (HTTPException, OSError) as exc:
                try:
                    restore_previous()
                except (HTTPException, OSError) as rollback_error:
                    raise HTTPException(502, f"Veröffentlichung und Container-Rollback fehlgeschlagen. Prüfe {service_id} und {previous}. Die Daten wurden nicht gelöscht.") from rollback_error
                raise HTTPException(502, f"Die Neuveröffentlichung ist fehlgeschlagen. Der vorige Container wurde wieder gestartet. {getattr(exc, 'detail', '')}") from exc
        docker("rm", "--", previous)
        return service


@app.post("/forge/{project_id}/postgres/backup")
def backup_forge_postgres(project_id: str, x_director_token: str = Header(default="")):
    check_token(x_director_token)
    forge_identity(project_id)
    with service_data_operation():
        return Postgres().backup(project_id)
