"""Tomato, potato and carrot from the same government feed as onions.

Downloads only. Each crop has its own model (pipeline/train_multicrop.py), trained on its own 2014-2024 history; the onion
model is never reused. The pages are written by pipeline/publish_crops.py.

    python pipeline/crops.py history          # every row the feed holds for the six states (2001 onwards), into data/bulk/<crop>/
    python pipeline/crops.py history --crops onion    # the same for onion (.github/workflows/history.yml runs it on GitHub)
    python pipeline/crops.py fetch --days 5   # the newest days, one state and one day at a time, into data/crops/
    python pipeline/crops.py build            # same as python pipeline/publish_crops.py (needs pipeline/db.py first)
"""
import argparse
import datetime as dt
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import fetch

ROOT = Path(__file__).resolve().parent.parent
CROPS = {"tomato": "Tomato", "potato": "Potato", "carrot": "Carrot"}
# Onion has its own daily updater (update.py), but its whole history is downloaded the same way as the others.
HISTORY = {"onion": "Onion", **CROPS}
RAW = ROOT / "data" / "crops"
OUT = ROOT / "web" / "public" / "data"
lock = threading.Lock()


def fetch_days(days, minutes, crops=tuple(CROPS), states=tuple(fetch.STATES), skip=0, out=None, per_second=1):
    """Download whole days for each crop and state. `out` is a folder for the <crop>.jsonl files (default data/crops)."""
    key = fetch.read_key()
    api = fetch.Api(key, fetch.ROWS_PER_CALL, 15, per_second)
    out = Path(out) if out else RAW
    stop = time.time() + minutes * 60
    today = dt.date.today()
    # Newest first, so that a download cut short still leaves an unbroken run of recent days.
    dates = [today - dt.timedelta(days=i) for i in range(skip, days + 1)]
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(6) as pool:
        for crop in crops:
            commodity = CROPS[crop]
            for spellings in (fetch.STATES[x] for x in states):
                for spelling in spellings:
                    def day_rows(day):
                        if time.time() > stop:
                            return 0
                        text = day.strftime("%d/%m/%Y")
                        total, rows = api.get(0, sort=("Market", "asc"), State=spelling, Arrival_Date=text, Commodity=commodity)
                        if rows is None:
                            return 0
                        more = [api.get(o, sort=("Market", "asc"), State=spelling, Arrival_Date=text, Commodity=commodity)[1] for o in range(len(rows), total, api.page)]
                        found = [r for r in rows + [x for m in more for x in m or []] if r.get("Commodity") == commodity]
                        with lock, open(out / f"{crop}.jsonl", "a", encoding="utf-8") as f:
                            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in found)
                        return len(found)
                    got = list(pool.map(day_rows, dates))
                    print(f"{crop} {spelling}: {sum(got)} rows", flush=True)
    print("done", fetch.stats, fetch.errors, flush=True)


def ask_again(pool, get, keys, got, rounds=3, wait=20):
    """Repeat the calls that got no answer, a few times with a pause: the feed often refuses for some seconds."""
    for _ in range(rounds):
        missing = [i for i, g in enumerate(got) if g is None]
        if not missing:
            break
        time.sleep(wait)
        for i, g in zip(missing, pool.map(get, [keys[i] for i in missing])):
            got[i] = g
    return got


def fetch_history(crops=("carrot",), states=tuple(fetch.STATES), out=None, per_second=2.0, threads=4):
    """A crop's whole market history, one state at a time, complete and without duplicates.

    Pages sorted by date can repeat or skip rows of the day that straddles a page boundary (rows of one day have no
    fixed order). Every other day lies wholly inside one page, so it is complete. Boundary days are thrown away and
    fetched again on their own, one day per call. Writes <out>/<crop>.jsonl and <out>/<crop>_fetch.json (counts).
    """
    api = fetch.Api(fetch.read_key(), fetch.ROWS_PER_CALL, 30, per_second)
    out = Path(out) if out else ROOT / "data" / "bulk"
    report: dict[str, Any] = {}
    with ThreadPoolExecutor(threads) as pool:
        for crop in crops:
            commodity = HISTORY[crop]
            folder = out / crop
            folder.mkdir(parents=True, exist_ok=True)
            tmp = folder / f"{crop}.jsonl.part"
            tmp.unlink(missing_ok=True)
            report[crop] = {}
            for state in states:
                for spelling in fetch.STATES[state]:
                    total, first = api.get(0, sort=("Arrival_Date", "asc"), State=spelling, Commodity=commodity)
                    if total is None:
                        report[crop][spelling] = {"status": "FAILED", "reason": "first page refused"}
                        continue
                    offsets = list(range(len(first), total, api.page))

                    def one_page(offset):
                        return api.get(offset, sort=("Arrival_Date", "asc"), State=spelling, Commodity=commodity)[1]

                    pages = [first, *ask_again(pool, one_page, offsets, list(pool.map(one_page, offsets)))]
                    failed = sum(pg is None for pg in pages)
                    edges = {pg[i]["Arrival_Date"] for pg in pages if pg for i in (0, -1)}
                    kept = [r for pg in pages if pg for r in pg if r["Arrival_Date"] not in edges and r.get("Commodity") == commodity]

                    def one_day(day):
                        n, rows = api.get(0, sort=("Market", "asc"), State=spelling, Arrival_Date=day, Commodity=commodity)
                        if rows is None:
                            return None
                        more = [api.get(o, sort=("Market", "asc"), State=spelling, Arrival_Date=day, Commodity=commodity)[1] for o in range(len(rows), n, api.page)]
                        return None if any(m is None for m in more) else rows + [x for m in more for x in m]

                    days = sorted(edges)
                    redone = ask_again(pool, one_day, days, list(pool.map(one_day, days)))
                    failed += sum(r is None for r in redone)
                    rows = kept + [r for day in redone if day for r in day if r.get("Commodity") == commodity]
                    with open(tmp, "a", encoding="utf-8") as f:
                        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
                    report[crop][spelling] = {"reported_total": total, "rows_saved": len(rows), "pages": len(pages), "boundary_days_refetched": len(edges),
                                              "failed_calls": failed, "status": "COMPLETE" if not failed and len(rows) == total else ("CHECK" if not failed else "PARTIAL")}
                    print(crop, spelling, report[crop][spelling], flush=True)
            tmp.replace(folder / f"{crop}.jsonl")
            (folder / f"{crop}_fetch.json").write_text(json.dumps({"fetched": dt.date.today().isoformat(), "by_state": report[crop]}, indent=1), encoding="utf-8", newline="\n")
    print("done", fetch.stats, fetch.errors, flush=True)
    return report


def build():
    """Rewrite the crop pages from the database with the saved models (same as pipeline/publish_crops.py)."""
    import publish_crops
    publish_crops.main()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["fetch", "history", "build"])
    ap.add_argument("--days", type=int, default=5)
    ap.add_argument("--minutes", type=float, default=14)
    ap.add_argument("--crops", default=",".join(CROPS))
    ap.add_argument("--skip", type=int, default=0, help="start this many days before today")
    ap.add_argument("--states", default=",".join(fetch.STATES))
    ap.add_argument("--out", default=None, help="folder for <crop>.jsonl (default data/crops); history backfills go to data/bulk/<crop>")
    ap.add_argument("--per-second", type=float, default=1.0, help="feed calls per second")
    a = ap.parse_args()
    if a.what == "history":
        fetch_history(a.crops.split(","), a.states.split(","), a.out, a.per_second)
    elif a.what == "fetch":
        fetch_days(a.days, a.minutes, a.crops.split(","), a.states.split(","), a.skip, a.out, a.per_second)
    else:
        build()
