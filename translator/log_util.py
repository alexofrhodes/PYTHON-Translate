"""Append-only log under data/translate.log."""
from __future__ import annotations

from datetime import datetime, timezone

from translator.config import DATA_DIR

_LOG = DATA_DIR / "translate.log"


def log(message: str) -> None:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with _LOG.open("a", encoding="utf-8") as f:
            f.write(f"{ts} {message}\n")
    except OSError:
        pass
