import importlib.util
from pathlib import Path

import pytest

import data_paths as hub_paths

spec = importlib.util.spec_from_file_location(
    "director_data_paths", Path(__file__).resolve().parents[2] / "director" / "data_paths.py")
director_paths = importlib.util.module_from_spec(spec)
spec.loader.exec_module(director_paths)


@pytest.fixture
def fake_repo(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    for module in (hub_paths, director_paths):
        monkeypatch.setattr(module, "REPO", repo)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "appdata"))
    monkeypatch.delenv("DKHUB_DATA_DIR", raising=False)
    return repo


def test_both_processes_agree_on_the_data_folder(fake_repo, monkeypatch):
    assert hub_paths.default_root() == director_paths.default_root()
    assert hub_paths.hub_dir() == director_paths.hub_dir()
    assert hub_paths.data_root().parent == fake_repo.parent / "appdata"
    monkeypatch.setenv("DKHUB_DATA_DIR", str(fake_repo.parent / "elsewhere"))
    assert hub_paths.hub_dir() == director_paths.hub_dir() == fake_repo.parent / "elsewhere" / "hub"
    assert director_paths.director_dir() == fake_repo.parent / "elsewhere" / "director"


def test_state_lives_outside_the_checkout(fake_repo):
    assert fake_repo not in hub_paths.hub_dir().parents
    assert fake_repo not in director_paths.director_dir().parents


def test_an_unmigrated_checkout_keeps_its_old_folder_until_the_new_one_exists(fake_repo):
    legacy = fake_repo / "backend" / ".local"
    legacy.mkdir(parents=True)
    assert hub_paths.hub_dir() == legacy
    (hub_paths.data_root() / "hub").mkdir(parents=True)
    assert hub_paths.hub_dir() == hub_paths.data_root() / "hub"


def test_an_explicit_data_folder_never_falls_back_to_the_checkout(fake_repo, monkeypatch):
    (fake_repo / "backend" / ".local").mkdir(parents=True)
    monkeypatch.setenv("DKHUB_DATA_DIR", str(fake_repo.parent / "data"))
    assert hub_paths.hub_dir() == fake_repo.parent / "data" / "hub"
