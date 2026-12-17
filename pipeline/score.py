"""Judge every market's newest prices and write the JSON files the website reads. See docs/data-format.md."""
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

import boards
import model as ai
import next as ahead
import names as N
import screen as s

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web" / "public" / "data"
LANGUAGE = {"TN": "ta", "KL": "ml", "KA": "kn", "AP": "te", "TS": "te", "MH": "mr"}
ORDER = ["TN", "KL", "KA", "AP", "TS", "MH"]
NEED_QUIET = s.BLOCK * s.MIN_BLOCKS
THIN = 5              # a state with fewer markets than this gets a note
SHOW_FROM = "2025-12-01"
CLUE_WORD = {"steady": "steady", "late": "steady", "tails": "steady", "skew": "steady", "still": "still", "swing": "still", "run": "still", "repeats": "still", "levels": "still", "follow": "still"}


def pct(log_gap):
    return round(float(np.expm1(log_gap) * 100), 1)


def percentile(value, scale):
    """0-100: higher than this many out of 100 real periods."""
    return int(np.clip(round(100 * np.searchsorted(scale, value) / len(scale)), 1, 99))


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def local_names():
    """Market names in the language of their state, checked against Wikipedia and official lists."""
    out = {}
    for path in (ROOT / "data/names").glob("*.json"):
        out.update({k: v.get("local", "") for k, v in json.loads(path.read_text(encoding="utf-8")).items()})
    return out


DISTRICTS = read("data/districts.json")


class Quiet:
    """The trained AI, its limit, and the words for its reasons."""

    def __init__(self):
        self.model = lgb.Booster(model_file=str(ROOT / "data/model/quiet.txt"))
        scale = read("data/model/scale.json")
        self.limits, self.spread = scale["limits"], scale["spread"]
        self.normal, self.old_normal = np.array(scale["normal"]), np.array(scale["oldNormal"])

    def look(self, rows):
        t = pd.DataFrame(rows)[s.CLUE_NAMES]
        return self.model.predict(t, raw_score=True), self.model.predict(t, pred_contrib=True)[:, :-1]

    def score(self, value):
        n = percentile(value, self.normal)
        return max(n, 95) if value > self.limits["ai"] else min(n, 94)   # the meter and the flag must always agree

    def reasons(self, clue_row, contrib):
        weight = {}
        for name, c in zip(s.CLUE_NAMES, contrib):
            if name in CLUE_WORD:
                weight[CLUE_WORD[name]] = weight.get(CLUE_WORD[name], 0) + c
        words = [w for w, v in sorted(weight.items(), key=lambda kv: -kv[1]) if v > 0][:2] or ["still"]
        if abs(clue_row["level"]) >= 0.03:
            words.append("low" if clue_row["level"] < 0 else "high")
        return words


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


def judge_wholesale(item, m, bs, quiet, scored):
    weak = list(m["weak"])
    if not bs and "stopped" not in weak:
        weak.append("days")
    if weak:
        item.update(flag="weak", why=weak, need=NEED_QUIET)
        return
    b, value, contrib = bs[-1], *scored[item["id"]][-1]
    repeated = b.real["repeats"] >= ai.REPEATED
    item["quiet"] = quiet.score(value)
    item["repeats"] = int(round(b.real["repeats"] * (s.BLOCK - 1)))
    item["block"] = {"from": str(b.dates[0])[:10], "to": str(b.dates[-1])[:10]}
    item["past"] = [{"from": str(x.dates[0])[:10], "to": str(x.dates[-1])[:10]} for x, (v, _) in zip(bs[:-1], scored[item["id"]][:-1]) if v > quiet.limits["ai"] and x.real["repeats"] < ai.REPEATED]
    if repeated:
        item.update(flag="repeat", why=["repeat"])
    elif value > quiet.limits["ai"]:
        item.update(flag="look", why=quiet.reasons(b.clues(), contrib))
    else:
        item.update(flag="normal", why=["normal"])


def judge_board(item, m, g):
    if "stopped" in m["weak"] or len(g) < boards.MIN_REPORTS or g.near.notna().mean() <= 0.5:
        item.update(flag="weak", why=["stopped"] if "stopped" in m["weak"] else ["days"], need=boards.MIN_REPORTS)
        return
    last = boards.runs(g).iloc[-1]
    drift = 0.0 if pd.isna(last.drift) else round(float(last.drift), 1)
    item.update(sameFor=int(last.same))
    # No drift when the board changed within its last 3 reports, or when its neighbours moved without leaving it behind.
    if last.old or (last.same >= boards.SAME and abs(drift) < boards.LIMIT):
        item["drift"] = drift
    item.update(flag="stale", why=["same", "up" if drift > 0 else "down"]) if last.old else item.update(flag="normal", why=["updated"] if "drift" in item else [])


def example(new, quiet, market="mh-lasalgaon"):
    """The "plant a ring" demo: one real block, and the same block after each change."""
    b = new[market][-1]
    changes = {"real": None, "ring1": ai.ring1(b, 0.7, ai.DROP), "ring2": ai.ring2(b, 0.7, ai.DROP), "resent": ai.resent(b, 3)}
    cases = {}
    for name, lp in changes.items():
        clue_row = b.clues(lp)
        value = float(quiet.look([clue_row])[0][0])
        now = b.lp if lp is None else lp
        repeated = np.mean(np.abs(np.diff(now)) < 1e-9) >= ai.REPEATED
        old = s.rule_scores(clue_row, quiet.spread)["old"]
        old_pct = percentile(old, quiet.old_normal)
        cases[name] = {"p": [round(float(x)) for x in np.exp(now)], "quiet": quiet.score(value), "old": max(old_pct, 95) if old > quiet.limits["old"] else min(old_pct, 94),
                       "flag": "repeat" if repeated else "look" if value > quiet.limits["ai"] else "normal"}
    return {"market": "Lasalgaon", "state": "MH", "d": [str(d)[:10] for d in b.dates], "near": [round(float(x)) for x in np.exp(b.near)], "oldLimit": 95, "cases": cases}


def main():
    places, rain, local, stored = read("data/clean/places.json"), read("data/clean/rain.json"), local_names(), read("data/clean/markets.json")
    markets = stored["markets"]
    full = s.add_nearby(pd.read_csv(ROOT / "data/clean/daily.csv.gz", parse_dates=["date"]), markets, places)
    newest = full.date.max()
    new, quiet = ai.make_blocks(full, markets), Quiet()
    scored = {i: list(zip(*quiet.look([b.clues() for b in bs]))) for i, bs in new.items()}
    after, after_check = ahead.build(full, markets)
    supply = read("data/arrivals/summary.json") if (ROOT / "data/arrivals/summary.json").exists() else {"markets": {}, "crossCheck": None}

    series = OUT / "series"
    series.mkdir(parents=True, exist_ok=True)
    for old in series.glob("*.json"):
        old.unlink()
    items = []
    for ident, g in full.groupby("id"):
        g, m = g.sort_values("date"), markets[ident]
        item = base(ident, m, g, newest, places, rain, local)
        if m["kind"] == "wholesale":
            judge_wholesale(item, m, new.get(ident, []), quiet, scored)
        else:
            judge_board(item, m, g)
        # Unusually low or high today (the app's own rule): what happened the last times it was like this.
        unusual = item.get("rank") is not None and item.get("gapPct") is not None and ("low" if item["rank"] >= 0.9 and item["gapPct"] <= -3 else "high" if item["rank"] <= 0.1 and item["gapPct"] >= 3 else None)
        if unusual and after.get((ident, unusual), {}).get("n", 0) >= ahead.MIN_CASES:
            item["next"] = {"kind": unusual, **after[(ident, unusual)]}
        if m["place"] in supply["markets"] and m["onion"] == "big":
            item["arrivals"] = supply["markets"][m["place"]]
        items.append({k: v for k, v in item.items() if v is not None})
        show = g[g.date >= SHOW_FROM]
        (series / f"{ident}.json").write_text(json.dumps({"d": [str(d.date()) for d in show.date], "p": [round(float(x)) for x in show.price],
                                                          "n": [None if pd.isna(x) else round(float(np.exp(x))) for x in show.near]}, separators=(",", ":")), encoding="utf-8")
    t = pd.DataFrame([{"state": i["state"], "place": i["place"], "flag": i["flag"]} for i in items])
    total = stored["summary"]
    states = []
    for st in ORDER:
        x = t[t.state == st]
        states.append({"id": st, "name": N.STATE_NAMES[st], "lang": LANGUAGE[st], "markets": int(x.place.nunique()), "judged": int(x[x.flag != "weak"].place.nunique()), "thin": bool(x.place.nunique() < THIN)})
    index = {"asOf": str(newest.date()), "totals": {"rows": total["rawRows"], "names": total["rawNames"], "markets": total["markets"], "firstDate": total["firstDate"], "lastDate": total["lastDate"], "rejected": total["rejectedRows"]},
             "states": states, "quietLimit": 95, "boardLimit": boards.LIMIT, "needDays": NEED_QUIET, "markets": items}
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (OUT / "example.json").write_text(json.dumps(example(new, quiet), separators=(",", ":")), encoding="utf-8")
    check = read("data/model/validation.json")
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

    print("as of", newest.date(), "|", total["markets"], "markets,", len(items), "price series, index", round((OUT / "index.json").stat().st_size / 1e3), "KB")
    print(pd.crosstab([t.state], t.flag).to_string())
    for i in items:
        if i["flag"] in ("look", "stale", "repeat"):
            print(f"  {i['flag']:7}{i['state']} {i['name']} Rs {i['price']} on {i['date']}, gap {i.get('gapPct')}%, why {i['why']}", {k: i[k] for k in ("quiet", "repeats", "sameFor", "drift") if k in i})


if __name__ == "__main__":
    main()
