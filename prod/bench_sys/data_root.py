"""The Glass Compost (elle.gls) data roots.

One setting file: GLASS-COMPOST\\data-root.local (KEY=value lines, not in git).
An env var of the same name wins. Defaults are the local data/ folder.
"""

from __future__ import annotations

import os
from pathlib import Path

ROM = Path(__file__).resolve().parents[2]
LOCAL = ROM / "data-root.local"

DATA = ROM / "data"

# Defaults keep everything inside this folder (data/), so a standalone clone
# needs no settings file. Point a key somewhere else with data-root.local or
# an env var of the same name.
DEFAULTS = {
    "GLASS_COMPOST_STORE": str(DATA / "store"),
    "GLASS_COMPOST_YARD_DB": str(DATA / "yard.db"),
    "GLASS_COMPOST_FAX_DIR": str(DATA / "fax"),
    "GLASS_LOGS_ROOT": str(DATA / "logs"),
}


def load() -> dict[str, str]:
    vals = dict(DEFAULTS)
    if LOCAL.is_file():
        for line in LOCAL.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if v.strip():
                vals[k.strip()] = v.strip()
    for k in list(vals):
        if os.environ.get(k):
            vals[k] = os.environ[k]
    return vals


def get(key: str) -> Path:
    return Path(load()[key])
