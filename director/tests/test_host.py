"""Docker status, starting Docker and DKHub's own autostart, without touching the real host."""

import subprocess

import pytest
from fastapi.testclient import TestClient

from director import host, main

client = TestClient(main.app)
TOKEN = {"X-Director-Token": "test-token"}


@pytest.fixture
def fake_host(monkeypatch):
    monkeypatch.setenv("DKDIRECTOR_TOKEN", "test-token")
    state = {"installed": True, "running": False, "task": False, "calls": []}

    def run(args, timeout=30):
        state["calls"].append(args)
        done = lambda code, out="": subprocess.CompletedProcess(args, code, out, "")
        if args[:2] == ["docker", "version"]:
            return done(0, "29.2.1\n") if state["running"] else done(1)
        if args[:3] == ["docker", "desktop", "version"]:
            return done(0)
        if args[:3] == ["docker", "desktop", "start"]:
            state["running"] = True
            return done(0)
        if args[:2] == ["schtasks", "/Query"]:
            return done(0 if state["task"] else 1)
        if args[0] == "powershell.exe":
            state["task"] = "-Unregister" not in args
            return done(0)
        return done(1)
    monkeypatch.setattr(host, "run", run)
    monkeypatch.setattr(host, "WINDOWS", True)
    monkeypatch.setattr(host.shutil, "which", lambda name: "docker" if state["installed"] else None)
    return state


def test_status_reports_a_stopped_docker_that_dkhub_can_start(fake_host):
    assert client.get("/host").status_code == 403
    status = client.get("/host", headers=TOKEN).json()
    assert (status["docker"], status["docker_can_start"], status["autostart"]["enabled"]) == ("stopped", True, False)
    assert client.post("/host/docker/start", headers=TOKEN).json() == {"docker": "starting"}
    assert ["docker", "desktop", "start", "--detach"] in fake_host["calls"]
    assert client.get("/host", headers=TOKEN).json()["docker"] == "running"
    assert client.post("/host/docker/start", headers=TOKEN).json() == {"docker": "running"}


def test_missing_docker_points_to_the_start_script(fake_host):
    fake_host["installed"] = False
    assert client.get("/host", headers=TOKEN).json()["docker"] == "missing"
    response = client.post("/host/docker/start", headers=TOKEN)
    assert response.status_code == 409 and "start.ps1" in response.json()["detail"]


def test_dkhub_autostart_can_be_switched_on_and_off(fake_host):
    assert client.post("/host/autostart", headers=TOKEN, json={"enabled": True}).json()["enabled"] is True
    assert client.post("/host/autostart", headers=TOKEN, json={"enabled": False}).json()["enabled"] is False
    scripts = [args for args in fake_host["calls"] if args[0] == "powershell.exe"]
    assert scripts[0][-1].endswith("install-autostart.ps1") and scripts[1][-1] == "-Unregister"


def test_linux_only_reports_systemd(fake_host, monkeypatch):
    monkeypatch.setattr(host, "WINDOWS", False)
    response = client.post("/host/autostart", headers=TOKEN, json={"enabled": True})
    assert response.status_code == 409 and "systemctl enable" in response.json()["detail"]


def test_repair_ends_a_hanging_docker_desktop_before_starting(fake_host):
    client.post("/host/docker/start", headers=TOKEN, json={"repair": True})
    calls = fake_host["calls"]
    killed = [args[2] for args in calls if args[0] == "taskkill"]
    assert "Docker Desktop.exe" in killed and "com.docker.backend.exe" in killed
    assert ["wsl.exe", "--terminate", "docker-desktop"] in calls
    assert calls.index(["wsl.exe", "--terminate", "docker-desktop"]) < calls.index(["docker", "desktop", "start", "--detach"])


def test_a_plain_start_never_ends_processes(fake_host):
    client.post("/host/docker/start", headers=TOKEN)
    assert not any(args[0] in {"taskkill", "wsl.exe"} for args in fake_host["calls"])
