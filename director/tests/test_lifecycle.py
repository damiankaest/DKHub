"""Uninstall, leftovers, repair after interruption, idempotent installs and restore activation."""

import json

import pytest
from fastapi.testclient import TestClient

from director import main, service_data
from director.volumes import Volume

client = TestClient(main.app)
TOKEN = {"X-Director-Token": "test-token"}
SID = "dkhub-" + "a" * 32


class FakeDocker:
    """Containers and volumes with just enough Docker behaviour for the lifecycle routes."""

    def __init__(self):
        self.containers = {}  # name -> {"state", "created", "labels", "image", "volumes"}
        self.volumes = {}     # name -> owner service id
        self.calls = []

    def add(self, name, state="running", created="2026-12-01 10:00:00", volumes=(), image="app:1"):
        labels = {"io.dkhub.director": "managed", "io.dkhub.name": "App", "io.dkhub.port": "80",
                  "io.dkhub.host-ip": "127.0.0.1", "io.dkhub.host-port": "25000"}
        self.containers[name] = {"state": state, "created": created, "labels": labels, "image": image,
                                 "volumes": list(volumes)}
        for volume in volumes:
            self.volumes[volume] = name.split("-alt-")[0].removesuffix("-rollback")

    def inspect(self, name):
        item = self.containers[name]
        return {"Name": "/" + name, "State": {"Status": item["state"]},
                "Config": {"Labels": item["labels"], "Image": item["image"]}, "HostConfig": {"RestartPolicy": {"Name": "unless-stopped"}},
                "NetworkSettings": {"Ports": {"80/tcp": [{"HostIp": "127.0.0.1", "HostPort": "25000"}]}},
                "Mounts": [{"Type": "volume", "Name": v, "Destination": "/" + v.split(".")[-1], "RW": True} for v in item["volumes"]]}

    def __call__(self, *args, **kwargs):
        self.calls.append(args)
        if args[0] == "ps":
            if "name=" in " ".join(args):
                wanted = next(a for a in args if a.startswith("name=")).removeprefix("name=^/").removesuffix("$")
                return wanted + "\n" if wanted in self.containers else ""
            if args[-1] == "{{.Names}}":
                return "".join(name + "\n" for name in self.containers)
            return "".join(f"{n}|{c['state']}|{c['created']}\n" for n, c in self.containers.items())
        if args[0] == "volume" and args[1] == "ls":
            return "".join(f"{n}|{o}\n" for n, o in self.volumes.items())
        if args[0] == "volume" and args[1] == "rm":
            del self.volumes[args[-1]]
            return ""
        if args[:2] == ("inspect", "--format"):
            return json.dumps(self.containers[args[-1]]["labels"]) if "json" in args[2] else self.containers[args[-1]]["labels"]["io.dkhub.name"]
        if args[0] == "inspect":
            name = args[-1]
            if name not in self.containers:
                raise main.HTTPException(502, "no such container")
            return json.dumps([self.inspect(name)])
        if args[0] == "stop":
            self.containers[args[-1]]["state"] = "exited"
        if args[0] == "rm":
            self.containers.pop(args[-1], None)
        if args[0] == "update":
            return ""
        if args[0] == "rename":
            self.containers[args[2]] = self.containers.pop(args[1])
        return ""


@pytest.fixture
def docker(monkeypatch, tmp_path):
    monkeypatch.setenv("DKDIRECTOR_TOKEN", "test-token")
    monkeypatch.setenv("DKDIRECTOR_DATA_DIR", str(tmp_path))
    fake = FakeDocker()
    monkeypatch.setattr(main, "docker", fake)
    monkeypatch.setattr(main, "storage_issue", lambda *args, **kwargs: None)
    return fake


def test_uninstall_keeping_data_leaves_volumes_definition_and_lists_them(docker):
    docker.add(SID, volumes=[SID + ".db"])
    service_data.save_definition(SID, "App", "app:1", 80, "127.0.0.1", 25000, [Volume(SID, "db", "/db")])
    response = client.delete(f"/services/{SID}?data=keep", headers=TOKEN)
    assert response.status_code == 200, response.text
    assert response.json()["volumes"] == [SID + ".db"]
    assert SID not in docker.containers and SID + ".db" in docker.volumes
    assert [args[0] for args in docker.calls if args[0] in {"stop", "rm"}] == ["stop", "rm"]
    left = client.get("/leftovers", headers=TOKEN).json()
    assert left == [{"service_id": SID, "name": "App", "definition": True, "containers": [], "volumes": [SID + ".db"]}]
    assert client.delete(f"/leftovers/{SID}", headers=TOKEN).json()["removed"] == [SID + ".db", "definition"]
    assert client.get("/leftovers", headers=TOKEN).json() == []


def test_uninstall_deleting_data_removes_volumes_old_containers_and_definition(docker):
    docker.add(SID, state="exited", volumes=[SID + ".db"])
    docker.add(SID + "-alt-12345678", state="exited")
    service_data.save_definition(SID, "App", "app:1", 80, "127.0.0.1", 25000, [Volume(SID, "db", "/db")])
    response = client.delete(f"/services/{SID}?data=delete", headers=TOKEN)
    assert response.status_code == 200
    assert docker.containers == {} and docker.volumes == {}
    assert not service_data.definition_path(SID).exists()
    assert not any(args[0] == "stop" for args in docker.calls)


def test_uninstall_requires_token_a_mode_and_a_managed_service(docker):
    docker.add(SID)
    assert client.delete(f"/services/{SID}?data=keep").status_code == 403
    assert client.delete(f"/services/{SID}", headers=TOKEN).status_code == 422
    assert client.delete("/services/dkhub-" + "b" * 32 + "?data=keep", headers=TOKEN).status_code in {404, 502}
    assert SID in docker.containers


def test_a_service_that_vanished_mid_change_is_renamed_back(docker):
    docker.add(SID + "-alt-00000001", state="exited", created="2026-12-01 09:00:00")
    docker.add(SID + "-alt-00000002", state="exited", created="2026-12-01 10:00:00")
    other = "dkhub-" + "c" * 32
    docker.add(other)
    docker.add(other + "-alt-00000003", state="exited")  # Kept on purpose next to a living service.
    assert main.lifecycle.recover_interrupted() == [SID]
    assert SID in docker.containers and SID + "-alt-00000001" in docker.containers
    assert ("rename", SID + "-alt-00000002", SID) in docker.calls
    assert other + "-alt-00000003" in docker.containers
    assert main.lifecycle.recover_interrupted() == []


def test_a_leftover_can_be_restored_by_hand_but_never_over_a_service(docker):
    docker.add(SID + "-rollback", state="exited")
    assert client.post(f"/leftovers/{SID}/restore", headers=TOKEN).json()["id"] == SID
    assert client.post(f"/leftovers/{SID}/restore", headers=TOKEN).status_code == 409
    assert client.delete(f"/leftovers/{SID}", headers=TOKEN).status_code == 409


def test_a_repeated_install_with_the_same_id_returns_the_first_service(docker, monkeypatch):
    monkeypatch.setenv("DKDIRECTOR_BIND_IP", "127.0.0.1")
    install_id = "d" * 32
    docker.add("dkhub-" + install_id, image="nginx:1")
    body = {"install_id": install_id, "name": "App", "image": "nginx:1", "port": 80}
    response = client.post("/services", headers=TOKEN, json=body)
    assert response.status_code == 201 and response.json()["existing"] and response.json()["id"] == "dkhub-" + install_id
    assert not any(args[0] in {"run", "pull"} for args in docker.calls)
    assert client.post("/services", headers=TOKEN, json={**body, "image": "other:1"}).status_code == 409
    assert client.post("/services", headers=TOKEN, json={**body, "install_id": "not-hex"}).status_code == 422


def test_a_concurrent_duplicate_inside_the_lock_starts_nothing(docker):
    docker.add(SID)
    assert main.start_container(SID, "App", "app:1", 80, "127.0.0.1", (), []) == 25000
    assert not any(args[0] == "run" for args in docker.calls)


def test_listing_writes_a_definition_for_older_services(docker):
    docker.add(SID, volumes=[SID + ".db"])
    services = client.get("/services", headers=TOKEN).json()
    assert services[0]["id"] == SID
    record, volumes = service_data.load_definition(SID)
    assert (record["image"], record["host_port"], record["container_port"]) == ("app:1", 25000, 80)
    assert volumes == [Volume(SID, "db", "/db")]


class MemoryEngine:
    def __init__(self, service, generation):
        self.data = {Volume(service, "db", "/db"): b"current", Volume(service, "db", "/db", generation): b"restored"}
        self.removed, self.fail = [], False

    def discover(self, service):
        return sorted(self.data, key=lambda v: v.generation)

    def names(self, *filters):
        return {v.name for v in self.data}

    def require_stopped(self, volume):
        pass

    def export(self, volume, output):
        output.write(self.data[volume])

    def replace_contents(self, source, target):
        if self.fail:
            raise main.BackupError("copy failed")
        self.data[target] = self.data[source]

    def remove(self, volume):
        self.removed.append(volume)
        del self.data[volume]


def test_activating_a_restore_backs_up_current_data_then_replaces_it(docker, monkeypatch):
    generation = "e" * 32
    engine = MemoryEngine(SID, generation)
    monkeypatch.setattr(service_data, "volume_engine", lambda: engine)
    docker.add(SID, state="exited", volumes=[SID + ".db"])
    service_data.save_definition(SID, "App", "app:1", 80, "127.0.0.1", 25000, [Volume(SID, "db", "/db")])
    base = f"/services/{SID}/backups"
    assert client.get(base + "/restores", headers=TOKEN).json() == [
        {"generation": generation, "volumes": [{"key": "db", "target": "/db", "name": f"{SID}.db.restore-{generation}"}]}]
    response = client.post(f"{base}/restores/{generation}/activate", headers=TOKEN)
    assert response.status_code == 200, response.text
    assert engine.data == {Volume(SID, "db", "/db"): b"restored"}
    safety = response.json()["safety_backup"]
    assert client.get(base, headers=TOKEN).json()[0]["id"] == safety["id"]
    assert client.get(base + "/restores", headers=TOKEN).json() == []


def test_activation_needs_a_stopped_service_and_reports_where_the_old_data_is(docker, monkeypatch):
    generation = "e" * 32
    engine = MemoryEngine(SID, generation)
    monkeypatch.setattr(service_data, "volume_engine", lambda: engine)
    docker.add(SID, state="running", volumes=[SID + ".db"])
    service_data.save_definition(SID, "App", "app:1", 80, "127.0.0.1", 25000, [Volume(SID, "db", "/db")])
    path = f"/services/{SID}/backups/restores/{generation}/activate"
    assert client.post(path, headers=TOKEN).status_code == 409
    docker.containers[SID]["state"] = "exited"
    engine.fail = True
    response = client.post(path, headers=TOKEN)
    assert response.status_code == 502 and "vorherigen Daten liegen im Backup" in response.json()["detail"]
    assert len(client.get(f"/services/{SID}/backups", headers=TOKEN).json()) == 1
    assert client.post(f"/services/{SID}/backups/restores/{'f' * 32}/activate", headers=TOKEN).status_code in {404, 409}


def test_failed_autostarts_are_started_once_their_address_exists(docker, monkeypatch):
    from director import lifecycle
    failed = "dkhub-" + "1" * 32
    stopped = "dkhub-" + "2" * 32
    docker.add(failed, state="exited")
    docker.add(stopped, state="exited")
    errors = {failed: "cannot assign requested address", stopped: None}
    real_inspect = docker.inspect

    def inspect(name):
        item = real_inspect(name)
        item["State"]["Error"] = errors.get(name) or ""
        return item
    monkeypatch.setattr(docker, "inspect", inspect)
    present = {"value": False}
    monkeypatch.setattr(lifecycle, "address_exists", lambda ip: present["value"])
    monkeypatch.setattr(main, "port_is_free", lambda ip, port: True)
    assert main.lifecycle.start_failed() == []
    present["value"] = True
    assert main.lifecycle.start_failed() == [failed]
    assert ("start", "--", failed) in docker.calls
    assert ("start", "--", stopped) not in docker.calls  # Stopped by hand: no start error, stays off.
    monkeypatch.setattr(main, "port_is_free", lambda ip, port: False)
    assert main.lifecycle.start_failed() == []


def test_address_exists_knows_loopback_and_rejects_foreign_addresses():
    from director.lifecycle import address_exists
    assert address_exists("127.0.0.1")
    assert not address_exists("192.0.2.123")  # TEST-NET-1 is never assigned to this machine.


def test_autostart_of_a_service_changes_its_restart_policy_without_recreating(docker):
    docker.add(SID, state="exited")
    service_data.save_definition(SID, "App", "app:1", 80, "127.0.0.1", 25000, [], "no")
    response = client.post(f"/services/{SID}/autostart", headers=TOKEN, json={"enabled": True})
    assert response.status_code == 200, response.text
    assert ("update", "--restart", "unless-stopped", "--", SID) in docker.calls
    assert not any(args[0] in {"run", "rm", "rename"} for args in docker.calls)
    assert service_data.load_definition(SID)[0]["restart_policy"] == "unless-stopped"
    client.post(f"/services/{SID}/autostart", headers=TOKEN, json={"enabled": False})
    assert ("update", "--restart", "no", "--", SID) in docker.calls
    assert client.post("/services/dkhub-" + "9" * 32 + "/autostart", headers=TOKEN, json={"enabled": True}).status_code in {404, 502}
