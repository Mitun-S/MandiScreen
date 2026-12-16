"""Tomato, potato and carrot from the same government feed as onions.

So far there are only a few days of prices for these crops. They get the price check (today against the nearest markets
of the same kind), where it is better after transport, and the price history. They do NOT get the ring check, the price
board check or "Sell today or wait?": those need months of a crop's own history, and the onion AI must not be reused.

    python pipeline/crops.py fetch --days 5   # the newest days, one state and one day at a time
    python pipeline/crops.py build            # web/public/data/crops/<crop>.json and the price series
"""
import argparse
import datetime as dt
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

import fetch
import names as N
import screen as s

ROOT = Path(__file__).resolve().parent.parent
CROPS = {"tomato": "Tomato", "potato": "Potato", "carrot": "Carrot"}
RAW = ROOT / "data" / "crops"
OUT = ROOT / "web" / "public" / "data"
lock = threading.Lock()


def fetch_days(days, minutes, crops=tuple(CROPS), states=tuple(fetch.STATES)):
    key = fetch.read_key()
    api = fetch.Api(key, 10 if key == fetch.SAMPLE_KEY else 1000, 15, 1)
    stop = time.time() + minutes * 60
    today = dt.date.today()
    dates = [today - dt.timedelta(days=i) for i in range(days, -1, -1)]
    RAW.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(6) as pool:
        for crop in crops:
            commodity = CROPS[crop]
            for spellings in (fetch.STATES[x] for x in states):
                for spelling in spellings:
                    def day_rows(day):
                        if time.time() > stop:
                            return 0
                        text = day.strftime("%d/%m/%Y")
                        total, rows = api.get(0, sort=("Market", "asc"), State=spelling, Arrival_Date=text, Commodity=commodity)
                        if rows is None:
                            return 0
                        more = [api.get(o, sort=("Market", "asc"), State=spelling, Arrival_Date=text, Commodity=commodity)[1] for o in range(len(rows), total, api.page)]
                        found = [r for r in rows + [x for m in more for x in m or []] if r.get("Commodity") == commodity]
                        with lock, open(RAW / f"{crop}.jsonl", "a", encoding="utf-8") as f:
                            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in found)
                        return len(found)
                    got = list(pool.map(day_rows, dates))
                    print(f"{crop} {spelling}: {sum(got)} rows", flush=True)
    print("done", fetch.stats, fetch.errors, flush=True)


def build():
    """One file per crop, shaped like index.json, so the website shows it with the same screens."""
    places = json.loads((ROOT / "data/clean/places.json").read_text(encoding="utf-8"))
    onion = json.loads((ROOT / "data/clean/markets.json").read_text(encoding="utf-8"))["markets"]
    known = {m["place"]: m for m in onion.values()}
    local = {}
    for path in (ROOT / "data/names").glob("*.json"):
        local.update({k: v.get("local") for k, v in json.loads(path.read_text(encoding="utf-8")).items()})
    districts = json.loads((ROOT / "data/districts.json").read_text(encoding="utf-8"))
    (OUT / "crops").mkdir(parents=True, exist_ok=True)
    built = []
    for crop in CROPS:
        path = RAW / f"{crop}.jsonl"
        if not path.exists():
            continue
        lines = []
        for x in open(path, encoding="utf-8"):
            try:
                lines.append(json.loads(x))
            except ValueError:
                continue                          # a line still being written
        raw = pd.DataFrame(lines).drop_duplicates()
        if raw.empty:
            continue
        raw = raw[raw.State.isin(N.STATES)]
        df = pd.DataFrame({"state": raw.State.map(N.STATES), "market": raw.Market, "district": raw.District,
                           "date": pd.to_datetime(raw.Arrival_Date, format="%d/%m/%Y"),
                           "low": pd.to_numeric(raw.Min_Price, errors="coerce"), "high": pd.to_numeric(raw.Max_Price, errors="coerce"),
                           "modal": pd.to_numeric(raw.Modal_Price, errors="coerce")})
        rows, names = len(df), df.market.nunique()
        df["place"] = [f"{st.lower()}-{N.market_key(m, st)}" for m, st in zip(df.market, df.state)]   # same ids as the onion markets
        # Impossible rows: no price, a price outside its own range, or over 5 times away from that state's middle price that day.
        mid = df.groupby(["state", "date"]).modal.transform("median")
        good = (df.modal > 0) & (df.low <= df.modal * 1.001) & (df.modal <= df.high * 1.001) & (df.modal < mid * 5) & (df.modal > mid / 5)
        rejected = int((~good).sum())
        df = df[good]
        # Several varieties on one day: the middle of their prices, as for onions.
        day = df.groupby(["place", "date"]).agg(price=("modal", "median"), low=("low", "min"), high=("high", "max"), state=("state", "first"),
                                                 market=("market", "first"), district=("district", "first")).reset_index()
        markets = {}
        for place, g in day.groupby("place"):
            st, kind_label = g.state.iloc[0], N.kind_label(g.market.iloc[0], g.state.iloc[0])
            k = known.get(place)
            markets[f"{crop}-{place}"] = {"place": place, "state": st, "kind": kind_label[0], "label": kind_label[1], "onion": crop,
                                          "name": k["name"] if k else N.show_name(g.market.iloc[0], st),
                                          "district": k["district"] if k else N.district_name(g.district.iloc[0])}
        day["id"] = crop + "-" + day.place
        full = s.add_nearby(day[["id", "date", "price"]].copy(), markets, places).merge(day[["id", "date", "low", "high"]], on=["id", "date"])
        newest = full.date.max()
        series = OUT / "series"
        items = []
        for ident, g in full.groupby("id"):
            g, m = g.sort_values("date"), markets[ident]
            last, place = g.iloc[-1], places.get(m["place"])
            item = {"id": ident, "place": m["place"], "name": m["name"], "local": local.get(m["place"]) or None, "state": m["state"], "district": m["district"],
                    "districtLocal": districts.get(m["state"], {}).get(m["district"]), "kind": m["kind"], "label": m["label"], "onion": crop,
                    "price": round(float(last.price)), "low": round(float(last.low)), "high": round(float(last.high)), "date": str(last.date.date()),
                    "daysOld": int((newest - last.date).days), "days": int(len(g)), "first": str(g.date.iloc[0].date()),
                    "flag": "weak", "why": ["days"], "need": 40}
            # Rain is left out: its note in the app is about onions. A market without a known position is not compared at all,
            # because "nearby" would then mean nothing.
            if place:
                item.update(lat=place["lat"], lon=place["lon"], exact=place["exact"])
            if place and not pd.isna(last.near):
                item.update(near=round(float(np.exp(last.near))), nearCount=int(last.near_count), nearKm=round(float(last.near_km)), gapPct=round(float(np.expm1(last.gap) * 100), 1))
            items.append({k: v for k, v in item.items() if v is not None})
            (series / f"{ident}.json").write_text(json.dumps({"d": [str(d.date()) for d in g.date], "p": [round(float(x)) for x in g.price],
                                                             "n": [None if pd.isna(x) or not place else round(float(np.exp(x))) for x in g.near]}, separators=(",", ":")), encoding="utf-8")
        t = pd.DataFrame(items)
        states = [{"id": st, "name": N.STATE_NAMES[st], "lang": lang, "markets": int((t.state == st).sum()), "judged": 0, "thin": bool((t.state == st).sum() < 5)}
                  for st, lang in (("TN", "ta"), ("KL", "ml"), ("KA", "kn"), ("AP", "te"), ("TS", "te"), ("MH", "mr"))]
        index = {"asOf": str(newest.date()), "crop": crop,
                 "totals": {"rows": rows, "names": names, "markets": len(items), "firstDate": str(full.date.min().date()), "lastDate": str(newest.date()), "rejected": rejected},
                 "states": states, "quietLimit": 95, "boardLimit": 8, "needDays": 125, "markets": items}
        (OUT / "crops" / f"{crop}.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        built.append({"id": crop, "markets": len(items), "rows": rows, "asOf": str(newest.date())})
        compared = t.gapPct.notna().sum() if "gapPct" in t else 0
        print(f"{crop}: {rows} rows, {len(items)} markets, {compared} compared with nearby, {rejected} impossible removed, as of {newest.date()}",
              {st["id"]: st["markets"] for st in states}, "| no position:", int(t.lat.isna().sum()) if "lat" in t else len(t))
    # The app shows a button only for the crops listed here.
    (OUT / "crops" / "available.json").write_text(json.dumps({"crops": built}), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["fetch", "build"])
    ap.add_argument("--days", type=int, default=5)
    ap.add_argument("--minutes", type=float, default=14)
    ap.add_argument("--crops", default=",".join(CROPS))
    ap.add_argument("--states", default=",".join(fetch.STATES))
    a = ap.parse_args()
    if a.what == "fetch":
        fetch_days(a.days, a.minutes, a.crops.split(","), a.states.split(","))
    else:
        build()
