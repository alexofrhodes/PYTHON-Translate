"""Set Argos env before any argostranslate import.

Stanza SBD tries to download models and fails on some SSL setups.
MiniSBD is already installed and works offline after first cache.
"""
from __future__ import annotations

import os

os.environ.setdefault("ARGOS_CHUNK_TYPE", "MINISBD")
os.environ.setdefault("ARGOS_STANZA_AVAILABLE", "0")
os.environ.setdefault("ARGOS_DEVICE_TYPE", "cpu")
