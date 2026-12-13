"""Score every mandi and write the JSON files the website reads."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

import screen as s

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web" / "public" / "data"
STALE_DAYS = 30
SOURCE = {
    "name": "Variety-wise Daily Market Prices Data of Commodity, Ministry of Agriculture and Farmers Welfare",
    "url": "https://www.data.gov.in/resource/variety-wise-daily-market-prices-data-commodity",
    "licence": "Government Open Data License - India",
}


def pct(log_gap):
    """Log gap to a plain percentage: -0.10 becomes -9.5."""
    return round(float(np.expm1(log_gap) * 100), 1)


def words(p):
    p = round(p)
    return "about the same as" if p == 0 else f"{abs(p)}% {'above' if p > 0 else 'below'}"


def reasons(flag, now, usual, z, block):
    avg = round(block.price.mean())
    level, normal = pct(now["low_level"]), pct(usual["low_level"])
    out = [f"Over its last {s.BLOCK} reports the price averaged Rs {avg:,} per quintal, {words(level)} the typical "
           f"Maharashtra price. For this mandi, {words(normal)} is usual."]
    if flag == "look" and z["steady_gap"] > 1:
        out.append(f"Its gap to other mandis has been unusually steady: it moved by about {now['steady_gap']:.1%}, against a usual {usual['steady_gap']:.1%}.")
    if flag == "look" and z["small_moves"] > 1:
        out.append(f"Its price usually moves {usual['small_moves']:.1f} times as much as prices at other mandis. Over these reports it moved only {now['small_moves']:.1f} times as much.")
    repeats = int((block.price.diff().dropna() == 0).sum())
    if flag == "look" and repeats >= 8:
        out.append(f"Caution: {repeats} of these {s.BLOCK} prices are exact repeats of the one before. Old prices may simply have been sent again.")
    if flag == "normal":
        out.append("Its prices are moving in the usual way for this mandi.")
    return out


def main():
    daily = s.add_reference(pd.read_csv(ROOT / "data/clean/daily.csv", parse_dates=["date"]))
    stored = json.loads((ROOT / "data/clean/quality.json").read_text(encoding="utf-8"))
    quality = stored["mandis"]
    places = json.loads((ROOT / "data/clean/places.json").read_text(encoding="utf-8"))
    newest = daily.date.max()

    cut_blocks = {}
    for key, g in daily.groupby("id"):
        bs = s.blocks(g)
        cut_blocks[key] = (bs, [s.measure(np.log(b.price.values), b.gap.values, b.typical_move.values) for b in bs])
    judged = {k: m for k, (_, m) in cut_blocks.items() if quality[k]["label"] == "ok" and len(m) >= s.MIN_BLOCKS}
    moved = s.shifts(judged)
    spread = s.normal_spread(moved)
    scores = {m: [s.judge(z, spread) for z in zs] for m, zs in moved.items()}
    limit = s.cut_off(scores)

    series_dir = OUT / "series"
    series_dir.mkdir(parents=True, exist_ok=True)
    for old in series_dir.glob("*.json"):
        old.unlink()

    mandis = []
    for key, g in daily.groupby("id"):
        g = g.sort_values("date")
        q = dict(quality[key])
        bs, measured = cut_blocks[key]
        last = g.iloc[-1]
        stale = int((newest - last.date).days)
        why = list(q["why"])
        if not why and len(measured) < s.MIN_BLOCKS:
            why.append(f"We need {s.MIN_BLOCKS * s.BLOCK} days that can be compared with other mandis. This one has {int(g.gap.notna().sum())}.")
        if stale > STALE_DAYS:
            why.append(f"No price has been reported since {last.date.day} {last.date:%b %Y}.")
        item = {
            "id": key, "name": q["name"], "district": q["district"], "place": places.get(key),
            "price": round(float(last.price)), "low": round(float(last.low)), "high": round(float(last.high)),
            "date": str(last.date.date()), "daysOld": stale,
            "typical": None if pd.isna(last.log_typical) else round(float(np.exp(last.log_typical))),
            "gapPct": None if pd.isna(last.gap) else pct(last.gap),
            "quality": {k: q[k] for k in ("days", "first", "last", "longestGapDays", "midpointShare", "flatShare", "unchangedShare", "sourceNames")},
        }
        item["quality"]["label"] = "weak" if why else "ok"
        # Is today low for THIS mandi? Share of its earlier days when it compared better with the rest of the state.
        before = g.gap.iloc[:-1].dropna()
        if q["label"] == "ok" and len(before) >= 60 and not pd.isna(last.gap):
            item["usualGapPct"] = pct(before.median())
            item["betterDays"] = round(float((before > last.gap).mean()), 3)
        if why:
            item.update(flag="weak", score=None, reasons=why)
        else:
            z = scores[key][-1]
            usual = {m: float(np.median([b[m] for b in measured[:-1]])) for m in s.MEASURES}
            flag = "look" if z["full"] > limit else "normal"
            item.update(flag=flag, score=round(z["full"], 2), reasons=reasons(flag, measured[-1], usual, z, bs[-1]),
                        past=[{"from": str(b.date.iloc[0].date()), "to": str(b.date.iloc[-1].date()), "level": pct(m["low_level"]),
                               "moves": round(m["small_moves"], 2),
                               "usualMoves": round(float(np.median([o["small_moves"] for o in measured if o is not m])), 2),
                               "repeats": int((b.price.diff().dropna() == 0).sum()),
                               "why": "steady" if x["steady_gap"] >= x["small_moves"] else "still"}
                              for b, m, x in zip(bs[:-1], measured[:-1], scores[key][:-1]) if x["full"] > limit],
                        block={"from": str(bs[-1].date.iloc[0].date()), "to": str(bs[-1].date.iloc[-1].date())},
                        parts={m: {"now": round(measured[-1][m], 4), "usual": round(usual[m], 4), "unusual": round(z[m], 2)}
                               for m in ("steady_gap", "small_moves", "low_level")})
        mandis.append(item)
        (series_dir / f"{key}.json").write_text(json.dumps({
            "d": [str(x.date()) for x in g.date], "p": [round(float(x)) for x in g.price],
            "t": [None if pd.isna(x) else round(float(np.exp(x))) for x in g.log_typical],
        }, separators=(",", ":")), encoding="utf-8")

    order = {"look": 0, "normal": 1, "weak": 2}
    mandis.sort(key=lambda m: (order[m["flag"]], -(m["score"] or 0), m["name"]))
    (OUT / "mandis.json").write_text(json.dumps({
        "asOf": str(newest.date()), "state": "Maharashtra", "crop": "Onion", "cutOff": round(limit, 2),
        "reportsPerBlock": s.BLOCK, "source": SOURCE,
        "data": {k: stored["summary"][k] for k in ("rawRows", "goodRows", "duplicateRows", "rejectedRows", "rejectedByReason", "rawNames", "mandis", "firstDate", "lastDate")},
        "mandis": mandis,
    }, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    flags = pd.Series([m["flag"] for m in mandis]).value_counts().to_dict()
    stood_out = [(m["name"], p["from"], p["to"]) for m in mandis for p in m.get("past", [])]
    print("earlier stretches that stood out:", stood_out)
    print("as of", newest.date(), "| cut-off", round(limit, 2), "| flags", flags)
    for m in [m for m in mandis if m["flag"] != "weak"][:6]:
        print(f"- {m['name']} ({m['flag']}, {m['score']}) Rs {m['price']} on {m['date']}, gap {m['gapPct']}%")
        for r in m["reasons"]:
            print("   ", r)


if __name__ == "__main__":
    main()
