"""Tests never read or write the data of a DKHub that runs on this machine."""

import os
import tempfile

# Set before any test module imports the Director, so default paths point here too.
os.environ.setdefault("DKHUB_DATA_DIR", tempfile.mkdtemp(prefix="dkhub-director-tests-"))
os.environ.pop("DKDIRECTOR_DATA_DIR", None)
