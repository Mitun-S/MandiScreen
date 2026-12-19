"""Download REAL, FREE, NO-KEY historical weather controls (rain + temperature) from Open-Meteo Archive.

Uses a ~11 km grid (0.1° rounded coordinates, mapped back to each market's exact 0.01° key)
so we cut API calls by >50%, save incrementally after every batch, and respect Open-Meteo's
free-tier rate limit politely.

Zero fabrication: strictly fetches ERA5/reanalysis daily observations from Open-Meteo (CC BY 4.0):
  - precipitation_sum (mm)
  - temperature_2m_max (°C)
  - temperature_2m_min (°C)
"""
from __future__ import annotations

import gzip
import json
import sys
import time
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "pipeline") not in sys.path:
    sys.path.insert(0, str(ROOT / "pipeline"))

from config import DATA_DIR

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
START_DATE = "2025-11-01"
END_DATE = "2026-12-16"
BATCH_SIZE = 10
OUT_PATH = DATA_DIR / "clean" / "weather_full.json.gz"


def _save(dates_ref: list[str], coords: dict[str, Any], grid_map: dict[str, str], start_date: str, end_date: str) -> None:
    out_blob = {
        "source": "Open-Meteo Historical Archive (ERA5 reanalysis, CC BY 4.0)",
        "start_date": start_date,
        "end_date": end_date,
        "dates": dates_ref,
        "grid_map": grid_map,
        "coords": coords,
    }
    tmp = OUT_PATH.with_suffix(".tmp.gz")
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(out_blob, f, separators=(",", ":"))
    tmp.replace(OUT_PATH)


def fetch_weather_full(start_date: str = START_DATE, end_date: str = END_DATE, batch_size: int = BATCH_SIZE) -> dict[str, Any]:
    places = json.loads((DATA_DIR / "clean" / "places.json").read_text(encoding="utf-8"))
    # Map every exact 0.01° key -> nearest 0.1° (~11 km) regional weather cell.
    grid_coords: dict[str, tuple[float, float]] = {}
    grid_map: dict[str, str] = {}
    for p in places.values():
        lat, lon = float(p["lat"]), float(p["lon"])
        exact_k = f"{round(lat, 2)},{round(lon, 2)}"
        grid_k = f"{round(lat, 1)},{round(lon, 1)}"
        grid_map[exact_k] = grid_k
        grid_coords.setdefault(grid_k, (round(lat, 1), round(lon, 1)))

    existing: dict[str, Any] = {}
    dates_ref: list[str] = []
    if OUT_PATH.exists():
        with gzip.open(OUT_PATH, "rt", encoding="utf-8") as f:
            blob = json.load(f)
            existing = blob.get("coords", {})
            dates_ref = blob.get("dates", [])

    keys = sorted(grid_coords)
    todo = [k for k in keys if k not in existing]
    print(f"[weather] exact_places={len(grid_map)}, grid_cells={len(keys)}, cached={len(existing)}, todo={len(todo)}", flush=True)

    session = requests.Session()
    session.headers.update({"User-Agent": "MandiScreen-v3-Research/1.0"})

    for i in range(0, len(todo), batch_size):
        chunk = todo[i : i + batch_size]
        lats = ",".join(str(grid_coords[k][0]) for k in chunk)
        lons = ",".join(str(grid_coords[k][1]) for k in chunk)
        ok = False
        for attempt in range(4):
            try:
                resp = session.get(
                    ARCHIVE_URL,
                    params={
                        "latitude": lats,
                        "longitude": lons,
                        "start_date": start_date,
                        "end_date": end_date,
                        "daily": "precipitation_sum,temperature_2m_max,temperature_2m_min",
                        "timezone": "Asia/Kolkata",
                    },
                    timeout=45,
                )
                if resp.status_code == 429:
                    wait = 12 * (attempt + 1)
                    print(f"[weather] 429 rate-limit, backing off {wait}s...", flush=True)
                    time.sleep(wait)
                    continue
                resp.raise_for_status()
                payload = resp.json()
                items = payload if isinstance(payload, list) else [payload]
                for gk, item in zip(chunk, items, strict=False):
                    daily = item.get("daily", {})
                    if not dates_ref and daily.get("time"):
                        dates_ref = daily["time"]
                    existing[gk] = {
                        "rain": [round(float(x), 1) if x is not None else None for x in daily.get("precipitation_sum", [])],
                        "tmax": [round(float(x), 1) if x is not None else None for x in daily.get("temperature_2m_max", [])],
                        "tmin": [round(float(x), 1) if x is not None else None for x in daily.get("temperature_2m_min", [])],
                    }
                ok = True
                break
            except (requests.RequestException, ValueError) as exc:
                print(f"[weather] retry {attempt + 1}: {exc}", flush=True)
                time.sleep(4 * (attempt + 1))
        if ok:
            _save(dates_ref, existing, grid_map, start_date, end_date)
            print(f"[weather] batch {i // batch_size + 1}/{(len(todo) + batch_size - 1) // batch_size}: saved ({len(existing)}/{len(keys)})", flush=True)
        else:
            print(f"[weather] stopping politely at {len(existing)}/{len(keys)} (re-run later to resume)", flush=True)
            break
        time.sleep(2.0)

    size_kb = OUT_PATH.stat().st_size / 1024 if OUT_PATH.exists() else 0.0
    print(f"[weather] done: {len(existing)}/{len(keys)} cells, {len(dates_ref)} days, {size_kb:.1f} KB", flush=True)
    return {"cells": len(existing), "total_cells": len(keys), "days": len(dates_ref), "size_kb": round(size_kb, 1)}


if __name__ == "__main__":
    fetch_weather_full()
