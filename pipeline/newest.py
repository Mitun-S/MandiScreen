"""Fetch the newest days of all four crops, without gaps.

For every crop and state it asks the feed for reports sorted newest first, until they reach back to `LOOK_BACK` days ago,
or to the last day held for that crop and state when that is older. So a state the feed refused yesterday, or a week
without a run, is caught up by the next run, and prices that markets send late are picked up too.

Rows of one day have no fixed order, so a day that is split over two pages can repeat or miss rows. Such days are asked
for again on their own (the same rule as crops.fetch_history).

Writes data/pages/<crop>.jsonl (not in git), and returns what each crop and state gave.
"""
from __future__ import annotations

import datetime as dt
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import crops
import fetch
import names as N
import pandas as pd
from config import PARQUET_DIR

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "pages"
LOOK_BACK = 10
OLDEST = 400           # never reach further back than this: a silent state must not trigger a full download
NEWEST_FIRST = ("Arrival_Date", "desc")


def today() -> dt.date:
    return dt.datetime.now(ZoneInfo("Asia/Kolkata")).date()


def day_of(row: dict[str, Any]) -> dt.date:
    return dt.datetime.strptime(row["Arrival_Date"], "%d/%m/%Y").date()


def last_held() -> dict[tuple[str, str], dt.date]:
    """The newest day held, per crop and state code."""
    held: dict[tuple[str, str], dt.date] = {}
    onion = pd.read_csv(ROOT / "data" / "raw" / "onion.csv.gz", usecols=["State", "Arrival_Date"], dtype=str)
    onion["date"] = pd.to_datetime(onion["Arrival_Date"], format="%d/%m/%Y")
    for st, day in onion.groupby(onion["State"].map(N.STATES))["date"].max().items():
        held["onion", str(st)] = day.date()
    for crop in crops.CROPS:
        panel = pd.read_parquet(PARQUET_DIR / f"feed_panel_{crop}.parquet", columns=["state", "date"])
        for st, day in panel.groupby("state")["date"].max().items():
            held[crop, str(st)] = pd.Timestamp(day).date()
    return held


def since(held: dt.date | None, now: dt.date) -> dt.date:
    floor = now - dt.timedelta(days=OLDEST)
    return max(floor, min(now - dt.timedelta(days=LOOK_BACK), held or now - dt.timedelta(days=LOOK_BACK)))


def recent(api: Any, commodity: str, spelling: str, start: dt.date, now: dt.date) -> list[dict[str, Any]] | None:
    """Every report of one crop and state from `start` to `now`, or None when the feed did not answer."""
    pages: list[list[dict[str, Any]]] = []
    offset = 0
    while True:
        total, rows = api.get(offset, sort=NEWEST_FIRST, State=spelling, Commodity=commodity)
        if rows is None:
            return None
        pages.append(rows)
        offset += len(rows)
        if not rows or offset >= total or day_of(rows[-1]) < start:
            break
    # A day at the edge between two pages may be incomplete; the end of the last page only matters when it is inside the period.
    split = {day_of(r) for a, b in zip(pages, pages[1:]) if a and b for r in (a[-1], b[0])}
    if pages[-1] and offset < total:
        split.add(day_of(pages[-1][-1]))
    split = {d for d in split if start <= d <= now}
    kept = [r for p in pages for r in p if start <= day_of(r) <= now and day_of(r) not in split]  # a date after today is a typing error
    for day in sorted(split):
        got = 0
        while True:
            total, rows = api.get(got, sort=("Market", "asc"), State=spelling, Commodity=commodity, Arrival_Date=day.strftime("%d/%m/%Y"))
            if rows is None:
                return None
            kept += rows
            got += len(rows)
            if not rows or got >= total:
                break
    return [r for r in kept if r.get("Commodity") == commodity]


def fetch_all(per_second: float = 1.5, threads: int = 4) -> dict[str, dict[str, Any]]:
    now, held = today(), last_held()
    api = fetch.Api(fetch.read_key(), fetch.ROWS_PER_CALL, 30, per_second)
    jobs = [(crop, name, spelling, since(held.get((crop, N.STATES[name])), now))
            for crop in crops.HISTORY for name, spellings in fetch.STATES.items() for spelling in spellings]

    def one(job: tuple[str, str, str, dt.date]) -> list[dict[str, Any]] | None:
        crop, _, spelling, start = job
        return recent(api, crops.HISTORY[crop], spelling, start, now)

    with ThreadPoolExecutor(threads) as pool:
        got = crops.ask_again(pool, one, jobs, list(pool.map(one, jobs)), rounds=2, wait=30)
    OUT.mkdir(parents=True, exist_ok=True)
    report: dict[str, dict[str, Any]] = {}
    for crop in crops.HISTORY:
        mine = [(job, rows) for job, rows in zip(jobs, got) if job[0] == crop]
        rows = [r for _, part in mine for r in part or []]
        (OUT / f"{crop}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8", newline="\n")
        fetch.stats["rows"] += len(rows)
        report[crop] = {"rows": len(rows), "newest": str(max(map(day_of, rows))) if rows else None, "asked": len(mine),
                        "failed": [job[2] for job, part in mine if part is None]}
        print(f"{crop}: {report[crop]}", flush=True)
    return report
