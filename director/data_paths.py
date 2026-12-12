"""Where DKDirector keeps service records, backups and Forge PostgreSQL secrets.

Same rules as backend/data_paths.py (kept in step by backend/tests/test_data_paths.py):
outside the source checkout, so `git clean -xdf` or a fresh clone cannot delete them.
"""

import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def default_root() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "DKHub"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "dkhub"


def data_root() -> Path:
    explicit = os.environ.get("DKHUB_DATA_DIR", "").strip()
    return Path(explicit) if explicit else default_root()


def section(name: str, legacy: Path) -> Path:
    """data_root()/name. A checkout that was not migrated yet keeps using its old .local folder."""
    target = data_root() / name
    if not os.environ.get("DKHUB_DATA_DIR", "").strip() and not target.exists() and legacy.is_dir():
        return legacy
    return target


def hub_dir() -> Path:
    return section("hub", REPO / "backend" / ".local")


def director_dir() -> Path:
    return section("director", REPO / "director" / ".local")
