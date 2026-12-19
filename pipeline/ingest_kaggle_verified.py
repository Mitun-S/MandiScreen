"""Ingest verified Kaggle Agmarknet datasets into clean, compact Zstd Parquet snapshots.

Reads locally extracted Kaggle files from gitignored `data/bulk/kaggle_raw/`:
  1. `adrianmcmahon/india-onion-tomato-potato-mandi-prices` (market-level daily 2023-2026):
     -> `data/parquet/market_panel_2023_2026.parquet` (Onion, Tomato, Potato across ALL 6 states!)
  2. `manishchopraa/indian-agriculture-dataset-2022-2026` (CC BY 4.0, state-level daily arrivals+prices):
     -> `data/parquet/state_supply_daily_2022_2026.parquet` (Onion, Tomato, Potato, Carrot across ALL 6 states!)

Zero fabrication: strictly distinguishes market-level prices from state-level aggregate arrivals/prices.
Cleans invalid prices, normalizes Keralam -> Kerala, maps canonical market slugs via `pipeline/names.py`.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "pipeline") not in sys.path:
    sys.path.insert(0, str(ROOT / "pipeline"))

import names as name_mod
from config import DATA_DIR, PARQUET_DIR, ensure_dirs

KAGGLE_RAW = DATA_DIR / "bulk" / "kaggle_raw"
TARGET_STATES = ("Tamil Nadu", "Kerala", "Keralam", "Karnataka", "Andhra Pradesh", "Telangana", "Maharashtra")


def ingest_market_panel() -> dict[str, Any]:
    src = KAGGLE_RAW / "adrianmcmahon__india-onion-tomato-potato-mandi-prices" / "mandi_prices_2023_2026.parquet"
    out = PARQUET_DIR / "market_panel_2023_2026.parquet"
    if not src.exists():
        return {"skipped": True, "reason": f"Missing {src}"}

    con = duckdb.connect()
    try:
        df = con.execute(
            f"""
            SELECT arrival_date, state, district, market, lower(commodity) AS crop,
                   variety, grade, min_price AS low, max_price AS high, modal_price AS price
            FROM read_parquet('{src.as_posix()}')
            WHERE state IN {TARGET_STATES}
              AND lower(commodity) IN ('onion', 'tomato', 'potato')
            """
        ).df()
    finally:
        con.close()

    raw_rows = len(df)
    df["state_code"] = df["state"].map(name_mod.STATES)
    df = df[df["state_code"].notna()].copy()
    df["date"] = pd.to_datetime(df["arrival_date"], errors="coerce")
    for col in ("low", "high", "price"):
        df[col] = pd.to_numeric(df[col], errors="coerce")

    valid = (
        df["date"].notna()
        & (df["price"] > 0)
        & (df["low"] > 0)
        & (df["high"] > 0)
        & (df["low"] <= df["high"])
        & (df["price"] >= df["low"] * 0.99)
        & (df["price"] <= df["high"] * 1.01)
    )
    df = df[valid].copy()
    # Filter extreme >5x same-day crop median outliers.
    day_med = df.groupby(["crop", "date"])["price"].transform("median")
    no_outlier = (df["price"] >= day_med / 5.0) & (df["price"] <= day_med * 5.0)
    df = df[no_outlier].copy()

    # Vectorize place slugging per unique (state_code, market) pair for speed!
    pairs = df[["state_code", "market"]].drop_duplicates()
    key_map = {
        (st, mk): f"{st.lower()}-{name_mod.market_key(str(mk), st)}"
        for st, mk in zip(pairs["state_code"], pairs["market"])
    }
    kind_map = {
        (st, mk): name_mod.kind_label(str(mk), st)[0]
        for st, mk in zip(pairs["state_code"], pairs["market"])
    }
    df["place"] = [key_map[(st, mk)] for st, mk in zip(df["state_code"], df["market"])]
    df["kind"] = [kind_map[(st, mk)] for st, mk in zip(df["state_code"], df["market"])]
    df["district"] = df["district"].astype(str).map(name_mod.district_name)

    # Aggregate daily median price per (crop, place, date) keeping big/small onion separate!
    df["onion_type"] = np.where((df["crop"] == "onion") & (df["variety"].astype(str).str.lower() == "small"), "small", "big")
    daily = (
        df.groupby(["crop", "state_code", "place", "onion_type", "kind", "district", "date"], as_index=False)
        .agg(price=("price", "median"), low=("low", "min"), high=("high", "max"), reports=("price", "size"))
        .rename(columns={"state_code": "state"})
    )
    daily["id"] = np.where(
        daily["crop"] == "onion",
        np.where(daily["onion_type"] == "small", daily["place"] + "-small", daily["place"]),
        daily["crop"] + "-" + daily["place"],
    )
    daily = daily[["id", "crop", "state", "place", "district", "kind", "onion_type", "date", "price", "low", "high", "reports"]]
    daily.to_parquet(out, index=False, compression="zstd")

    summary = {
        "raw_rows": raw_rows,
        "clean_daily_rows": len(daily),
        "rejected_or_merged": raw_rows - len(daily),
        "size_mb": round(out.stat().st_size / 1e6, 2),
        "by_crop_state": {
            f"{c}:{s}": int(n)
            for (c, s), n in daily.groupby(["crop", "state"]).size().items()
        },
        "markets_by_crop": {
            c: int(n) for c, n in daily.groupby("crop")["place"].nunique().items()
        },
        "date_min": str(daily["date"].min().date()),
        "date_max": str(daily["date"].max().date()),
    }
    return summary


def ingest_state_supply() -> dict[str, Any]:
    src = KAGGLE_RAW / "manishchopraa__indian-agriculture-dataset-2022-2026" / "merged_preprocessed_all_reports.csv"
    out = PARQUET_DIR / "state_supply_daily_2022_2026.parquet"
    if not src.exists():
        return {"skipped": True, "reason": f"Missing {src}"}

    con = duckdb.connect()
    try:
        df = con.execute(
            f"""
            SELECT "State" AS state, lower("Commodity") AS crop, "Date ISO" AS date_iso,
                   "Arrival Quantity" AS arrivals_tonnes, "Modal Price" AS modal_price
            FROM read_csv_auto('{src.as_posix()}', ignore_errors=true)
            WHERE "State" IN {TARGET_STATES}
              AND lower("Commodity") IN ('onion', 'tomato', 'potato', 'carrot')
            """
        ).df()
    finally:
        con.close()

    raw_rows = len(df)
    df["state"] = df["state"].map(name_mod.STATES)
    df["date"] = pd.to_datetime(df["date_iso"], errors="coerce")
    df["arrivals_tonnes"] = pd.to_numeric(df["arrivals_tonnes"], errors="coerce")
    df["modal_price"] = pd.to_numeric(df["modal_price"], errors="coerce")
    valid = df["state"].notna() & df["date"].notna() & (df["arrivals_tonnes"] > 0) & (df["modal_price"] > 0)
    df = df[valid].copy()
    agg = (
        df.groupby(["crop", "state", "date"], as_index=False)
        .agg(arrivals_tonnes=("arrivals_tonnes", "sum"), state_modal_price=("modal_price", "median"))
    )
    agg.to_parquet(out, index=False, compression="zstd")
    return {
        "raw_rows": raw_rows,
        "clean_state_days": len(agg),
        "size_mb": round(out.stat().st_size / 1e6, 2),
        "by_crop_state": {
            f"{c}:{s}": int(n)
            for (c, s), n in agg.groupby(["crop", "state"]).size().items()
        },
        "date_min": str(agg["date"].min().date()),
        "date_max": str(agg["date"].max().date()),
    }


def main() -> None:
    ensure_dirs()
    res = {
        "market_panel_2023_2026": ingest_market_panel(),
        "state_supply_daily_2022_2026": ingest_state_supply(),
    }
    (DATA_DIR / "kaggle_ingest_summary.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
