"""Add the newest days of prices, fast. fetch.py downloads whole histories; this asks for one day of one state at a time.

    python pipeline/update.py              # every day after the last one we hold, up to today
    python pipeline/update.py --days 5     # or simply the last 5 days

Then run pipeline/refresh.sh, which tests everything before it publishes.
"""
import argparse
import datetime as dt
import gzip
import csv
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import fetch

PACKED = Path(fetch.ROOT) / "data" / "raw" / "onion.csv.gz"


def last_day():
    with gzip.open(PACKED, "rt", encoding="utf-8") as f:
        return max(dt.datetime.strptime(r["Arrival_Date"], "%d/%m/%Y").date() for r in csv.DictReader(f))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=0, help="look this many days back instead of from the last day we hold")
    args = ap.parse_args()
    key = fetch.read_key()
    api = fetch.Api(key, 10 if key == fetch.SAMPLE_KEY else 1000, 15, 1)
    today = dt.date.today()
    start = today - dt.timedelta(days=args.days) if args.days else last_day() - dt.timedelta(days=1)   # the last day again: late reports arrive
    days = [start + dt.timedelta(days=i) for i in range((today - start).days + 1)]
    print("days:", days[0], "to", days[-1], flush=True)
    with ThreadPoolExecutor(6) as pool:
        for state, spellings in fetch.STATES.items():
            store = fetch.Store(state)
            for spelling in spellings:
                for day in days:
                    text = day.strftime("%d/%m/%Y")
                    total, rows = api.get(0, sort=("Market", "asc"), State=spelling, Arrival_Date=text)
                    if rows is None:
                        print("  failed:", spelling, text, flush=True)
                        continue
                    more = list(pool.map(lambda o: api.get(o, sort=("Market", "asc"), State=spelling, Arrival_Date=text)[1], range(len(rows), total, api.page)))
                    found = rows + [r for m in more for r in m or []]
                    store.rows(found)
                    print(f"  {spelling} {text}: {len(found)} of {total} rows", flush=True)
    print("done", fetch.stats, fetch.errors, flush=True)


if __name__ == "__main__":
    main()
