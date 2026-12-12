"""Uninstall, leftovers and repair after an interrupted operation.

A settings change renames the running container to `<id>-alt-<hex>` and a DKForge release to
`<id>-rollback` before the new container starts. If DKDirector dies in between, the service
disappears from the list. `recover_interrupted` puts such a container back under its own name.
"""

import errno
import json
import logging
import re
import socket
import threading
import time

from fastapi import APIRouter, Depends, Header, HTTPException, Query

from .service_data import definition_path, service_data_operation
from .volumes import MANAGED, OWNER, SERVICE, BackupError

LOGGER = logging.getLogger(__name__)
LEFTOVER = re.compile(r"^(dkhub-[a-f0-9]{32})-(alt-[a-f0-9]{8}|rollback)$")
MANAGED_LABEL = "io.dkhub.director=managed"


def lifecycle_router(env) -> APIRouter:
    """`env` gives access to the Director functions, looked up per call so tests can replace them."""

    def authenticate(x_director_token: str = Header(default="")):
        env.check_token(x_director_token)

    router = APIRouter(dependencies=[Depends(authenticate)])

    def containers() -> list[dict]:
        rows = env.docker("ps", "-a", "--filter", f"label={MANAGED_LABEL}",
                          "--format", "{{.Names}}|{{.State}}|{{.CreatedAt}}").splitlines()
        return [dict(zip(("name", "state", "created"), row.split("|", 2))) for row in rows if row.count("|") >= 2]

    def owned_volumes() -> dict[str, list[str]]:
        rows = env.docker("volume", "ls", "--filter", f"label={MANAGED}=1",
                          "--format", '{{.Name}}|{{.Label "' + OWNER + '"}}').splitlines()
        found = {}
        for row in rows:
            name, _, owner = row.partition("|")
            if SERVICE.fullmatch(owner) and name.startswith(owner + "."):
                found.setdefault(owner, []).append(name)
        return {owner: sorted(names) for owner, names in found.items()}

    def leftovers_of(service_id, rows):
        return [row for row in rows if (match := LEFTOVER.fullmatch(row["name"])) and match.group(1) == service_id]

    @router.delete("/services/{service_id}")
    def uninstall(service_id: str, data: str = Query(pattern="^(keep|delete)$")):
        """Remove the container. `keep` leaves volumes and the definition for later; `delete` removes them too."""
        with service_data_operation(), env.install_lock:
            service = env.inspect_service(service_id)
            if service["state"] in {"running", "restarting", "paused"}:
                env.docker("stop", "--", service_id, timeout=60)
            env.docker("rm", "-f", "--", service_id)
            rows = containers()
            extra = [row["name"] for row in leftovers_of(service_id, rows)]
            volumes = owned_volumes().get(service_id, [])
            if data == "delete":
                for name in extra:
                    env.docker("rm", "-f", "--", name)
                for name in volumes:
                    env.docker("volume", "rm", "--", name)
                definition_path(service_id).unlink(missing_ok=True)
            return {"id": service_id, "name": service["name"], "data": data,
                    "forge_project": service.get("forge_project"),
                    "volumes": volumes, "containers": extra}

    @router.get("/leftovers")
    def leftovers():
        """Data and containers without a service: what an uninstall kept or a crash left behind."""
        rows = containers()
        services = {row["name"] for row in rows if SERVICE.fullmatch(row["name"])}
        result = {}
        for row in rows:
            match = LEFTOVER.fullmatch(row["name"])
            if match and match.group(1) not in services:
                result.setdefault(match.group(1), {"containers": [], "volumes": []})["containers"].append(row)
        for owner, names in owned_volumes().items():
            if owner not in services:
                result.setdefault(owner, {"containers": [], "volumes": []})["volumes"] = names
        for service_id, entry in result.items():
            entry["service_id"] = service_id
            entry["definition"] = definition_path(service_id).is_file()
            entry["name"] = read_name(service_id, entry["containers"])
        return sorted(result.values(), key=lambda entry: entry["service_id"])

    def read_name(service_id, rows):
        try:
            return json.loads(definition_path(service_id).read_text(encoding="utf-8")).get("name") or service_id
        except (OSError, ValueError, AttributeError):
            pass
        for row in rows:
            try:
                label = env.docker("inspect", "--format", '{{index .Config.Labels "io.dkhub.name"}}', row["name"]).strip()
                if label:
                    return label
            except HTTPException:
                continue
        return service_id

    @router.post("/leftovers/{service_id}/restore")
    def restore_leftover(service_id: str):
        """Give the newest leftover container its service name back. It stays stopped."""
        if not SERVICE.fullmatch(service_id):
            raise HTTPException(404, "Service not found")
        with service_data_operation(), env.install_lock:
            rows = containers()
            if any(row["name"] == service_id for row in rows):
                raise HTTPException(409, "Der Dienst existiert bereits.")
            candidates = sorted(leftovers_of(service_id, rows), key=lambda row: row["created"])
            if not candidates:
                raise HTTPException(404, "Kein zurückgelassener Container für diesen Dienst.")
            env.docker("rename", candidates[-1]["name"], service_id)
            return env.inspect_service(service_id)

    @router.delete("/leftovers/{service_id}")
    def delete_leftover(service_id: str):
        """Remove leftover containers, volumes and the definition of a service that no longer exists."""
        if not SERVICE.fullmatch(service_id):
            raise HTTPException(404, "Service not found")
        with service_data_operation(), env.install_lock:
            rows = containers()
            if any(row["name"] == service_id for row in rows):
                raise HTTPException(409, "Der Dienst existiert noch. Deinstalliere ihn über seine Karte.")
            removed = []
            for row in leftovers_of(service_id, rows):
                env.docker("rm", "-f", "--", row["name"])
                removed.append(row["name"])
            for name in owned_volumes().get(service_id, []):
                env.docker("volume", "rm", "--", name)
                removed.append(name)
            if definition_path(service_id).is_file():
                definition_path(service_id).unlink()
                removed.append("definition")
            return {"service_id": service_id, "removed": removed}

    def recover_interrupted() -> list[str]:
        """Rename a leftover back when its service vanished, e.g. after a crash during a settings change."""
        restored = []
        with service_data_operation(), env.install_lock:
            rows = containers()
            services = {row["name"] for row in rows if SERVICE.fullmatch(row["name"])}
            pending = {}
            for row in rows:
                match = LEFTOVER.fullmatch(row["name"])
                if match and match.group(1) not in services:
                    pending.setdefault(match.group(1), []).append(row)
            for service_id, candidates in pending.items():
                newest = max(candidates, key=lambda row: row["created"])
                env.docker("rename", newest["name"], service_id)
                restored.append(service_id)
                LOGGER.warning("Unterbrochene Aktion: %s heißt wieder %s.", newest["name"], service_id)
        return restored

    def start_failed() -> list[str]:
        """Start autostart services whose start failed, once their bind address exists on this host.

        At boot Docker may start before the network has the server's address; the publish fails and
        Docker does not retry. A manually stopped service has no start error and is left alone.
        """
        started = []
        names = env.docker("ps", "-a", "--filter", f"label={MANAGED_LABEL}", "--format", "{{.Names}}").split()
        for name in names:
            if not SERVICE.fullmatch(name):
                continue
            service = env.inspect_service(name)
            if not (service.get("autostart") and service.get("start_error")
                    and service["state"] in {"created", "exited", "dead"}):
                continue
            if service.get("host_ip") and not address_exists(service["host_ip"]):
                LOGGER.info("%s wartet auf die Adresse %s.", name, service["host_ip"])
                continue
            if service.get("host_ip") and service.get("host_port") and not env.port_free(service["host_ip"], service["host_port"]):
                LOGGER.warning("%s: Port %s ist von einem anderen Programm belegt.", name, service["host_port"])
                continue
            try:
                with service_data_operation():
                    env.docker("start", "--", name, timeout=60)
                started.append(name)
                LOGGER.warning("%s nachgestartet (vorher: %s).", name, service["start_error"])
            except HTTPException as exc:
                LOGGER.warning("%s ließ sich nicht starten: %s", name, exc.detail)
        return started

    @router.post("/recover")
    def recover():
        return {"restored": recover_interrupted(), "started": start_failed()}

    router.recover_interrupted = recover_interrupted
    router.start_failed = start_failed
    return router


def address_exists(ip: str) -> bool:
    """Whether this host has the address yet (binding to a foreign address fails with EADDRNOTAVAIL)."""
    with socket.socket() as sock:
        try:
            sock.bind((ip, 0))
        except OSError as exc:
            return exc.errno not in {errno.EADDRNOTAVAIL, getattr(errno, "WSAEADDRNOTAVAIL", -1)}
    return True


def after_boot(recover, start_failed, *, window=900.0, wait=20.0):
    """Repair interrupted operations, then retry failed autostarts while the network may still come up."""
    def run():
        deadline = time.monotonic() + window
        recovered = False
        while time.monotonic() < deadline:
            try:
                if not recovered:
                    recover()
                    recovered = True
                start_failed()
            except (HTTPException, BackupError, OSError):
                pass  # Docker not up yet, or another operation is running.
            time.sleep(wait)
        if not recovered:
            LOGGER.warning("Docker war nach dem Start nicht erreichbar; unterbrochene Aktionen wurden nicht geprüft.")
    thread = threading.Thread(target=run, daemon=True, name="dkdirector-after-boot")
    thread.start()
    return thread


