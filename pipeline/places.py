"""Find each mandi town on the map, so the app can suggest better prices within reach.

Uses the free Open-Meteo geocoder (GeoNames data). A match counts only if it is in the mandi's own district.
If the town is not found, the district's main town is used and marked as approximate.
"""
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "clean" / "places.json"
URL = "https://geocoding-api.open-meteo.com/v1/search"
# Agmarknet spelling -> the spelling GeoNames uses.
DISTRICT = {"nashik": "nashik", "nasik": "nashik", "ahmednagar": "ahilyanagar", "ahilyanagar": "ahilyanagar",
            "chattrapati sambhajinagar": "chhatrapati sambhajinagar", "chhatrapati sambhajinagar": "chhatrapati sambhajinagar",
            "aurangabad": "chhatrapati sambhajinagar", "osmanabad": "dharashiv", "dharashiv(usmanabad)": "dharashiv",
            "amarawati": "amravati", "jalana": "jalna", "raigarh(mh)": "raigad", "vashim": "washim", "beed": "beed"}
MAIN_TOWN = {"chhatrapati sambhajinagar": "Aurangabad", "dharashiv": "Osmanabad", "ahilyanagar": "Ahmednagar",
             "raigad": "Alibag", "mumbai": "Navi Mumbai"}
lock = threading.Lock()


@lru_cache(None)
def search(name):
    for _ in range(4):
        try:
            reply = requests.get(URL, params={"name": name, "count": 20, "countryCode": "IN"}, timeout=6)
            return [r for r in reply.json().get("results", []) if r.get("admin1") == "Maharashtra"]
        except (requests.RequestException, ValueError):
            continue
    raise TimeoutError(name)


def district_key(name):
    key = re.sub(r"\s+", " ", (name or "").lower()).strip()
    return DISTRICT.get(key, key)


def same_district(result, district):
    found = " ".join(str(result.get(k, "")) for k in ("admin2", "admin3")).lower()
    key = district_key(district)
    other = {"chhatrapati sambhajinagar": "aurangabad", "dharashiv": "osmanabad", "ahilyanagar": "ahmednagar", "nashik": "nasik"}.get(key, key)
    return key in found or other in found


def locate(name, district):
    outer = re.sub(r"\(.*?\)", "", name).strip()
    inner = re.findall(r"\((.*?)\)", name)
    for town in [*inner, outer]:
        for r in search(town):
            if same_district(r, district):
                return {"lat": round(r["latitude"], 4), "lon": round(r["longitude"], 4), "exact": True}
    key = district_key(district)
    hits = search(MAIN_TOWN.get(key, key))
    if hits:
        best = max(hits, key=lambda r: r.get("population") or 0)
        return {"lat": round(best["latitude"], 4), "lon": round(best["longitude"], 4), "exact": False}
    return None


def main():
    quality = json.loads((ROOT / "data/clean/quality.json").read_text(encoding="utf-8"))["mandis"]
    places = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}

    def one(item):
        key, q = item
        if places.get(key) is None:
            try:
                place = locate(q["name"], q["district"])
            except TimeoutError:
                return  # leave it out, so the next run tries again
            with lock:  # one writer at a time, so no town is lost and the file is never half written
                places[key] = place
                CACHE.write_text(json.dumps(places, indent=1), encoding="utf-8")

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one, quality.items()))
    exact = sum(bool(p and p["exact"]) for p in places.values())
    print(f"{exact} towns found, {sum(bool(p and not p['exact']) for p in places.values())} use the district town, "
          f"{sum(p is None for p in places.values())} not found")


if __name__ == "__main__":
    main()
