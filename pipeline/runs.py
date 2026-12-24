"""Run tracking: one line in artifacts/runs.jsonl for each training, experiment or simulation whose numbers we keep.

    python pipeline/runs.py            # show them

Each line holds when, which code (git), the seed, the libraries, a fingerprint of the prices used, the settings and the
results, so any number in the docs can be traced to what made it. Lines are added and never changed. The daily refresh
keeps its own list in the GitHub Release (kept/refreshes.jsonl, pipeline/keep.py), because it does not commit to git.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib.metadata as md
import json
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "artifacts" / "runs.jsonl"
PRICES = ("data/raw/onion.csv.gz", "data/parquet/feed_panel_tomato.parquet", "data/parquet/feed_panel_potato.parquet", "data/parquet/feed_panel_carrot.parquet")
LIBRARIES = ("lightgbm", "numpy", "pandas", "scikit-learn")


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False).stdout.strip()


def fingerprint(files: tuple[str, ...] = PRICES) -> str:
    h = hashlib.sha256()
    for name in files:
        h.update(name.encode() + hashlib.sha256((ROOT / name).read_bytes()).digest())
    return h.hexdigest()[:16]


def read(file: Path = FILE) -> list[dict[str, Any]]:
    return [json.loads(x) for x in file.read_text(encoding="utf-8").splitlines() if x] if file.exists() else []


def add(kind: str, results: dict[str, Any], settings: dict[str, Any] | None = None, seed: int = 42, file: Path = FILE) -> dict[str, Any] | None:
    """None when the last run of this kind gave the same results with the same settings: running it again is not a new result."""
    settings = settings or {}
    last = next((r for r in reversed(read(file)) if r["kind"] == kind), None)
    if last and last["results"] == results and last["settings"] == settings:
        return None
    line = {"at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "kind": kind, "git": _git("rev-parse", "HEAD"), "changed_since": bool(_git("status", "--porcelain", "--untracked-files=no", "--", "pipeline", "data")),
            "seed": seed, "libraries": {x: md.version(x) for x in LIBRARIES}, "prices": fingerprint(), "settings": settings, "results": results}
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n")
    return line


def main() -> None:
    for r in read():
        print((r["at"] or "before this list")[:16], f"{r['kind']:13}", r.get("git", "")[:8] or "-", json.dumps(r["results"])[:150])


if __name__ == "__main__":
    main()
