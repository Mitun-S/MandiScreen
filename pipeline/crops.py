"""Tomato, potato and carrot from the same government feed as onions.

Every crop market gets today's price against the nearest markets of the same kind, where it is better after transport, and
its price history. With enough of the crop's OWN history, the same tested rules as for onions switch on by themselves: the
usual price (30 earlier days), the price board check at farmers' markets (40 reports) and "Sell today or wait?" (5 past
cases). The onion AI ring check is never used for other crops: it learned from ten years of onion prices only.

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

import boards
import fetch
import names as N
import next as ahead
import numpy as np
import pandas as pd
import score as sc
import screen as s
from ml_stats import market_rate

ROOT = Path(__file__).resolve().parent.parent
CROPS = {"tomato": "Tomato", "potato": "Potato", "carrot": "Carrot"}
RAW = ROOT / "data" / "crops"
OUT = ROOT / "web" / "public" / "data"
lock = threading.Lock()


def fetch_days(days, minutes, crops=tuple(CROPS), states=tuple(fetch.STATES), skip=0, out=None, per_second=1):
    """Download whole days for each crop and state. `out` is a folder for the <crop>.jsonl files (default data/crops)."""
    key = fetch.read_key()
    api = fetch.Api(key, fetch.ROWS_PER_CALL, 15, per_second)
    out = Path(out) if out else RAW
    stop = time.time() + minutes * 60
    today = dt.date.today()
    # Newest first, so that a download cut short still leaves an unbroken run of recent days.
    dates = [today - dt.timedelta(days=i) for i in range(skip, days + 1)]
    out.mkdir(parents=True, exist_ok=True)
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
                        with lock, open(out / f"{crop}.jsonl", "a", encoding="utf-8") as f:
                            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in found)
                        return len(found)
                    got = list(pool.map(day_rows, dates))
                    print(f"{crop} {spelling}: {sum(got)} rows", flush=True)
    print("done", fetch.stats, fetch.errors, flush=True)


def fetch_history(crops=("carrot",), states=tuple(fetch.STATES), out=None, per_second=2.0, threads=4):
    """A crop's whole market history, one state at a time, complete and without duplicates.

    Pages sorted by date can repeat or skip rows of the day that straddles a page boundary (rows of one day have no
    fixed order). Every other day lies wholly inside one page, so it is complete. Boundary days are thrown away and
    fetched again on their own, one day per call. Writes <out>/<crop>.jsonl and <out>/<crop>_fetch.json (counts).
    """
    api = fetch.Api(fetch.read_key(), fetch.ROWS_PER_CALL, 30, per_second)
    out = Path(out) if out else ROOT / "data" / "bulk"
    report = {}
    with ThreadPoolExecutor(threads) as pool:
        for crop in crops:
            commodity = CROPS[crop]
            folder = out / crop
            folder.mkdir(parents=True, exist_ok=True)
            tmp = folder / f"{crop}.jsonl.part"
            tmp.unlink(missing_ok=True)
            report[crop] = {}
            for state in states:
                for spelling in fetch.STATES[state]:
                    total, first = api.get(0, sort=("Arrival_Date", "asc"), State=spelling, Commodity=commodity)
                    if total is None:
                        report[crop][spelling] = {"status": "FAILED", "reason": "first page refused"}
                        continue
                    offsets = list(range(len(first), total, api.page))
                    pages = [first, *pool.map(lambda o: api.get(o, sort=("Arrival_Date", "asc"), State=spelling, Commodity=commodity)[1], offsets)]
                    failed = sum(pg is None for pg in pages)
                    edges = {pg[i]["Arrival_Date"] for pg in pages if pg for i in (0, -1)}
                    kept = [r for pg in pages if pg for r in pg if r["Arrival_Date"] not in edges and r.get("Commodity") == commodity]

                    def one_day(day):
                        n, rows = api.get(0, sort=("Market", "asc"), State=spelling, Arrival_Date=day, Commodity=commodity)
                        if rows is None:
                            return None
                        more = [api.get(o, sort=("Market", "asc"), State=spelling, Arrival_Date=day, Commodity=commodity)[1] for o in range(len(rows), n, api.page)]
                        return None if any(m is None for m in more) else rows + [x for m in more for x in m]

                    redone = list(pool.map(one_day, sorted(edges)))
                    failed += sum(r is None for r in redone)
                    rows = kept + [r for day in redone if day for r in day if r.get("Commodity") == commodity]
                    with open(tmp, "a", encoding="utf-8") as f:
                        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
                    report[crop][spelling] = {"reported_total": total, "rows_saved": len(rows), "pages": len(pages), "boundary_days_refetched": len(edges),
                                              "failed_calls": failed, "status": "COMPLETE" if not failed and len(rows) == total else ("CHECK" if not failed else "PARTIAL")}
                    print(crop, spelling, report[crop][spelling], flush=True)
            tmp.replace(folder / f"{crop}.jsonl")
            (folder / f"{crop}_fetch.json").write_text(json.dumps({"fetched": dt.date.today().isoformat(), "by_state": report[crop]}, indent=1), encoding="utf-8", newline="\n")
    print("done", fetch.stats, fetch.errors, flush=True)
    return report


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
        # Each market keeps only its recent, unbroken run of days: an island of older days would draw a false straight line
        # in the history chart and give too much history to the checks.
        df = df.sort_values("date")
        gap_after = df.groupby(["state", "market"]).date.diff().dt.days.fillna(0) > 4
        df = df[gap_after.groupby([df.state, df.market]).cumsum() == gap_after.groupby([df.state, df.market]).transform("sum")]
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
        after, after_check = ahead.build(full, markets)
        # The board check, tested on this crop's own history: when a board fell behind, which way did it move next?
        judged_boards = boards.judge_all(full, markets)
        episodes = pd.DataFrame([x for g in judged_boards.values() for x in boards.episodes(g)])
        board_check = {"markets": len(judged_boards), "episodes": len(episodes), "right": market_rate(episodes["right"].to_numpy(), episodes["id"].to_numpy()) if len(episodes) else None,
                       "ordinary": round(float(boards.ordinary_changes(judged_boards).mean()), 4) if judged_boards else None}
        items = []
        for ident, g in full.groupby("id"):
            g, m = g.sort_values("date"), markets[ident]
            last, place = g.iloc[-1], places.get(m["place"])
            if (newest - last.date).days > 7:
                continue                              # its newest days were not downloaded, so today's price is unknown
            item = {"id": ident, "place": m["place"], "name": m["name"], "local": local.get(m["place"]) or None, "state": m["state"], "district": m["district"],
                    "districtLocal": districts.get(m["state"], {}).get(m["district"]), "kind": m["kind"], "label": m["label"], "onion": crop,
                    "price": round(float(last.price)), "low": round(float(last.low)), "high": round(float(last.high)), "date": str(last.date.date()),
                    "daysOld": int((newest - last.date).days), "days": int(len(g)), "first": str(g.date.iloc[0].date())}
            # Rain is left out: its note in the app is about onions. A market without a known position is not compared at all,
            # because "nearby" would then mean nothing.
            if place:
                item.update(lat=place["lat"], lon=place["lon"], exact=place["exact"])
            if place and not pd.isna(last.near):
                item.update(near=round(float(np.exp(last.near))), nearCount=int(last.near_count), nearKm=round(float(last.near_km)), gapPct=round(float(np.expm1(last.gap) * 100), 1))
                item["rank"], item["usualGapPct"] = sc.rank(g.gap)
            if m["kind"] == "farmers" and place:
                sc.judge_board(item, {**m, "weak": []}, g)
            elif m["kind"] == "farmers":
                item.update(flag="weak", why=["days"], need=boards.MIN_REPORTS)
            else:
                item.update(flag="weak", why=["crop"])          # the ring check is for onions only
            unusual = item.get("rank") is not None and item.get("gapPct") is not None and ("low" if item["rank"] >= 0.9 and item["gapPct"] <= -3 else "high" if item["rank"] <= 0.1 and item["gapPct"] >= 3 else None)
            if unusual and after.get((ident, unusual), {}).get("n", 0) >= ahead.MIN_CASES:
                item["next"] = {"kind": unusual, **after[(ident, unusual)]}
            items.append({k: v for k, v in item.items() if v is not None})
            (series / f"{ident}.json").write_text(json.dumps({"d": [str(d.date()) for d in g.date], "p": [round(float(x)) for x in g.price],
                                                             "n": [None if pd.isna(x) or not place else round(float(np.exp(x))) for x in g.near]}, separators=(",", ":")), encoding="utf-8")
        t = pd.DataFrame(items)
        states = [{"id": st, "name": N.STATE_NAMES[st], "lang": lang, "markets": int((t.state == st).sum()), "judged": int(((t.state == st) & (t.flag != "weak")).sum()), "thin": bool((t.state == st).sum() < 5)}
                  for st, lang in (("TN", "ta"), ("KL", "ml"), ("KA", "kn"), ("AP", "te"), ("TS", "te"), ("MH", "mr"))]
        index = {"asOf": str(newest.date()), "crop": crop,
                 "totals": {"rows": rows, "names": names, "markets": len(items), "firstDate": str(full.date.min().date()), "lastDate": str(newest.date()), "rejected": rejected},
                 "states": states, "quietLimit": 95, "boardLimit": boards.LIMIT, "needDays": 125, "check": {"boards": board_check, "next": after_check}, "markets": items}
        (OUT / "crops" / f"{crop}.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        built.append({"id": crop, "markets": len(items), "rows": rows, "asOf": str(newest.date()), "judged": int((t.flag != "weak").sum()), "first": str(full.date.min().date()),
                      "check": {"boards": board_check, "next": after_check}})
        compared = t.gapPct.notna().sum() if "gapPct" in t else 0
        print(f"{crop}: {rows} rows, {len(items)} markets, {compared} compared with nearby, {rejected} impossible removed, as of {newest.date()}",
              {st["id"]: st["markets"] for st in states}, "| no position:", int(t.lat.isna().sum()) if "lat" in t else len(t),
              "| judged:", int((t.flag != "weak").sum()), "flags:", t.flag.value_counts().to_dict(), "| sell or wait:", int(t["next"].notna().sum()) if "next" in t else 0, "| boards:", board_check)
    # The app shows a button only for the crops listed here.
    (OUT / "crops" / "available.json").write_text(json.dumps({"crops": built}), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["fetch", "history", "build"])
    ap.add_argument("--days", type=int, default=5)
    ap.add_argument("--minutes", type=float, default=14)
    ap.add_argument("--crops", default=",".join(CROPS))
    ap.add_argument("--skip", type=int, default=0, help="start this many days before today")
    ap.add_argument("--states", default=",".join(fetch.STATES))
    ap.add_argument("--out", default=None, help="folder for <crop>.jsonl (default data/crops); history backfills go to data/bulk/<crop>")
    ap.add_argument("--per-second", type=float, default=1.0, help="feed calls per second")
    a = ap.parse_args()
    if a.what == "history":
        fetch_history(a.crops.split(","), a.states.split(","), a.out, a.per_second)
    elif a.what == "fetch":
        fetch_days(a.days, a.minutes, a.crops.split(","), a.states.split(","), a.skip, a.out, a.per_second)
    else:
        build()
