"""Download real daily onion prices for Maharashtra mandis from data.gov.in.

Source: "Variety-wise Daily Market Prices Data of Commodity", Ministry of
Agriculture and Farmers Welfare (Government Open Data License - India).

Safe to stop and restart: every page is saved as it arrives and never fetched twice.

    python pipeline/fetch.py --since 2025-12-13 --minutes 40
"""
import argparse
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
URL = "https://api.data.gov.in/resource/35985678-0d79-46b4-9ed6-6f13308a1d24"
# data.gov.in publishes this shared sample key in its own API docs. It returns 10 rows per call.
SAMPLE_KEY = "579b464db66ec23bdd000001cdd3946e44ce4aad7209ff7b23ac571b"
STATE = "Maharashtra"
# Mandis were renamed twice, so names are collected from one day in each naming era.
NAME_DAYS = ["10/12/2026", "01/12/2026", "10/06/2026", "20/01/2026"]

lock = threading.Lock()
stats = {"ok": 0, "failed": 0, "rows": 0}
errors = {}


def read_key():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "DATA_GOV_KEY" and value.strip():
                return value.strip()
    return os.environ.get("DATA_GOV_KEY") or SAMPLE_KEY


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

    def get(self, offset=0, tries=8, **filters):
        params = {"api-key": self.key, "format": "json", "limit": self.page, "offset": offset,
                  "filters[Commodity]": "Onion", "sort[Arrival_Date]": "desc"}
        params.update({f"filters[{k}]": v for k, v in filters.items()})
        for attempt in range(tries):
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


def save(name, offset, rows, size):
    with lock:
        stats["rows"] += len(rows)
        with open(RAW / "onion.jsonl", "a", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps({**row, "_q": name}, ensure_ascii=False) + "\n")
        with open(RAW / "pages.jsonl", "a", encoding="utf-8") as f:
            last = iso(rows[-1]["Arrival_Date"]) if rows else None
            f.write(json.dumps({"q": name, "offset": offset, "n": len(rows), "size": size, "last": last}, ensure_ascii=False) + "\n")


def market_names(api, pool):
    cache = RAW / "names.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    names = {}

    def page(job):
        day, offset = job
        _, rows = api.get(offset, State=STATE, Arrival_Date=day)
        return [r["Market"] for r in rows or []]

    for day in NAME_DAYS:
        total, rows = api.get(0, State=STATE, Arrival_Date=day)
        found = [r["Market"] for r in rows or []]
        jobs = [(day, o) for o in range(api.page, total or 0, api.page)]
        for extra in pool.map(page, jobs):
            found += extra
        for n in found:
            names[n] = names.get(n, 0) + 1
        print(f"{day}: {total} records, {len(set(found))} names", flush=True)
    cache.write_text(json.dumps(names, ensure_ascii=False, indent=1), encoding="utf-8")
    return names


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="2025-12-13")
    ap.add_argument("--minutes", type=float, default=40)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--timeout", type=float, default=15, help="the API holds a refused call for 10 seconds, so keep this above 10")
    ap.add_argument("--per-second", type=float, default=0.8)
    ap.add_argument("--page", type=int, default=0, help="rows per call; 0 = 10 for the sample key, 1000 otherwise")
    args = ap.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)
    key = read_key()
    api = Api(key, args.page or (10 if key == SAMPLE_KEY else 1000), args.timeout, args.per_second)
    stop_at = time.time() + args.minutes * 60

    done = {}
    if (RAW / "pages.jsonl").exists():
        for line in open(RAW / "pages.jsonl", encoding="utf-8"):
            p = json.loads(line)
            done.setdefault(p["q"], []).append(p)

    with ThreadPoolExecutor(args.threads) as pool:
        names = market_names(api, pool)
        tried_file = RAW / "not_found.json"
        tried = set(json.loads(tried_file.read_text(encoding="utf-8"))) if tried_file.exists() else set()
        guesses = other_spellings(names) - tried
        names = [*names, *sorted(guesses)]

        def first(name):
            if name in done or time.time() > stop_at:
                return
            _, rows = api.get(0, Market=name, State=STATE)
            if rows == []:
                tried.add(name)
            if rows:
                save(name, 0, rows, api.page)
                done[name] = [{"q": name, "offset": 0, "n": len(rows), "size": api.page, "last": iso(rows[-1]["Arrival_Date"])}]

        list(pool.map(first, names))
        tried_file.write_text(json.dumps(sorted(tried), ensure_ascii=False, indent=1), encoding="utf-8")
        print("other spellings found:", sorted(n for n in guesses if n in done), flush=True)
        order = best_first(names)
        print("order:", ", ".join(order[:12]), "...", flush=True)

        def rest(name):
            pages = done.get(name, [])
            offset = max((p["offset"] + p["n"] for p in pages), default=0)
            last = min((p["last"] for p in pages if p["last"]), default="9999")
            # A page with fewer rows than we asked for was the last one.
            ended = any(p["n"] % p.get("size", 10) for p in pages)
            while not ended and last >= args.since and time.time() < stop_at:
                _, rows = api.get(offset, Market=name, State=STATE)
                if rows is None:
                    break
                save(name, offset, rows, api.page)
                if len(rows) < api.page:
                    break
                offset += len(rows)
                last = iso(rows[-1]["Arrival_Date"])

        started = time.time()

        def report():
            while time.time() < stop_at and not finished.is_set():
                finished.wait(30)
                print(f"{int(time.time() - started)}s {stats} {errors} gap {api.pace.gap:.2f}s", flush=True)

        finished = threading.Event()
        threading.Thread(target=report, daemon=True).start()
        list(pool.map(rest, order))
        finished.set()
    print("done", stats, flush=True)


def other_spellings(names):
    """The day listings can miss names, so also try each mandi's spelling from the other naming periods."""
    have = {}
    for n in names:
        have.setdefault(plain(n), []).append(n)
    guesses = set()
    for spelled in have.values():
        base = " ".join(w for w in spelled[0].split() if w.upper() != "APMC")
        if not any(n.rstrip().upper().endswith(" APMC") for n in spelled):
            guesses.add(f"{base} APMC")
        if all(n.rstrip().upper().endswith(" APMC") for n in spelled):
            guesses |= {f"APMC {base} ", f"APMC {base}", f"{base} "}
    return guesses


def best_first(names):
    """Mandis with the fullest daily records first, so the limited calls buy the most usable days.

    Uses only the first page already saved for each name: how many different days its 10 rows cover, and how recent they are.
    """
    dates = {}
    saved = RAW / "onion.jsonl"
    if saved.exists():  # a first run has nothing saved yet
        for line in open(saved, encoding="utf-8"):
            row = json.loads(line)
            dates.setdefault(row["_q"], []).append(iso(row["Arrival_Date"]))
    value, eras = {}, {}
    for name in names:
        ten = sorted(dates.get(name, []), reverse=True)[:10]
        if not ten:
            continue
        span = (datetime.fromisoformat(ten[0]) - datetime.fromisoformat(ten[-1])).days + 1
        days = len(set(ten))
        key = plain(name)
        eras[key] = eras.get(key, 0) + 1
        # days seen per week, times days gained per row downloaded
        value[key] = max(value.get(key, 0), days / max(span, 7) * days / 10)
    return sorted(names, key=lambda n: (-(eras.get(plain(n), 0) > 1), -value.get(plain(n), 0), plain(n), n))


def plain(name):
    words = [w for w in name.replace("\xa0", " ").split() if w.upper() != "APMC"]
    return " ".join(words).lower()


if __name__ == "__main__":
    main()
