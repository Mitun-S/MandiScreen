"""Write the JSON files the website reads: every market's newest prices with the ensemble's verdict. See docs/data-format.md.

Wholesale verdicts come from data/model/market_scores.json (written by score_markets.py from the saved ensemble);
price boards are judged here by the board rule. Run score_markets.py first when prices changed.
"""
import json
from pathlib import Path

import archive
import boards
import clean
import names as N
import next as ahead
import numpy as np
import pandas as pd
import screen as s
from verdict import still_current

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web" / "public" / "data"
LANGUAGE = {"TN": "ta", "KL": "ml", "KA": "kn", "AP": "te", "TS": "te", "MH": "mr"}
ORDER = ["TN", "KL", "KA", "AP", "TS", "MH"]
NEED_QUIET = s.BLOCK * s.MIN_BLOCKS
THIN = 5              # a state with fewer markets than this gets a note
SHOW_DAYS = 365          # a market's chart shows the last year, as for the other crops


def pct(log_gap):
    return round(float(np.expm1(log_gap) * 100), 1)


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def local_names():
    """Market names in the language of their state, checked against Wikipedia and official lists."""
    out = {}
    for path in (ROOT / "data/names").glob("*.json"):
        out.update({k: v.get("local", "") for k, v in json.loads(path.read_text(encoding="utf-8")).items()})
    return out


DISTRICTS = read("data/districts.json")


def rank(gaps):
    """Share of earlier days when this market compared better with the markets around it than today."""
    before, today = gaps.iloc[:-1].dropna(), gaps.iloc[-1]
    if len(before) < 30 or pd.isna(today):
        return None, None
    return round(float((before > today).mean()), 3), pct(before.median())


def base(ident, m, g, newest, places, rain, local):
    last = g.iloc[-1]
    place = places.get(m["place"])
    out = {"id": ident, "place": m["place"], "name": m["name"], "local": local.get(m["place"]) or None, "state": m["state"], "district": m["district"], "districtLocal": DISTRICTS[m["state"]].get(m["district"]), "kind": m["kind"], "label": m["label"],
           "onion": m["onion"], "price": round(float(last.price)), "low": round(float(last.low)), "high": round(float(last.high)), "date": str(last.date.date()),
           "daysOld": int((newest - last.date).days), "days": m["days"], "first": m["first"]}
    if place:
        out.update(lat=place["lat"], lon=place["lon"], exact=place["exact"])
        days = rain.get(f"{round(place['lat'], 2)},{round(place['lon'], 2)}", {})
        window = [days.get(str((last.date - pd.Timedelta(days=i)).date())) for i in range(14)]
        if None not in window:
            out["rain14"] = round(sum(window))
    if not pd.isna(last.near):
        out.update(near=round(float(np.exp(last.near))), nearCount=int(last.near_count), nearKm=round(float(last.near_km)), gapPct=pct(last.gap))
        out["rank"], out["usualGapPct"] = rank(g.gap)
    return out


def unjudged(days, need, near_share):
    """Why a market with a fresh price gets no verdict: too new, nobody near it to compare with, or it reports too rarely."""
    return "days" if days < need else "alone" if near_share <= 0.5 else "rare"


def judge_wholesale(item, m, sc, near_share, calculated=False):
    """Copy the ensemble's verdict for this market's newest block of 25 reports."""
    weak = [w for w in m["weak"] if w != "stopped"]
    if calculated and "middle" not in weak:
        weak.append("middle")
    if sc is None and not weak:
        weak.append(unjudged(item["days"], NEED_QUIET, near_share))
    if weak:
        item.update(flag="weak", why=weak, need=NEED_QUIET)
        return
    item.update(quiet=sc["quiet"], repeats=sc["repeats_count"], block={"from": sc["block_from"], "to": sc["block_to"]},
                past=[{"from": x["from"], "to": x["to"]} for x in sc["past"]], flag=sc["flag"], why=list(sc["why"]))
    if sc.get("clues"):
        item["clues"] = sc["clues"]
    if sc.get("band") == "borderline" and sc["flag"] == "normal":
        item["borderline"] = True
    if sc.get("guards"):
        item["guards"] = list(sc["guards"])


def judge_board(item, m, g):
    if len(g) < boards.MIN_REPORTS or boards.near_share(g) <= 0.5:
        item.update(flag="weak", why=[unjudged(len(g), boards.MIN_REPORTS, boards.near_share(g))], need=boards.MIN_REPORTS)
        return
    last = boards.runs(g).iloc[-1]
    drift = 0.0 if pd.isna(last.drift) else round(float(last.drift), 1)
    item.update(sameFor=int(last.same))
    # No drift when the board changed within its last 3 reports, or when its neighbours moved without leaving it behind.
    if last.old or (last.same >= boards.SAME and abs(drift) < boards.LIMIT):
        item["drift"] = drift
    item.update(flag="stale", why=["same", "up" if drift > 0 else "down"]) if last.old else item.update(flag="normal", why=["updated"] if "drift" in item else [])


def main():
    places, rain, local, stored = read("data/clean/places.json"), read("data/clean/rain.json"), local_names(), read("data/clean/markets.json")
    markets = stored["markets"]
    full = s.add_nearby(pd.read_csv(ROOT / "data/clean/daily.csv.gz", parse_dates=["date"]), markets, places)
    newest = full.date.max()
    scores = read("data/model/market_scores.json")["markets"]
    after, after_check = ahead.build(full, markets)
    supply = read("data/arrivals/summary.json") if (ROOT / "data/arrivals/summary.json").exists() else {"markets": {}, "crossCheck": None}

    series = OUT / "series"
    series.mkdir(parents=True, exist_ok=True)
    crop_prefixes = tuple(f"{c}-" for c in ("tomato", "potato", "carrot"))
    for old in series.glob("*.json"):
        if not old.name.startswith(crop_prefixes):  # other crops' series belong to train_multicrop.py
            old.unlink()
    items, stopped = [], []
    for ident, g in full.groupby("id"):
        g, m = g.sort_values("date"), markets[ident]
        item = base(ident, m, g, newest, places, rain, local)
        if archive.is_stopped(item["daysOld"]):
            stopped.append(item)
            continue
        if m["kind"] == "wholesale":
            sc = scores.get(ident)
            judge_wholesale(item, m, sc if sc and still_current(sc["block_to"], item["date"]) else None, boards.near_share(g), clean.calculated_now(g))
        else:
            judge_board(item, m, g)
        # Unusually low or high today (the app's own rule): what happened the last times it was like this.
        unusual = item.get("rank") is not None and item.get("gapPct") is not None and ("low" if item["rank"] >= 0.9 and item["gapPct"] <= -3 else "high" if item["rank"] <= 0.1 and item["gapPct"] >= 3 else None)
        if unusual and after.get((ident, unusual), {}).get("n", 0) >= ahead.MIN_CASES:
            item["next"] = {"kind": unusual, **after[(ident, unusual)]}
        if m["place"] in supply["markets"] and m["onion"] == "big":
            item["arrivals"] = supply["markets"][m["place"]]
        items.append({k: v for k, v in item.items() if v is not None})
        show = g[g.date > newest - pd.Timedelta(days=SHOW_DAYS)]
        (series / f"{ident}.json").write_text(json.dumps({"d": [str(d.date()) for d in show.date], "p": [round(float(x)) for x in show.price],
                                                          "n": [None if pd.isna(x) else round(float(np.exp(x))) for x in show.near]}, separators=(",", ":")), encoding="utf-8")
    t = pd.DataFrame([{"state": i["state"], "place": i["place"], "flag": i["flag"]} for i in items])
    total = stored["summary"]
    states = []
    for st in ORDER:
        x = t[t.state == st]
        states.append({"id": st, "name": N.STATE_NAMES[st], "lang": LANGUAGE[st], "markets": int(x.place.nunique()), "judged": int(x[x.flag != "weak"].place.nunique()), "thin": bool(x.place.nunique() < THIN)})
    live = int(t.place.nunique())
    archive.write(OUT, "onion", str(newest.date()), stopped)
    index = {"asOf": str(newest.date()), "totals": {"rows": total["rawRows"], "names": total["rawNames"], "markets": live, "stopped": len({i["place"] for i in stopped} - set(t.place)), "firstDate": total["firstDate"], "lastDate": total["lastDate"], "rejected": total["rejectedRows"]},
             "states": states, "quietLimit": 95, "boardLimit": boards.LIMIT, "needDays": NEED_QUIET, "markets": items}
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (OUT / "example.json").write_text((ROOT / "data/model/example.json").read_text(encoding="utf-8"), encoding="utf-8")
    check = read("data/model/validation.json")
    unseen = read("eval_report.json")["leave_one_state_out"]  # the AI trained without a state, then asked about it
    check["newState"] = {"states": len(unseen), "ringsFound": [min(s["critical_recall"] for s in unseen), max(s["critical_recall"] for s in unseen)],
                         "flagsRight": [min(s["critical_precision"] for s in unseen), max(s["critical_precision"] for s in unseen)]}
    from crop_publish import ai_summary  # imported here: crop_publish itself uses this file
    check["ai"] = ai_summary(read("eval_report.json"))  # the same summary the other crops have in crops/available.json
    check["boards"] = read("data/model/boards.json")
    check["next"] = after_check
    case = ROOT / "data/model/case_kurnool.json"
    if case.exists():
        c = read("data/model/case_kurnool.json")
        spans = [b for b in c["around"]["blocks"] if b["from"] <= c["claim"]["date"] <= b["to"]]
        check["case"] = {"market": c["market"], "claim": c["claim"], "trainedWithout": c["trainedWithout"], "flagged": c["around"]["anyFlag"], "block": spans[0] if spans else None}
    if supply["crossCheck"]:
        check["crossCheck"] = supply["crossCheck"]
    (OUT / "validation.json").write_text(json.dumps(check, separators=(",", ":")), encoding="utf-8")

    print("as of", newest.date(), "|", live, "markets,", len(items), "price series,", len(stopped), "stopped, index", round((OUT / "index.json").stat().st_size / 1e3), "KB")
    print(pd.crosstab([t.state], t.flag).to_string())
    for i in items:
        if i["flag"] in ("look", "stale", "repeat"):
            print(f"  {i['flag']:7}{i['state']} {i['name']} Rs {i['price']} on {i['date']}, gap {i.get('gapPct')}%, why {i['why']}", {k: i[k] for k in ("quiet", "repeats", "sameFor", "drift") if k in i})


if __name__ == "__main__":
    main()
