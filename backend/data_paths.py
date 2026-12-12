"""Where DKHub keeps its state: outside the source checkout.

`git clean -xdf`, a fresh clone or deleting the checkout must not take the catalog, API keys,
MCP tokens, Forge projects or backups with it. `director/data_paths.py` holds the same rules for
DKDirector; `backend/tests/test_data_paths.py` keeps both in step.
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
