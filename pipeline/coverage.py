"""What we have for each crop in each state, and why a market gets no verdict. Counted from the published pages, so it cannot disagree with them.

    python pipeline/coverage.py

Writes web/public/data/coverage.json, 4 crops x 6 states:
  live       markets with a price in the last 30 days      fresh     of those, with a price in the last 7 days
  judged     live markets with a verdict                   notYet    the rest, by reason:
      days     not enough days of prices of its own yet      alone   too few nearby markets report on the same days
      rare     it reports too rarely                         middle  it sends the middle of a wide range, not the most common price
  stopped    markets with no price for over 30 days (data/stopped/<crop>.json)
  newest     the newest price from that state, live or stopped
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web" / "public" / "data"
CROPS = ("onion", "tomato", "potato", "carrot")
STATES = ("TN", "KL", "KA", "AP", "TS", "MH")
FRESH_DAYS = 7


def page_path(crop: str, web: Path = WEB) -> Path:
    return web / ("index.json" if crop == "onion" else f"crops/{crop}.json")


def load_page(crop: str, web: Path = WEB) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    page = json.loads(page_path(crop, web).read_text(encoding="utf-8"))
    return page, json.loads((web / "stopped" / f"{crop}.json").read_text(encoding="utf-8"))["markets"]


def cells(web: Path = WEB) -> list[dict[str, Any]]:
    out = []
    for crop in CROPS:
        page, stopped = load_page(crop, web)
        for st in STATES:
            live = [m for m in page["markets"] if m["state"] == st]
            gone = [m for m in stopped if m["state"] == st]
            weak = [m for m in live if m["flag"] == "weak"]
            dates = [m["date"] for m in live + gone]
            out.append({"crop": crop, "state": st, "live": len(live), "fresh": sum(m["daysOld"] <= FRESH_DAYS for m in live), "judged": len(live) - len(weak),
                        "wholesale": sum(m["kind"] == "wholesale" for m in live), "farmers": sum(m["kind"] == "farmers" for m in live),
                        "notYet": dict(sorted(Counter(m["why"][0] for m in weak).items())), "stopped": len(gone), "newest": max(dates) if dates else None})
    return out


def main() -> None:
    table = cells()
    as_of = {crop: load_page(crop)[0]["asOf"] for crop in CROPS}
    (WEB / "coverage.json").write_text(json.dumps({"asOf": as_of, "cells": table}, separators=(",", ":")), encoding="utf-8", newline="\n")
    for c in table:
        print(f"{c['crop']:7}{c['state']}  live {c['live']:4}  judged {c['judged']:4}  not yet {c['notYet']}  stopped {c['stopped']}  newest {c['newest']}")


if __name__ == "__main__":
    main()
