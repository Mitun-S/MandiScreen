"""Rain at every market over the last weeks, from Open-Meteo (CC BY 4.0). Heavy rain is an innocent reason for a low price: wet onions rot."""
import json
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "clean" / "rain.json"
URL = "https://api.open-meteo.com/v1/forecast"


def main():
    places = json.loads((ROOT / "data/clean/places.json").read_text(encoding="utf-8"))
    spots = sorted({(round(p["lat"], 2), round(p["lon"], 2)) for p in places.values() if p})
    rain = {}
    for i in range(0, len(spots), 60):
        part = spots[i:i + 60]
        for _ in range(4):
            try:
                ask: dict[str, str | int] = {"latitude": ",".join(str(a) for a, _ in part), "longitude": ",".join(str(b) for _, b in part),
                                             "daily": "precipitation_sum", "past_days": 31, "forecast_days": 1, "timezone": "Asia/Kolkata"}
                reply = requests.get(URL, timeout=40, params=ask)
                body = reply.json()
                body = body if isinstance(body, list) else [body]
                assert len(body) == len(part)
                break
            except (requests.RequestException, ValueError, AssertionError):
                continue
        else:
            print(f"no answer for {len(part)} places; their earlier rain stays", flush=True)  # rain only explains a price
            continue
        for (a, b), r in zip(part, body):
            rain[f"{a},{b}"] = {d: round(mm or 0, 1) for d, mm in zip(r["daily"]["time"], r["daily"]["precipitation_sum"])}
    # Days older than the service's window are kept from earlier runs, so a price from two months ago still has its rain.
    held = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    rain = {spot: dict(sorted({**held.get(spot, {}), **rain.get(spot, {})}.items())) for spot in (f"{a},{b}" for a, b in spots) if spot in held or spot in rain}
    OUT.write_text(json.dumps(rain), encoding="utf-8")
    total = {k: sum(list(v.values())[-15:]) for k, v in rain.items()}
    print(len(spots), "places; wettest over 15 days:", sorted(total.items(), key=lambda kv: -kv[1])[:4])


if __name__ == "__main__":
    main()
