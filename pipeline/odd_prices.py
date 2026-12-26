"""How far above its usual place may a price be before "Best now" should not rest on it? (web/src/trip.ts, ODD)

For every past report of a wholesale market: how high was it against its neighbours, measured by that market's own last
40 reports, and was that lead mostly gone at the very next report? Reads the pages' own data; about 20 seconds.

  python pipeline/odd_prices.py        # writes artifacts/odd_prices.json
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = ROOT / "web/public/data"
OUT = ROOT / "artifacts/odd_prices.json"
ODD = 1.5
FELL = 0.8  # a fifth or more lower against its neighbours
STEPS = ((2.0, "2 and more"), (1.5, "1.5 to 2"), (1.3, "1.3 to 1.5"), (1.1, "1.1 to 1.3"), (0.0, "under 1.1"))


def cases(prices: list[float | None], nearby: list[float | None]) -> list[tuple[float, bool]]:
    """(times its usual place, fell by a fifth or more at the next report) for every report with enough past."""
    against = [p / n if p and n else None for p, n in zip(prices, nearby, strict=True)]
    found = []
    for t in range(40, len(against) - 1):
        past = [x for x in against[t - 40:t] if x]
        now, then = against[t], against[t + 1]
        if len(past) >= 20 and now and then:
            found.append((now / statistics.median(past), then / now <= FELL))
    return found


def share(rows: list[tuple[float, bool]]) -> dict[str, float | int]:
    return {"cases": len(rows), "fell": round(sum(f for _, f in rows) / max(1, len(rows)), 3)}


def main() -> None:
    rows: list[tuple[float, bool]] = []
    for name in ("index", "crops/tomato", "crops/potato", "crops/carrot"):
        for m in json.loads((PAGES / f"{name}.json").read_text(encoding="utf-8"))["markets"]:
            path = PAGES / "series" / f"{m['id']}.json"
            if m["kind"] == "wholesale" and path.exists():
                s = json.loads(path.read_text(encoding="utf-8"))
                rows += cases(s["p"], s["n"])
    steps, top = {}, float("inf")
    for low, label in STEPS:
        steps[label] = share([r for r in rows if low <= r[0] < top])
        top = low
    result = {"limit": ODD, "odd": share([r for r in rows if r[0] > ODD]), "ordinary": share([r for r in rows if r[0] < 1.1]), "all": len(rows), "steps": steps}
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
