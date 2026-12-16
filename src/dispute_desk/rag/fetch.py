"""Download the public rule books into data/raw/."""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

from ..config import RAW_DIR
from .sources import PUBLIC_SOURCES, Source

UA = "Mozilla/5.0 (X11; Linux x86_64) dispute-desk-student-project/0.1"


def raw_path(src: Source) -> Path:
    return RAW_DIR / f"{src.source_id}.{ 'pdf' if src.kind == 'pdf' else 'html'}"


def fetch_one(src: Source, force: bool = False, timeout: int = 120) -> tuple[bool, str]:
    dest = raw_path(src)
    if dest.exists() and dest.stat().st_size > 0 and not force:
        return True, f"already have {dest.name}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    errors = []
    for url in src.urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
            if src.kind == "pdf" and not body.startswith(b"%PDF"):
                errors.append(f"{url}: not a PDF (site may need a browser)")
                continue
            dest.write_bytes(body)
            return True, f"saved {dest.name} ({len(body) // 1024} KB) from {url}"
        except Exception as e:  # network errors differ by platform
            errors.append(f"{url}: {e}")
    hint = (f"Download it in your browser from {src.urls[0]} and save it as {dest}"
            if src.urls else "no URL configured")
    return False, "; ".join(errors) + f". {hint}"


def fetch_all(force: bool = False, only: list[str] | None = None) -> int:
    failures = 0
    for src in PUBLIC_SOURCES:
        if only and src.source_id not in only:
            continue
        ok, msg = fetch_one(src, force=force)
        print(("OK   " if ok else "FAIL ") + f"{src.source_id}: {msg}")
        failures += not ok
    if failures:
        print(f"{failures} source(s) failed; ingestion will skip them.", file=sys.stderr)
    return failures
