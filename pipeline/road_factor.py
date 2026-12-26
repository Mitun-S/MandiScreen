"""How much longer is the road than a straight line between our markets? The app only knows where markets are, and a
straight line makes every trip look cheaper than it is (web/src/trip.ts, ROAD).

Road distances come from OpenStreetMap through a public OSRM server: one request every few seconds, public market
places only, and it stops at the first refusal. Run it by hand when many markets are added. tests/trip.test.mjs checks
that the app uses the number written here.

  python pipeline/road_factor.py        # about two minutes; writes artifacts/road_factor.json
"""
from __future__ import annotations

import json
import math
import random
import statistics
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = ROOT / "web/public/data"
OUT = ROOT / "artifacts/road_factor.json"
OSRM = "https://routing.openstreetmap.de/routed-car/table/v1/driving/"
REACH = 200
PER_STATE = 3
PAUSE = 5  # seconds before every request


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    la, lb = math.radians(a[0]), math.radians(b[0])
    h = math.sin((lb - la) / 2) ** 2 + math.cos(la) * math.cos(lb) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def main() -> None:
    spots: dict[str, tuple[str, float, float]] = {}
    for name in ("index", "crops/tomato", "crops/potato", "crops/carrot"):
        for m in json.loads((PAGES / f"{name}.json").read_text(encoding="utf-8"))["markets"]:
            if m.get("lat") is not None and m.get("lon") is not None:
                spots[m["place"]] = (m["state"], m["lat"], m["lon"])
    pick = random.Random(42)
    ratios: list[tuple[str, float, float]] = []
    asked = 0
    states = sorted({s for s, _, _ in spots.values()})
    # One start in every state, then a second one, and so on: stopping early still leaves every state measured.
    starts = {s: pick.sample(here := sorted(p for p, x in spots.items() if x[0] == s), min(PER_STATE, len(here))) for s in states}
    for state, a in ((s, starts[s][i]) for i in range(PER_STATE) for s in states if i < len(starts[s])):
        start = spots[a][1:]
        near = sorted(p for p, s in spots.items() if p != a and 10 <= km(start, s[1:]) <= REACH)
        near = pick.sample(near, min(60, len(near)))
        if not near:
            continue
        where = ";".join(f"{lon:.4f},{lat:.4f}" for lat, lon in [start, *(spots[p][1:] for p in near)])
        ask = urllib.request.Request(f"{OSRM}{where}?sources=0&annotations=distance", headers={"User-Agent": "road-factor-check/1.0"})
        time.sleep(PAUSE)
        asked += 1
        try:
            with urllib.request.urlopen(ask, timeout=30) as r:
                row = json.load(r)["distances"][0][1:]
        except (OSError, KeyError, ValueError) as error:
            print(f"stopped after {asked} requests: {error}")  # A free server that says no is not asked again.
            break
        for p, metres in zip(near, row, strict=True):
            if metres:
                d = km(start, spots[p][1:])
                ratios.append((state, d, metres / 1000 / d))
        print(f"{asked} {state}: {len(ratios)} pairs", flush=True)
    if len(ratios) < 500:
        raise SystemExit(f"only {len(ratios)} pairs: nothing written")
    every = [r for _, _, r in ratios]
    cut = statistics.quantiles(every, n=20)
    result = {
        "source": "OpenStreetMap roads through routing.openstreetmap.de", "date": time.strftime("%Y-%m-%d"), "requests": asked, "pairs": len(every),
        "median": round(statistics.median(every), 3), "p5": round(cut[0], 3), "p95": round(cut[-1], 3),
        "byState": {s: round(statistics.median([r for x, _, r in ratios if x == s]), 3) for s in sorted({s for s, _, _ in ratios})},
        "byKm": {f"{lo}-{hi}": round(statistics.median([r for _, d, r in ratios if lo <= d < hi]), 3) for lo, hi in ((10, 50), (50, 100), (100, 201))},
    }
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
