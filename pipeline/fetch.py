"""Download real daily onion prices for Maharashtra and the five southern states from data.gov.in.

Source: "Variety-wise Daily Market Prices Data of Commodity", Ministry of
Agriculture and Farmers Welfare (Government Open Data License - India).

Safe to stop and restart: every page is saved as it arrives and never fetched twice.

    python pipeline/fetch.py --states "Tamil Nadu,Kerala" --since 2025-12-13 --minutes 60
"""
import argparse
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "pages"
URL = "https://api.data.gov.in/resource/35985678-0d79-46b4-9ed6-6f13308a1d24"
ROWS_PER_CALL = 1000


class MissingKeyError(RuntimeError):
    """Raised when no personal DATA_GOV_KEY is configured. There is no silent fallback to a shared key."""
# Kerala was renamed Keralam in the feed during 2026, so one state can have several spellings.
STATES = {
    "Tamil Nadu": ["Tamil Nadu"], "Kerala": ["Keralam", "Kerala"], "Karnataka": ["Karnataka"],
    "Telangana": ["Telangana"], "Andhra Pradesh": ["Andhra Pradesh"], "Maharashtra": ["Maharashtra"],
}
# Mandis were renamed too, so names are collected from days in each naming period.
NAME_DAYS = ["12/12/2026", "10/12/2026", "15/10/2026", "10/08/2026", "10/06/2026", "20/03/2026", "20/01/2026", "10/12/2025"]

lock = threading.Lock()
stats = {"ok": 0, "failed": 0, "rows": 0}
errors: dict[str, Any] = {}


def read_key():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "DATA_GOV_KEY" and value.strip().strip("\"'"):
                return value.strip().strip("\"'")
    key = os.environ.get("DATA_GOV_KEY", "").strip()
    if not key:
        raise MissingKeyError("DATA_GOV_KEY is not set. Get a free key at https://data.gov.in (My Account > API key) and put it in .env.")
    return key


def iso(text):
    return datetime.strptime(text, "%d/%m/%Y").date().isoformat()


class Pace:
    """One shared speed limit for all threads. Slows down when the API says "too many requests", then recovers slowly."""

    def __init__(self, per_second):
        self.gap = self.base = 1 / per_second
        self.next = 0.0

    def wait(self):
        with lock:
            now = time.time()
            turn = max(now, self.next)
            self.next = turn + self.gap
        time.sleep(max(0, turn - now))

    def worked(self):
        with lock:
            self.gap = max(self.gap * 0.93, self.base)

    def refused(self):
        with lock:
            self.gap = min(self.gap * 1.2, 4)
            self.next = max(self.next, time.time() + self.gap)


class Api:
    def __init__(self, key, page, timeout, per_second):
        self.key, self.page, self.timeout = key, page, timeout
        self.pace = Pace(per_second)

    def get(self, offset=0, tries=8, sort=("Arrival_Date", "desc"), **filters):
        params = {"api-key": self.key, "format": "json", "limit": self.page, "offset": offset,
                  "filters[Commodity]": "Onion", f"sort[{sort[0]}]": sort[1]}
        params.update({f"filters[{k}]": v for k, v in filters.items()})
        for _ in range(tries):
            self.pace.wait()
            try:
                reply = requests.get(URL, params=params, timeout=self.timeout, headers={"User-Agent": "price-data-fetch/1.0"})
                if reply.status_code == 429:
                    raise ValueError("429 too many requests")
                reply.raise_for_status()
                body = reply.json()
                # The API can answer "200 OK" with an error message and no records. That is a failure, not an empty page.
                if not isinstance(body.get("records"), list) or body.get("total") is None:
                    raise ValueError(str(body.get("error") or body.get("message") or "no records field")[:80])
                self.pace.worked()
                with lock:
                    stats["ok"] += 1
                return int(body["total"]), body["records"]
            except (requests.RequestException, ValueError) as problem:
                self.pace.refused()
                with lock:
                    stats["failed"] += 1
                    why = type(problem).__name__ if isinstance(problem, requests.RequestException) else str(problem)
                    errors[why] = errors.get(why, 0) + 1
        return None, None


class Store:
    """Saved pages for one state."""

    def __init__(self, state):
        self.dir = RAW / re.sub(r"\W+", "-", state.lower())
        self.dir.mkdir(parents=True, exist_ok=True)
        self.done: dict[str, Any] = {}
        for p in self.lines("pages.jsonl"):
            self.done.setdefault(p["q"], []).append(p)

    def lines(self, name):
        path = self.dir / name
        return [json.loads(x) for x in open(path, encoding="utf-8")] if path.exists() else []

    def rows(self, rows):
        with lock:
            stats["rows"] += len(rows)
            with open(self.dir / "rows.jsonl", "a", encoding="utf-8") as f:
                f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)

    def page(self, name, offset, rows, size):
        self.rows(rows)
        entry = {"q": name, "offset": offset, "n": len(rows), "size": size, "last": iso(rows[-1]["Arrival_Date"]) if rows else None}
        with lock:
            self.done.setdefault(name, []).append(entry)
            with open(self.dir / "pages.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def market_names(api, pool, state, store):
    """Every market name the state used, from several days. Sorted by market, because pages sorted by date repeat and skip rows."""
    cache = store.dir / "names.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    names: dict[str, Any] = {}
    problems = 0
    for spelling in STATES[state]:
        for day in NAME_DAYS:
            total, rows = api.get(0, sort=("Market", "asc"), State=spelling, Arrival_Date=day)
            if rows is None:
                problems += 1
                continue
            jobs = list(range(len(rows), total, api.page)) if rows else []
            more = list(pool.map(lambda o: api.get(o, sort=("Market", "asc"), State=spelling, Arrival_Date=day)[1], jobs))
            problems += sum(m is None for m in more)
            found = rows + [r for m in more for r in m or []]
            store.rows(found)
            for r in found:
                names.setdefault(r["Market"], {"state": spelling, "days": []})["days"].append(iso(day))
            print(f"{spelling} {day}: {total} rows, {len({r['Market'] for r in found})} markets", flush=True)
    if not problems:
        cache.write_text(json.dumps(names, ensure_ascii=False, indent=1), encoding="utf-8")
    return names


def plain(name):
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"\bAPMC\b", " ", name, flags=re.I).lower()).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--states", default="Tamil Nadu,Karnataka,Telangana,Andhra Pradesh,Kerala,Maharashtra")
    ap.add_argument("--since", default="2025-12-13")
    ap.add_argument("--minutes", type=float, default=60)
    ap.add_argument("--threads", type=int, default=6)
    ap.add_argument("--timeout", type=float, default=15, help="the API holds a refused call for 10 seconds, so keep this above 10")
    ap.add_argument("--per-second", type=float, default=1)
    ap.add_argument("--page", type=int, default=0, help="rows per call; 0 = 1000")
    ap.add_argument("--names-only", action="store_true")
    args = ap.parse_args()

    key = read_key()
    api = Api(key, args.page or ROWS_PER_CALL, args.timeout, args.per_second)
    print("rows per call:", api.page, flush=True)
    stop_at = time.time() + args.minutes * 60
    finished = threading.Event()

    def report():
        started = time.time()
        while not finished.wait(30):
            print(f"{int(time.time() - started)}s {stats} {errors} gap {api.pace.gap:.2f}s", flush=True)

    threading.Thread(target=report, daemon=True).start()
    with ThreadPoolExecutor(args.threads) as pool:
        for state in [s.strip() for s in args.states.split(",")]:
            store = Store(state)
            names = market_names(api, pool, state, store)
            # Markets seen on the most days first, with all names of one market together, so full histories arrive early.
            seen: dict[str, set[str]] = {}
            for n, info in names.items():
                seen.setdefault(plain(n), set()).update(info["days"])
            order = sorted(names, key=lambda n: (-len(seen[plain(n)]), plain(n), n))
            print(f"{state}: {len(names)} names, {len(seen)} markets", flush=True)
            if args.names_only:
                continue

            def history(name):
                pages = store.done.get(name, [])
                offset = max((p["offset"] + p["n"] for p in pages), default=0)
                last = min((p["last"] for p in pages if p["last"]), default="9999")
                # A page with fewer rows than we asked for was the last one.
                ended = any(p["n"] % p["size"] or not p["n"] for p in pages)
                while not ended and last >= args.since and time.time() < stop_at:
                    _, rows = api.get(offset, Market=name, State=names[name]["state"])
                    if rows is None:
                        return
                    store.page(name, offset, rows, api.page)
                    if len(rows) < api.page:
                        return
                    offset += len(rows)
                    last = iso(rows[-1]["Arrival_Date"])

            list(pool.map(history, order))
            print(f"{state} finished", flush=True)
    finished.set()
    print("done", stats, errors, flush=True)


if __name__ == "__main__":
    main()
