"""Markets that stopped reporting: kept out of the lists, the map and the counts, but still found by search.

A market with no price for more than STOPPED_DAYS days (clean.py) before the crop's newest price goes to its own small file:
  web/public/data/stopped/<crop>.json   {"asOf", "markets": [the last price, where it is, when it stopped]}
The app loads that file only when someone searches for such a market or opens an old link to it, says when it stopped, and shows the
nearest markets that still report. A market that reports again is back in the main list at the next refresh, with no action needed.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from clean import STOPPED_DAYS

FIELDS = ("id", "place", "name", "local", "state", "district", "districtLocal", "kind", "label", "onion", "lat", "lon", "price", "date", "days", "first")


def is_stopped(days_old: int) -> bool:
    return days_old > STOPPED_DAYS


def write(web_data: Path, crop: str, as_of: str, items: list[dict[str, Any]]) -> None:
    out = web_data / "stopped"
    out.mkdir(parents=True, exist_ok=True)
    rows = [{k: m[k] for k in FIELDS if m.get(k) is not None} for m in sorted(items, key=lambda m: m["id"])]
    (out / f"{crop}.json").write_text(json.dumps({"asOf": as_of, "crop": crop, "markets": rows}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
