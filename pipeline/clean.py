"""Turn raw data.gov.in rows into one clean price per market, onion type and day.

What it fixes or labels:
  1. Markets and even a state were renamed ("Yeola" -> "Yeola APMC" -> "APMC Yeola ", Kerala -> Keralam).
  2. Big and small onions are different crops to a buyer: small ones cost two to three times as much. They are never mixed.
  3. Impossible prices are removed and counted.
  4. Some wholesale markets send only the middle of a very wide price range. Those prices are shown but not judged.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

import names as N

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "onion.csv.gz"
OUT = ROOT / "data" / "clean"
WIDE = 0.4          # (highest - lowest) / price above this is a wide range
STOPPED_DAYS = 30


def load(path=RAW):
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df["state"] = df.State.map(N.STATES)
    df["key"] = [N.market_key(m, s) for m, s in zip(df.Market, df.state)]
    df["date"] = pd.to_datetime(df.Arrival_Date, format="%d/%m/%Y")
    for new, old in (("low", "Min_Price"), ("high", "Max_Price"), ("modal", "Modal_Price")):
        df[new] = pd.to_numeric(df[old], errors="coerce")
    return df


def onion_type(df):
    """"big", "small", or "" when the feed does not make it clear.

    Kerala markets write "Onion" for either type, so there the price decides: each market's variety is compared with
    the state's "Big" onion price on the same days, over its whole history.
    """
    kind = np.where(df.Variety == "Small", "small", "big").astype(object)
    # Bengaluru's "Bangalore-Samall" is an undersized big onion at half price: a grade, not the small onion.
    kind[(df.Variety == "Bangalore-Samall").values] = ""
    kl = df[df.state == "KL"]
    big = kl[kl.Variety == "Big"].groupby("date").modal.median()
    ratio = (kl.modal / kl.date.map(big)).groupby([kl.key, kl.Variety]).median()
    for (key, variety), r in ratio.items():
        if variety in ("Big", "Small"):
            continue
        rows = ((df.state == "KL") & (df.key == key) & (df.Variety == variety)).values
        kind[rows] = "small" if r > 1.7 else "big" if r < 1.35 else ""
    return kind


def reject_reasons(df):
    """Label each bad row with the first rule it breaks. Good rows get an empty string."""
    lo, hi, modal = df.low, df.high, df.modal
    same = df.groupby(["date", "onion"]).modal
    usual, count = same.transform("median"), same.transform("size")
    far_off = (count >= 5) & ((modal < usual / 5) | (modal > usual * 5))
    return np.select(
        [lo.isna() | hi.isna() | modal.isna() | (lo <= 0) | (hi <= 0) | (modal <= 0),
         lo > hi, (modal < lo) | (modal > hi), far_off],
        ["missing or zero price", "lowest above highest", "price outside its own range", "over 5 times away from that day's price"], default="")


def main_variety(rows):
    """Use one variety if the market reports it on most days, so a change of mix cannot look like a price change."""
    total = rows.date.nunique()
    days = rows.groupby(["Variety", "Grade"]).date.nunique().sort_values(ascending=False)
    if days.iloc[0] >= 0.8 * total:
        return rows[(rows.Variety == days.index[0][0]) & (rows.Grade == days.index[0][1])]
    coloured = rows[rows.Variety != "White"]
    return coloured if coloured.date.nunique() >= 0.5 * total else rows


def clean(df):
    raw = len(df)
    df = df.drop_duplicates(["state", "key", "date", "Variety", "Grade", "low", "high", "modal"]).copy()
    unique = len(df)
    df["onion"] = onion_type(df)
    unclear = int((df.onion == "").sum())
    df = df[df.onion != ""].copy()
    df["reason"] = reject_reasons(df)
    rejected, good = df[df.reason != ""], df[df.reason == ""].copy()
    good["middle"] = (good.low == good.high) | (((good.low + good.high) / 2 - good.modal).abs() <= 1)

    daily, markets = [], {}
    newest = good.groupby("state").date.max()
    for (state, key, onion), rows in good.groupby(["state", "key", "onion"]):
        used = main_variety(rows)
        d = used.groupby("date").agg(price=("modal", "median"), low=("low", "min"), high=("high", "max"), middle=("middle", "mean")).reset_index()
        ident = f"{state.lower()}-{key}" + ("-small" if onion == "small" else "")
        d.insert(0, "id", ident)
        daily.append(d)
        last = rows.sort_values("date").iloc[-1]
        kind, label = N.kind_label(last.Market, state)
        spread = float(((d.high - d.low) / d.price).median())
        weak = []
        if kind == "wholesale" and d.middle.mean() > 0.5 and spread > WIDE:
            weak.append("middle")
        if (newest[state] - d.date.max()).days > STOPPED_DAYS:
            weak.append("stopped")
        markets[ident] = {
            "place": f"{state.lower()}-{key}", "name": N.show_name(last.Market, state), "state": state, "district": N.district_name(last.District),
            "kind": kind, "label": label, "onion": onion, "sourceNames": sorted({m.strip() for m in rows.Market}),
            "days": int(len(d)), "first": str(d.date.min().date()), "last": str(d.date.max().date()),
            "middleShare": round(float(d.middle.mean()), 3), "spread": round(spread, 3), "weak": weak,
        }
    summary = {
        "rawRows": raw, "duplicateRows": raw - unique, "unclearType": unclear, "rejectedRows": int(len(rejected)),
        "rejectedByReason": rejected.reason.value_counts().to_dict(), "goodRows": int(len(good)),
        "rawNames": int(df.groupby("state").Market.nunique().sum()), "markets": int(pd.Series([m["place"] for m in markets.values()]).nunique()),
        "firstDate": str(good.date.min().date()), "lastDate": str(good.date.max().date()),
        "rowsByState": good.state.value_counts().to_dict(),
        "rejectedExamples": rejected.sort_values("date").tail(8).assign(day=lambda t: t.date.dt.strftime("%d %b %Y"))[["State", "Market", "day", "Variety", "low", "high", "modal", "reason"]].to_dict("records"),
    }
    assert summary["duplicateRows"] + unclear + summary["rejectedRows"] + summary["goodRows"] == raw
    return pd.concat(daily, ignore_index=True), markets, summary


def main():
    daily, markets, summary = clean(load())
    OUT.mkdir(parents=True, exist_ok=True)
    daily.to_csv(OUT / "daily.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    (OUT / "markets.json").write_text(json.dumps({"summary": summary, "markets": markets}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "rejectedExamples"}, indent=1, ensure_ascii=False))
    for r in summary["rejectedExamples"]:
        print("  removed:", r)
    t = pd.DataFrame(markets.values())
    print(t.groupby(["state", "kind", "onion"]).agg(markets=("days", "size"), days=("days", "median"), enough=("days", lambda x: int((x >= 125).sum())),
                                                 middle=("middleShare", "median"), spread=("spread", "median"), weak=("weak", lambda w: sum(bool(x) for x in w))).to_string())


if __name__ == "__main__":
    main()
