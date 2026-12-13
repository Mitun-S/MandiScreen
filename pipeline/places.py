"""Find every market on the map, so prices can be compared with the markets that are really nearby.

First choice: the positions in data/names/*.json, which were checked by hand against two or three sources (Tamil Nadu's
official register of farmers' markets, Wikipedia, GeoNames). Villages share names, so a map search alone is not enough: it had
put Sattur 420 km away. For the rest: the free Open-Meteo geocoder (GeoNames data). A town counts only if it is in the right
state and within 90 km of its district's main town. Otherwise the district's main town is used, marked as approximate.
"""
import json
import math
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import requests

import names as N

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "clean" / "places.json"
URL = "https://geocoding-api.open-meteo.com/v1/search"
FAR_KM = 90
# Districts whose name is not the name of their main town, or that the map data knows by an older name.
MAIN_TOWN = {
    "Nilgiris": "Udhagamandalam", "Kanniyakumari": "Nagercoil", "Viluppuram": "Villupuram", "Tirupathur": "Tirupathur", "Thoothukudi": "Tuticorin",
    "Idukki": "Thodupuzha", "Kasaragod": "Kasaragod", "Bengaluru Rural": "Doddaballapura", "Bengaluru South": "Ramanagara", "Vijayanagara": "Hospet",
    "Medchal Malkajgiri": "Medchal", "Ranga Reddy": "Shamshabad", "Hanumakonda": "Warangal", "YSR Kadapa": "Kadapa", "Mahbubnagar": "Mahabubnagar",
    "Chhatrapati Sambhajinagar": "Aurangabad", "Dharashiv": "Osmanabad", "Ahilyanagar": "Ahmednagar", "Raigad": "Alibag", "Mumbai": "Navi Mumbai",
    "Belagavi": "Belgaum", "Shivamogga": "Shimoga", "Kalaburagi": "Gulbarga", "Mysuru": "Mysore", "Tumakuru": "Tumkur", "Vijayapura": "Bijapur", "Ballari": "Bellary",
}
# Yards known by a name that is not a town. The right-hand side is the town or suburb they stand in.
YARDS = {
    "mh-mumbai-onion-potato-market": "Vashi", "mh-vashi-new-mumbai": "Vashi", "ts-mahboob-manison": "Malakpet", "ts-hyderabad-f-v": "Batasingaram",
    "kl-broadway": "Ernakulam", "kl-chala": "Thiruvananthapuram", "kl-palayam": "Kozhikode",
}
lock = threading.Lock()


@lru_cache(None)
def search(name, state):
    for _ in range(5):
        try:
            reply = requests.get(URL, params={"name": name, "count": 25, "countryCode": "IN"}, timeout=8)
            return [(r["latitude"], r["longitude"], r.get("population") or 0) for r in reply.json().get("results", []) if r.get("admin1") == N.STATE_NAMES[state]]
        except (requests.RequestException, ValueError):
            continue
    raise TimeoutError(name)


def km(a, b):
    rad = math.pi / 180
    h = math.sin((b[0] - a[0]) * rad / 2) ** 2 + math.cos(a[0] * rad) * math.cos(b[0] * rad) * math.sin((b[1] - a[1]) * rad / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def centre(district, state):
    for name in dict.fromkeys([MAIN_TOWN.get(district, district), district]):
        hits = search(name, state)
        if hits:
            return max(hits, key=lambda h: h[2])
    return None


def locate(place, name, district, state):
    middle = centre(district, state)
    outer = re.sub(r"\(.*?\)", "", name).strip()
    tries = [YARDS.get(place), *re.findall(r"\((.*?)\)", name), outer, re.sub(r"[- ]+(I|II|III)$", "", outer), outer.replace(".", ". ")]
    for town in dict.fromkeys(t for t in tries if t and len(t) > 2):
        near = [h for h in search(town, state) if middle is None or km(h, middle) <= FAR_KM]
        if near:
            best = min(near, key=lambda h: km(h, middle)) if middle else max(near, key=lambda h: h[2])
            return {"lat": round(best[0], 4), "lon": round(best[1], 4), "exact": True}
    return {"lat": round(middle[0], 4), "lon": round(middle[1], 4), "exact": False} if middle else None


def main():
    markets = json.loads((ROOT / "data/clean/markets.json").read_text(encoding="utf-8"))["markets"]
    places = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() and "--fresh" not in sys.argv else {}
    places = {p: v for p, v in places.items() if p in {m["place"] for m in markets.values()}}
    for path in (ROOT / "data/names").glob("*.json"):
        for place, known in json.loads(path.read_text(encoding="utf-8")).items():
            if known.get("at"):
                places[place] = {"lat": known["at"][0], "lon": known["at"][1], "exact": known["source"] != "district town"}
    CACHE.write_text(json.dumps(places, indent=1), encoding="utf-8")
    todo = {m["place"]: m for m in markets.values() if places.get(m["place"]) is None}

    def one(item):
        place, m = item
        try:
            found = locate(place, m["name"], m["district"], m["state"])
        except TimeoutError:
            return  # leave it out, so the next run tries again
        with lock:  # one writer at a time, so no town is lost and the file is never half written
            places[place] = found
            CACHE.write_text(json.dumps(places, indent=1), encoding="utf-8")

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(one, todo.items()))
    by = {}
    for place, p in places.items():
        s = by.setdefault(place[:2].upper(), [0, 0, 0])
        s[0 if p and p["exact"] else 1 if p else 2] += 1
    print("state: [town found, district town used, not found]", by)
    print("not found:", [p for p, v in places.items() if not v])


if __name__ == "__main__":
    main()
