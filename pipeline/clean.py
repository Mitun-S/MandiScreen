"""Turn raw data.gov.in rows into one clean price per mandi per day.

Fixes three real problems in the source:
  1. Mandis were renamed twice ("Yeola" -> "Yeola APMC" -> "APMC Yeola "), which splits every history.
  2. Impossible prices, such as Pune at Rs 11,000 on a day when other mandis reported about Rs 1,200.
  3. Some mandis report the midpoint of min and max as the "most common" price. These are labelled, not hidden.
"""
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "onion.jsonl"
OUT = ROOT / "data" / "clean"
MIN_DAYS = 100
# Same mandi, different spelling. Checked in the data: same district, and one name takes over from the other.
SAME_PLACE = {"ahmednagar": "ahilyanagar", "chandvad": "chandwad", "sangli-phale-bhajipura-market": "sangli-phale-bhajipala-market"}
APMC = re.compile(r"\bAPMC\b|\bagriculture produce market com+it+ee\b", re.I)


def plain_name(name):
    """Yeola / "Yeola APMC" / "APMC Yeola " all become "Yeola". Bracketed parts stay: they are different yards."""
    text = APMC.sub(" ", str(name))
    text = re.sub(r"\s+", " ", text).strip(" ,-")
    return re.sub(r"\s*\(\s*(.*?)\s*\)", r" (\1)", text)


def mandi_id(name):
    key = re.sub(r"[^a-z0-9]+", "-", plain_name(name).lower()).strip("-")
    return SAME_PLACE.get(key, key)


def load(path=RAW):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                row = json.loads(line)
                row.pop("_q", None)
                rows.append(row)
    return pd.DataFrame(rows)


def reject_reasons(df):
    """Label each bad row with the first rule it breaks. Good rows get an empty string."""
    lo, hi, modal = df.min_price, df.max_price, df.modal_price
    day_median = df.groupby("date").modal_price.transform("median")
    day_count = df.groupby("date").modal_price.transform("size")
    far_off = (day_count >= 5) & ((modal < day_median / 5) | (modal > day_median * 5))
    return np.select(
        [lo.isna() | hi.isna() | modal.isna() | (lo <= 0) | (hi <= 0) | (modal <= 0),
         lo > hi, (modal < lo) | (modal > hi), far_off],
        ["missing or zero price", "minimum above maximum", "most common price outside min-max", "over 5x away from that day's typical price"],
        default="")


def clean(df):
    raw_rows = len(df)
    for col in ["Market", "District", "State"]:
        df[col] = df[col].astype(str)
    df["Commodity_Code"] = df["Commodity_Code"].astype(str)
    for col in ["Min_Price", "Max_Price", "Modal_Price"]:
        df[col.lower()] = pd.to_numeric(df[col], errors="coerce")
    df = df.drop_duplicates(["Arrival_Date", "Market", "District", "Variety", "Grade", "min_price", "max_price", "modal_price"]).copy()
    unique_rows = len(df)
    df["date"] = pd.to_datetime(df.Arrival_Date, format="%d/%m/%Y")
    df["id"] = df.Market.map(mandi_id)
    df["reason"] = reject_reasons(df)
    rejected = df[df.reason != ""]
    good = df[df.reason == ""].copy()

    good["midpoint"] = (good.min_price != good.max_price) & (((good.min_price + good.max_price) / 2 - good.modal_price).abs() <= 1)
    good["flat"] = good.min_price == good.max_price
    daily = good.groupby(["id", "date"]).agg(
        price=("modal_price", "median"), low=("min_price", "min"), high=("max_price", "max"),
        midpoint=("midpoint", "mean"), flat=("flat", "mean")).reset_index()

    quality = {}
    for key, g in good.groupby("id"):
        d = daily[daily.id == key].sort_values("date")
        newest = g.sort_values("date").iloc[-1]
        gaps = d.date.diff().dt.days.dropna()
        q = {
            "name": plain_name(newest.Market), "district": newest.District.strip(),
            "sourceNames": sorted({n for n in g.Market}),
            "days": int(len(d)), "first": str(d.date.min().date()), "last": str(d.date.max().date()),
            "longestGapDays": int(gaps.max()) if len(gaps) else 0,
            "midpointShare": round(float(d.midpoint.mean()), 3),
            "flatShare": round(float(d.flat.mean()), 3),
            "unchangedShare": round(float((d.price.diff().dropna() == 0).mean()), 3) if len(d) > 1 else 0.0,
        }
        why = []
        if q["days"] < MIN_DAYS:
            why.append(f"Only {q['days']} days of prices so far. We need {MIN_DAYS}.")
        if q["midpointShare"] > 0.5:
            why.append(f"On {q['midpointShare']:.0%} of days the \"most common\" price is just the halfway point between the lowest and highest, so it may not be a real price.")
        if q["flatShare"] > 0.5:
            why.append(f"On {q['flatShare']:.0%} of days the lowest and highest price are the same, so the spread of prices is not being reported.")
        q["label"] = "weak" if why else "ok"
        q["why"] = why
        quality[key] = q

    summary = {
        "rawRows": raw_rows, "duplicateRows": raw_rows - unique_rows,
        "rejectedRows": int(len(rejected)), "rejectedByReason": rejected.reason.value_counts().to_dict(),
        "goodRows": int(len(good)), "rawNames": int(df.Market.nunique()), "mandis": len(quality),
        "firstDate": str(good.date.min().date()), "lastDate": str(good.date.max().date()),
        "rejectedExamples": rejected.sort_values("date").tail(5)[["Market", "Arrival_Date", "min_price", "max_price", "modal_price", "reason"]].to_dict("records"),
    }
    return daily, quality, summary


def main():
    daily, quality, summary = clean(load())
    OUT.mkdir(parents=True, exist_ok=True)
    daily.sort_values(["id", "date"]).to_csv(OUT / "daily.csv", index=False)
    (OUT / "quality.json").write_text(json.dumps({"summary": summary, "mandis": quality}, indent=1, ensure_ascii=False), encoding="utf-8")
    assert summary["duplicateRows"] + summary["rejectedRows"] + summary["goodRows"] == summary["rawRows"]
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    for key in ("yeola", "pune", "lasalgaon"):
        if key in quality:
            q = quality[key]
            print(key, q["label"], q["days"], "days", q["first"], "to", q["last"], "| names", q["sourceNames"], "| midpoint", q["midpointShare"])
    print("mandis with enough days:", sum(q["days"] >= MIN_DAYS for q in quality.values()), "of", len(quality))


if __name__ == "__main__":
    main()
