"""Daily ingestion job: fetch the newest prices, rebuild, and record the run. Safe to run twice.

    python pipeline/ingest_daily.py            # the newest days of all four crops (pipeline/newest.py)
    python pipeline/ingest_daily.py --dry-run  # only check configuration and record the run status

Idempotent: a market-day already held is replaced by the newer download, and the database is rebuilt deterministically
from raw files, so a repeated run produces the same tables.

Circuit breaker: if the feed left more than a quarter of the crop-and-state questions unanswered, the rebuild is skipped
and the last good snapshot keeps being served; the run is recorded as FAILED with the error counts. Fewer gaps are
recorded and caught up by the next run.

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
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import fetch  # noqa: E402
from config import SQLITE_PATH  # noqa: E402
from db import init_sqlite  # noqa: E402

FAILURE_LIMIT = 0.25
LAST_RUN = ROOT / "artifacts" / "last_ingest.json"  # what the newest run fetched (not in git)


def record(source: str, rows: int, status: str, notes: dict[str, object], db_path: Path = SQLITE_PATH) -> None:
    init_sqlite(db_path)
    now = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO ingestion_runs (source, as_of, rows_loaded, status, notes, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (source, dt.date.today().isoformat(), rows, status, json.dumps(notes, sort_keys=True), now),
        )


def breaker_open(fetched: dict[str, dict[str, Any]]) -> bool:
    asked = sum(c["asked"] for c in fetched.values())
    return asked == 0 or sum(len(c["failed"]) for c in fetched.values()) / asked > FAILURE_LIMIT


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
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

    import newest
    import refresh

    fetched = newest.fetch_all()
    stats = dict(fetch.stats)
    LAST_RUN.write_text(json.dumps({"calls": stats, "crops": fetched}, indent=1), encoding="utf-8", newline="\n")
    if breaker_open(fetched):
        record("data.gov.in", stats.get("rows", 0), "FAILED", {"stats": stats, "errors": fetch.errors, "action": "kept last snapshot"})
        print(f"FAILED: too many API errors {stats} {fetch.errors}; last snapshot kept", flush=True)
        return 1
    import ingest_kaggle_verified as panels

    merged = {c: panels.merge_recent_days(c, newest.OUT / f"{c}.jsonl") for c in ("tomato", "potato", "carrot")}
    print("crop panels:", merged, flush=True)
    refresh.main(["--no-tests", "--fresh"])
    record("data.gov.in", stats.get("rows", 0), "OK", {"stats": stats, "crop_panels": merged})
    print("ingest ok", stats, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
