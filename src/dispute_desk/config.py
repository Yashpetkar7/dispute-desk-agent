"""Paths and names shared by every module.

Set DD_DATA_DIR to keep generated data somewhere else (for example a local disk
on Windows if the repo sits in a synced folder).
"""

from __future__ import annotations

import os
from pathlib import Path

# A made-up bank. Any likeness to a real institution is accidental.
BANK_NAME = "Dunebridge Bank"
BANK_NAME_AR = "بنك دونبريدج"
BANK_CODE = "DB"

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("DD_DATA_DIR", REPO_ROOT / "data"))

REFERENCE_DIR = REPO_ROOT / "data" / "reference"   # committed: holidays, FX, rule table
BANK_CORPUS_DIR = REPO_ROOT / "data" / "corpus" / "bank"  # committed: fictional bank policy
RAW_DIR = DATA_DIR / "raw"            # downloaded public rule books (not committed)
INDEX_DIR = DATA_DIR / "index"        # clause store + vector store (not committed)
GENERATED_DIR = DATA_DIR / "generated"  # synthetic bank db + labels (not committed)

DEFAULT_DB = GENERATED_DIR / "bank.db"
DEFAULT_LABELS = GENERATED_DIR / "labels.jsonl"

# The synthetic world's "today". Fixed so every deadline in the labels is stable.
SIM_TODAY = "2026-12-01"


def load_env_file(*paths: Path) -> list[str]:
    """Read KEY=VALUE lines from a .env file (the first one found) into the environment.

    Keys already set in the environment win. Blank lines and lines starting with # are skipped, and quotes around
    a value are removed. Returns the names that were set, never their values. The .env file is git-ignored, so an
    API key put there stays on this computer.
    """
    if not paths:
        try:
            paths = (REPO_ROOT / ".env", Path.cwd() / ".env")
        except OSError:          # the current folder was removed
            paths = (REPO_ROOT / ".env",)
    for path in paths:
        if not path.is_file():
            continue
        names = []
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip().removeprefix("export ").strip()
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                v = v[1:-1]
            if k and k not in os.environ:
                os.environ[k] = v
                names.append(k)
        return names
    return []
