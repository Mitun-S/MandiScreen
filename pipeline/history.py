"""Ten years of onion prices, used only to train the AI. Nothing from this file is shown as a current price.

Source: Shelar, Hajare and Mangarule (2025), "A Comprehensive Spatio-Temporal Dataset for Agricultural Price Forecasting",
Mendeley Data, doi:10.17632/ds9jmxp9zy.1, CC BY 4.0. It was assembled from Agmarknet and has arrivals as well as prices.
Download the .parquet file from that page, then:

    python pipeline/history.py path/to/preprocessed_onion_2014_2024_prices_weather_events.parquet

The small cleaned result is already in data/history, so you only need this to rebuild it.
"""
import json
import sys
from pathlib import Path

import pandas as pd

import clean
import names as N

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "history"


def load(path):
    wanted = ["date", "state", "district", "market", "variety", "grade", "arrivals_tonnes", "min_price_rs_qtl", "max_price_rs_qtl", "modal_price_rs_qtl", "lat", "lon"]
    raw = pd.read_csv(path, usecols=lambda c: c in wanted) if str(path).endswith((".csv", ".csv.gz")) else pd.read_parquet(path, columns=wanted)
    raw = raw[raw.state.isin(N.STATES)].copy()
    df = pd.DataFrame({
        "State": raw.state, "Market": raw.market.astype(str), "District": raw.district.astype(str), "Variety": raw.variety.astype(str), "Grade": raw.grade.astype(str),
        "low": raw.min_price_rs_qtl, "high": raw.max_price_rs_qtl, "modal": raw.modal_price_rs_qtl, "date": pd.to_datetime(raw.date), "arrivals": raw.arrivals_tonnes, "lat": raw.lat, "lon": raw.lon,
    })
    df["state"] = df.State.map(N.STATES)
    df["key"] = [N.market_key(m, s) for m, s in zip(df.Market, df.state)]
    return df


def main():
    df = load(sys.argv[1])
    daily, markets, summary = clean.clean(df)
    place = df.state.str.lower() + "-" + df.key
    # The file repeats the market's total arrivals on every variety, so take the largest, not the sum.
    arrivals = df.assign(place=place).groupby(["place", "date"]).arrivals.max().rename("arrivals").reset_index()
    daily["place"] = daily.id.map(lambda i: markets[i]["place"])
    daily = daily.merge(arrivals, on=["place", "date"], how="left")[["id", "date", "price", "arrivals"]]
    # Markets with under a year of reports cannot be compared with their own past.
    enough = daily.groupby("id").date.transform("size") >= 250
    daily = daily[enough]
    where = df.assign(place=place).groupby("place")[["lat", "lon"]].first()
    keep = {i: {**{k: m[k] for k in ("place", "name", "state", "district", "kind", "onion")}, "lat": round(float(where.loc[m["place"], "lat"]), 4), "lon": round(float(where.loc[m["place"], "lon"]), 4)}
            for i, m in markets.items() if i in set(daily.id)}
    OUT.mkdir(parents=True, exist_ok=True)
    daily.to_csv(OUT / "onion_2014_2024.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    (OUT / "markets.json").write_text(json.dumps(keep, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{summary['rawRows']:,} rows in, {summary['rejectedRows']} impossible, {len(daily):,} market-days kept for {len(keep)} markets")
    t = pd.DataFrame(keep.values())
    print(t.groupby(["state", "kind", "onion"]).size().to_string())


if __name__ == "__main__":
    main()
