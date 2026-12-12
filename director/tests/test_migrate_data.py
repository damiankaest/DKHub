import os
from pathlib import Path

import pytest

from director import migrate_data


def make_checkout(repo: Path):
    hub = repo / "backend" / ".local"
    (hub / "images").mkdir(parents=True)
    (hub / "apps.json").write_text("[]", encoding="utf-8")
    (hub / "settings.json").write_text('{"openai_key": "x"}', encoding="utf-8")
    (hub / "images" / ("a" * 64 + ".png")).write_bytes(b"\x89PNG" + b"0" * 100)
    director = repo / "director" / ".local"
    (director / "services").mkdir(parents=True)
    (director / "services" / "dkhub-1.json").write_text("{}", encoding="utf-8")
    (director / "backups" / "svc" / "b1").mkdir(parents=True)
    (director / "backups" / "svc" / "b1" / "0.data").write_bytes(os.urandom(2048))
    return hub, director


def test_moves_both_sections_and_keeps_the_old_folders_renamed(tmp_path):
    repo, root = tmp_path / "repo", tmp_path / "data"
    hub, director = make_checkout(repo)
    before = migrate_data.inventory(hub), migrate_data.inventory(director)
    assert migrate_data.migrate(root, repo=repo, out=lambda _: None) == ["hub", "director"]
    assert migrate_data.inventory(root / "hub") == before[0]
    assert migrate_data.inventory(root / "director") == before[1]
    assert not hub.exists() and not director.exists()
    assert [p.name.startswith(".local-migrated-") for p in (repo / "backend").iterdir()] == [True]
    assert not list(root.glob(".*.migrating"))


def test_running_twice_changes_nothing(tmp_path):
    repo, root = tmp_path / "repo", tmp_path / "data"
    make_checkout(repo)
    migrate_data.migrate(root, repo=repo, out=lambda _: None)
    assert migrate_data.migrate(root, repo=repo, out=lambda _: None) == []


def test_an_existing_target_is_never_overwritten(tmp_path):
    repo, root = tmp_path / "repo", tmp_path / "data"
    hub, _ = make_checkout(repo)
    (root / "hub").mkdir(parents=True)
    (root / "hub" / "apps.json").write_text('[{"keep": true}]', encoding="utf-8")
    assert migrate_data.migrate(root, repo=repo, out=lambda _: None) == ["director"]
    assert (root / "hub" / "apps.json").read_text(encoding="utf-8") == '[{"keep": true}]'
    assert hub.exists()


def test_dry_run_and_missing_space_leave_everything_in_place(tmp_path, monkeypatch):
    repo, root = tmp_path / "repo", tmp_path / "data"
    hub, director = make_checkout(repo)
    assert migrate_data.migrate(root, repo=repo, dry_run=True, out=lambda _: None) == []
    monkeypatch.setattr(migrate_data.shutil, "disk_usage", lambda _: type("U", (), {"free": 1})())
    with pytest.raises(migrate_data.MigrationError, match="DKHUB_DATA_DIR"):
        migrate_data.migrate(root, repo=repo, out=lambda _: None)
    assert hub.exists() and director.exists() and not (root / "hub").exists()


def test_a_failed_copy_switches_nothing(tmp_path, monkeypatch):
    repo, root = tmp_path / "repo", tmp_path / "data"
    hub, _ = make_checkout(repo)

    def broken(src, dst, **_):
        Path(dst).mkdir(parents=True)
        raise OSError("disk full")
    monkeypatch.setattr(migrate_data.shutil, "copytree", broken)
    with pytest.raises(migrate_data.MigrationError, match="Nichts wurde umgestellt"):
        migrate_data.migrate(root, repo=repo, out=lambda _: None)
    assert hub.exists() and not (root / "hub").exists() and not (root / ".hub.migrating").exists()
