"""Tests never read or write the data of a DKHub that runs on this machine."""

import os
import tempfile

# Set before any test module imports the Hub: catalog, settings and MCP paths are read at import.
os.environ.setdefault("DKHUB_DATA_DIR", tempfile.mkdtemp(prefix="dkhub-hub-tests-"))
for name in ("DKHUB_APPS_FILE", "DKHUB_SETTINGS_FILE", "DKHUB_IMAGE_DIR", "DKHUB_MCP_FILE", "DKFORGE_ROOT"):
    os.environ.pop(name, None)
