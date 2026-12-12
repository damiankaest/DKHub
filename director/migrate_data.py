"""Move DKHub state out of the source checkout.

Run from the project root: python -m director.migrate_data [--dry-run]

Copies backend/.local to <data>/hub and director/.local to <data>/director, checks the copy,
then renames the old folder to .local-migrated-<time>. Until a section is migrated, DKHub keeps
reading the old folder (see data_paths.section), so a failed or skipped migration loses nothing.
Docker volumes are not touched.
"""

import argparse
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from .data_paths import REPO, data_root

RESERVE = 50 * 1024 * 1024


class MigrationError(Exception):
    """The migration stopped before anything was switched over."""


def sections(repo: Path = REPO):
    return (("hub", repo / "backend" / ".local"), ("director", repo / "director" / ".local"))


def inventory(folder: Path) -> dict[str, int]:
    """Relative path -> size of every file, without following links."""
    found = {}
    for directory, dirs, files in os.walk(folder):
        base = Path(directory)
        for name in files + [item for item in dirs if (base / item).is_symlink()]:
            path = base / name
            found[path.relative_to(folder).as_posix()] = 0 if path.is_symlink() else path.lstat().st_size
    return found


def migrate(root: Path | None = None, *, repo: Path = REPO, dry_run=False, out=print) -> list[str]:
    root = Path(root or data_root())
    moved = []
    for name, legacy in sections(repo):
        target = root / name
        if not legacy.is_dir() or legacy.is_symlink():
            continue
        if target.exists():
            out(f"{name}: {target} wird bereits verwendet; {legacy} wird nicht mehr gelesen.")
            continue
        files = inventory(legacy)
        need = sum(files.values())
        root.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(root).free
        if need * 1.1 + RESERVE > free:
            raise MigrationError(f"{name}: {need // 2**20} MB nötig, auf {root} sind nur {free // 2**20} MB frei. "
                                 "Setze DKHUB_DATA_DIR auf ein Laufwerk mit genug Platz.")
        if dry_run:
            out(f"{name}: würde {len(files)} Dateien ({need // 2**20} MB) von {legacy} nach {target} kopieren.")
            continue
        staging = root / f".{name}.migrating"
        if staging.exists():
            shutil.rmtree(staging)
        try:
            shutil.copytree(legacy, staging, symlinks=True)
            if inventory(staging) != files:
                raise MigrationError(f"{name}: Die Kopie in {staging} weicht vom Original ab. Nichts wurde umgestellt.")
            if os.name != "nt":
                os.chmod(staging, 0o700)
            os.replace(staging, target)
        except OSError as exc:
            shutil.rmtree(staging, ignore_errors=True)
            raise MigrationError(f"{name}: Kopieren nach {target} fehlgeschlagen: {exc}. Nichts wurde umgestellt.") from exc
        moved.append(name)
        out(f"{name}: {len(files)} Dateien nach {target} übernommen.")
        kept = legacy.with_name(".local-migrated-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
        try:
            legacy.rename(kept)
            out(f"{name}: Der alte Ordner heißt jetzt {kept}. Er kann nach einer Prüfung gelöscht werden.")
        except OSError as exc:
            out(f"{name}: {legacy} konnte nicht umbenannt werden ({exc}); er wird nicht mehr gelesen.")
    return moved


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="Only show what would be copied")
    options = parser.parse_args(argv)
    print(f"DKHub-Daten: {data_root()}")
    try:
        migrate(dry_run=options.dry_run)
    except MigrationError as exc:
        print(f"Migration nicht ausgeführt: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
