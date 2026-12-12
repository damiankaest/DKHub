"""Print one SHA-256 over the given files and folders (folders recursively, names included).

The start scripts compare it with the value stored after the last successful install or build,
so DKHub only reinstalls or rebuilds when something changed and starts without internet otherwise.
Usage: python scripts/fingerprint.py PATH [PATH ...]
"""

import hashlib
import os
import sys
from pathlib import Path

SKIP = {"node_modules", "dist", "__pycache__", ".venv"}


def files(path: Path):
    if path.is_file():
        yield path
    elif path.is_dir():
        for directory, dirs, names in os.walk(path):
            dirs[:] = sorted(item for item in dirs if item not in SKIP)
            for name in sorted(names):
                yield Path(directory) / name


def fingerprint(paths) -> str:
    digest = hashlib.sha256()
    for root in map(Path, paths):
        for path in files(root):
            digest.update(path.as_posix().encode("utf-8", "replace") + b"\0")
            digest.update(path.read_bytes())
            digest.update(b"\0")
    return digest.hexdigest()


if __name__ == "__main__":
    print(fingerprint(sys.argv[1:]))
