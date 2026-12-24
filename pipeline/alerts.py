"""What changed since the last refresh, for people who follow a market: web/public/data/alerts.json.

    look      the AI now says "looks unusual", and did not before
    cleared   it said so before, and now says "looks normal"
    jump      the newest price is 30% or more above or below the report before it (at most a week earlier)
    stopped   no price for over 30 days, so the market left the list

30% because smaller moves are ordinary: on 28,000 to 41,000 pairs of reports per crop, 3% (onion) to 8% (tomato) moved that much.
Each alert stays for 7 days, so a phone that was off for a few days still gets it. look, cleared and stopped need the pages
of the last refresh, which the daily job keeps in kept/pages.tar.gz (pipeline/keep.py). Without them only jumps are found.
"""
from __future__ import annotations

import datetime as dt
import json
import tarfile
from pathlib import Path
from typing import Any

from keep import CROPS, PAGES, ROOT

KEEP_DAYS = 7
JUMP = 0.30
MOST_DAYS_APART = 7


def before(kept: Path) -> dict[str, Any]:
    """The last published pages: {crop: page}, and "alerts" when there were any."""
    if not (kept / "pages.tar.gz").exists():
        return {}
    out: dict[str, Any] = {}
    with tarfile.open(kept / "pages.tar.gz") as tar:
        for key, name in {**CROPS, "alerts": "alerts.json"}.items():
            try:
                file = tar.extractfile(f"{PAGES}/{name}")
            except KeyError:
                continue
            if file:
                out[key] = json.load(file)
    return out


def _alert(m: dict[str, Any], crop: str, kind: str, was: float | None = None) -> dict[str, Any]:
    out = {"market": m["id"], "crop": crop, "kind": kind, "date": m["date"], "price": m["price"]}
    return out | ({"was": was, "change": round((m["price"] / was - 1) * 100, 1)} if was else {})


def find(crop: str, page: dict[str, Any], old: dict[str, Any] | None, series: Any, stopped: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    flags = {m["id"]: m["flag"] for m in old["markets"]} if old else {}
    newest = dt.date.fromisoformat(page["asOf"])
    for m in page["markets"]:
        was = flags.get(m["id"])
        if was and was != "look" and m["flag"] == "look":
            out.append(_alert(m, crop, "look"))
        if was == "look" and m["flag"] == "normal":
            out.append(_alert(m, crop, "cleared"))
        if (newest - dt.date.fromisoformat(m["date"])).days >= KEEP_DAYS:
            continue
        s = series(m["id"])
        if len(s["d"]) > 1 and s["d"][-1] == m["date"]:
            apart = (dt.date.fromisoformat(s["d"][-1]) - dt.date.fromisoformat(s["d"][-2])).days
            if apart <= MOST_DAYS_APART and abs(m["price"] / s["p"][-2] - 1) >= JUMP:
                out.append(_alert(m, crop, "jump", s["p"][-2]))
    out += [_alert(m, crop, "stopped") for m in stopped if m["id"] in flags]
    return out


def still_true(a: dict[str, Any], market: dict[str, Any] | None, series: Any) -> bool:
    """An earlier alert stays only while the pages still say so: verdicts change, markets come back, the feed corrects prices."""
    if a["kind"] == "stopped" or market is None:
        return a["kind"] == "stopped" and market is None
    if a["kind"] != "jump":
        return bool(market["flag"] == ("look" if a["kind"] == "look" else "normal"))
    s = series(a["market"])
    i = s["d"].index(a["date"]) if a["date"] in s["d"] else 0
    return i > 0 and (s["p"][i], s["p"][i - 1]) == (a["price"], a["was"])


def merge(new: list[dict[str, Any]], old: list[dict[str, Any]], today: str, listed: set[str]) -> list[dict[str, Any]]:
    """Newest first. "found" is the day we noticed, which is what the 7 days are counted from."""
    key = lambda a: (a["market"], a["kind"], a["date"])  # noqa: E731
    first = {key(a): a["found"] for a in old}
    oldest = (dt.date.fromisoformat(today) - dt.timedelta(days=KEEP_DAYS)).isoformat()
    kept = {key(a): a for a in old if a["found"] > oldest and a["market"] in listed}
    # A verdict that went back and forth: only its newest word counts.
    said = {a["market"] for a in new if a["kind"] in ("look", "cleared")}
    kept = {k: a for k, a in kept.items() if not (a["kind"] in ("look", "cleared") and a["market"] in said)}
    kept |= {key(a): a | {"found": first.get(key(a), today)} for a in new}
    return sorted((a for a in kept.values() if a["found"] > oldest), key=lambda a: (a["found"], a["date"], a["market"], a["kind"]), reverse=True)


def build(folder: Path, kept: Path, today: str) -> dict[str, Any]:
    read = lambda name: json.loads((folder / name).read_text(encoding="utf-8"))  # noqa: E731
    last = before(kept)
    past = last.get("alerts") or (read("alerts.json") if (folder / "alerts.json").exists() else {"alerts": []})
    line = lambda i: read(f"series/{i}.json")  # noqa: E731
    new: list[dict[str, Any]] = []
    live: dict[str, Any] = {}
    listed: set[str] = set()
    for crop, name in CROPS.items():
        page, gone = read(name), read(f"stopped/{crop}.json")["markets"]
        live |= {m["id"]: m for m in page["markets"]}
        listed |= {m["id"] for m in gone}
        new += find(crop, page, last.get(crop), line, gone)
    old = [a for a in past["alerts"] if still_true(a, live.get(a["market"]), line)]
    return {"made": today, "days": KEEP_DAYS, "jump": round(JUMP * 100), "alerts": merge(new, old, today, listed | set(live))}


def main() -> None:
    folder = ROOT / PAGES
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date().isoformat()
    out = build(folder, ROOT / "kept", today)
    (folder / "alerts.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")
    kinds = [a["kind"] for a in out["alerts"]]
    print(f"alerts: {len(kinds)}", {k: kinds.count(k) for k in sorted(set(kinds))})


if __name__ == "__main__":
    main()
