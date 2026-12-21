"""Daily ingestion job: fetch the newest prices, rebuild, and record the run. Safe to run twice.

    python pipeline/ingest_daily.py            # newest onion days + last 3 days of tomato/potato/carrot
    python pipeline/ingest_daily.py --dry-run  # only check configuration and record the run status

Idempotent: raw pages are stored once per (state, day, offset) by fetch.Store, and the database is rebuilt
deterministically from raw files, so a repeated run produces the same tables.

Circuit breaker: if more than half of the API calls fail, the rebuild is skipped and the last good snapshot keeps
being served; the run is recorded as FAILED with the error counts.

Without DATA_GOV_KEY the run is recorded as BLOCKED and exits with code 2 (no silent fallback to a shared key).
Every run writes one row to the SQLite `ingestion_runs` table.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import fetch  # noqa: E402
from config import SQLITE_PATH  # noqa: E402
from db import init_sqlite  # noqa: E402

FAILURE_LIMIT = 0.5


def record(source: str, rows: int, status: str, notes: dict[str, object], db_path: Path = SQLITE_PATH) -> None:
    init_sqlite(db_path)
    now = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO ingestion_runs (source, as_of, rows_loaded, status, notes, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (source, dt.date.today().isoformat(), rows, status, json.dumps(notes, sort_keys=True), now),
        )


def breaker_open(stats: dict[str, int]) -> bool:
    calls = stats.get("ok", 0) + stats.get("failed", 0)
    return calls > 0 and stats.get("failed", 0) / calls > FAILURE_LIMIT


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--crop-days", type=int, default=3)
    ap.add_argument("--minutes", type=float, default=20)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    try:
        fetch.read_key()
    except fetch.MissingKeyError as exc:
        record("data.gov.in", 0, "BLOCKED", {"reason": str(exc)})
        print(f"BLOCKED: {exc}", flush=True)
        return 2
    if args.dry_run:
        record("data.gov.in", 0, "DRY_RUN", {})
        print("configuration ok", flush=True)
        return 0

    import crops
    import refresh
    import update

    update.main([])
    crops.fetch_days(args.crop_days, args.minutes)
    stats = dict(fetch.stats)
    if breaker_open(stats):
        record("data.gov.in", stats.get("rows", 0), "FAILED", {"stats": stats, "errors": fetch.errors, "action": "kept last snapshot"})
        print(f"FAILED: too many API errors {stats}; last snapshot kept", flush=True)
        return 1
    import ingest_kaggle_verified as panels

    merged = {c: panels.merge_recent_days(c) for c in ("tomato", "potato", "carrot")}
    print("crop panels:", merged, flush=True)
    refresh.main(["--no-tests"])
    record("data.gov.in", stats.get("rows", 0), "OK", {"stats": stats, "crop_panels": merged})
    print("ingest ok", stats, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
