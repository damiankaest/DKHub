"""Kopiert die aktuelle DKHub-KI-Konfiguration einmalig ins RAM des lokalen DKStudio-Containers."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess

PROJECT = Path(__file__).resolve().parents[1]
LOCAL_HOSTS = {
    "npipe:////./pipe/docker_engine", "npipe:////./pipe/dockerDesktopLinuxEngine",
    "unix:///var/run/docker.sock", "unix:///run/docker.sock",
    f"unix://{Path.home()}/.docker/desktop/docker.sock", f"unix://{Path.home()}/.docker/run/docker.sock",
}

# Executed inside DKStudio. Only stdin contains the snapshot.
INSTALL = """
import json, os, sys, tempfile
from pathlib import Path

settings = json.load(sys.stdin)
target = Path('/dev/shm/dkstudio-ai.json')
fd, tmp = tempfile.mkstemp(dir=target.parent)
try:
    with os.fdopen(fd, 'w') as stream:
        os.fchmod(fd, 0o600)
        json.dump(settings, stream)
    os.replace(tmp, target)
except BaseException:
    Path(tmp).unlink(missing_ok=True)
    raise
"""


def docker(*args, payload=None):
    env = os.environ.copy()
    env.pop("OPENAI_API_KEY", None)
    if args[0] == "--host":
        env.pop("DOCKER_CONTEXT", None)
        env.pop("DOCKER_HOST", None)
    result = subprocess.run(
        ["docker", *args], input=payload, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        check=True, timeout=15, env=env,
    )
    return result.stdout.decode().strip()


def local_container():
    marker = (PROJECT / ".dkforge-project").read_text(encoding="ascii")
    match = re.fullmatch(r"([a-f0-9]{32}):[0-9]+", marker)
    if not match:
        raise SystemExit("Ungültige DKForge-Projektkennung.")
    project = match[1]
    contexts = {"default", "desktop-linux"}
    host = os.environ.get("DOCKER_HOST")
    if os.environ.get("DOCKER_CONTEXT", "default") not in contexts or (host and host not in LOCAL_HOSTS):
        raise SystemExit("Nur der lokale Docker-Dienst wird unterstützt.")
    context = docker("context", "show")
    if context not in contexts:
        raise SystemExit("Unbekannter Docker-Kontext.")
    endpoint = docker("context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}")
    if endpoint not in LOCAL_HOSTS or (host and host != endpoint):
        raise SystemExit("Der Docker-Endpunkt ist nicht lokal oder nicht eindeutig.")

    # Pin both the local endpoint and the full container ID against context switches and redeploys.
    name = f"dkhub-{project}"
    fields = ('{{.Id}} {{.Name}} {{.Config.Image}} {{index .Config.Labels "io.dkhub.forge"}} '
              '{{index .Config.Labels "io.dkhub.director"}} {{.State.Running}}')
    cid, service, image, label, owner, running = docker(
        "--host", endpoint, "container", "inspect", "--format", fields, name
    ).split()
    if (not re.fullmatch("[a-f0-9]{64}", cid) or service != "/" + name or label != project
            or owner != "managed" or running != "true"
            or not re.fullmatch(rf"dkforge/project-{project}:(?:v1|r[a-f0-9]{{32}})", image)):
        raise SystemExit("Der laufende Container gehört nicht eindeutig zu diesem DKForge-Projekt.")
    return endpoint, cid


def snapshot(disable):
    off = {"enabled": False, "openai_model": "", "openai_key": ""}
    if disable:
        return off
    if "DKHUB_SETTINGS_FILE" in os.environ:
        path = Path(os.environ["DKHUB_SETTINGS_FILE"])
    elif PROJECT.parent.name == "projects" and PROJECT.parent.parent.name == "forge":
        path = PROJECT.parents[2] / "settings.json"
    else:
        raise SystemExit("Außerhalb des DKForge-Projektordners bitte DKHUB_SETTINGS_FILE setzen.")
    saved = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(saved, dict):
        raise ValueError()
    if saved.get("enabled") is not True or not saved.get("openai_key"):
        return off
    model, key = saved.get("openai_model", "gpt-6-luna"), saved["openai_key"]
    for value, limit in ((model, 100), (key, 500)):
        if (not isinstance(value, str) or not 1 <= len(value) <= limit
                or not value.isascii() or not value.isprintable() or " " in value):
            raise SystemExit("Ungültige KI-Konfiguration in DKHub.")
    return {"enabled": True, "openai_model": model, "openai_key": key}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disable", action="store_true", help="KI abschalten und die Momentaufnahme leeren.")
    args = parser.parse_args(argv)
    try:
        endpoint, cid = local_container()
        settings = snapshot(args.disable)
        docker("--host", endpoint, "exec", "-i", cid, "python", "-I", "-c", INSTALL,
               payload=json.dumps(settings).encode())
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError):
        raise SystemExit("Übertragung fehlgeschlagen. Prüfe DKForge, Docker und die DKHub-Einstellungen.") from None
    print("KI-Konfiguration für DKStudio übernommen." if settings["enabled"] else "KI in DKStudio deaktiviert.")


if __name__ == "__main__":
    main()
