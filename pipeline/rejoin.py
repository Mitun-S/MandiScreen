"""Bring data already on disk up to date with names.SAME_PLACE, so a renamed market becomes one market everywhere.

    python pipeline/rejoin.py

New downloads go through names.market_key and need nothing. These files were keyed when an older list was in force:
  data/parquet/feed_panel_*.parquet, market_panel_2023_2026.parquet   daily prices per market
  data/history/onion_2014_2024.csv.gz + markets.json                  onion training history
  data/clean/places.json, data/names/*.json                           positions and local names

On a day when both names reported, the middle of the two prices is kept (rename_audit.py joins only names whose prices agree).
Safe to run twice: with nothing left to join, no file is touched.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import names as N  # noqa: E402
from config import PARQUET_DIR  # noqa: E402

PANELS = ("feed_panel_onion", "feed_panel_tomato", "feed_panel_potato", "feed_panel_carrot", "market_panel_2023_2026")
HISTORY = ROOT / "data" / "history"


def join_panel(df: pd.DataFrame) -> pd.DataFrame:
    """One row per market and day under the names in force now. Markets that were not renamed keep their rows as they are."""
    place = N.rejoin(df["place"])
    mixed = {f"{st.lower()}-{key}" for st, keys in N.TWO_YARDS.items() for key in keys}
    place = place.where(~(place.isin(mixed) & df["kind"].eq("farmers")), place + N.RYTHU)  # a farmers' market filed under the wholesale yard
    touched = place.isin(set(place[place != df["place"]]))
    if not (place != df["place"]).any():
        return df
    part = df[touched].assign(place=place[touched])
    small = part["onion_type"].eq("small") & part["crop"].eq("onion")
    part["id"] = part["place"].where(part["crop"] == "onion", part["crop"] + "-" + part["place"]) + small.map({True: "-small", False: ""})
    part = part.sort_values(["id", "date"])
    # The market's newest district and kind describe all of it.
    for col in ("district", "kind"):
        part[col] = part["id"].map(part.groupby("id")[col].last())
    keys = ["id", "crop", "state", "place", "district", "kind", "onion_type", "date"]
    joined = part.groupby(keys, as_index=False).agg(price=("price", "median"), low=("low", "min"), high=("high", "max"), reports=("reports", "sum"))
    return pd.concat([df[~touched], joined[df.columns]], ignore_index=True).sort_values(["id", "date"], ignore_index=True)


def join_keys(table: dict[str, Any]) -> dict[str, Any]:
    """Rename a {place: value} table. The value stored under the current name wins over the old name's."""
    now = dict(zip(table, N.rejoin(pd.Series(list(table), dtype=object))))
    out = {now[k]: v for k, v in table.items() if now[k] != k}
    out.update({k: v for k, v in table.items() if now[k] == k})
    return out


def join_history() -> int:
    """The onion training history. Joined names share a yard, so arrivals (the market's total) take the larger figure."""
    meta = json.loads((HISTORY / "markets.json").read_text(encoding="utf-8"))
    now = dict(zip(meta, N.rejoin(pd.Series([m["place"] for m in meta.values()], dtype=object))))
    moved = {i for i, m in meta.items() if now[i] != m["place"]}
    if not moved:
        return 0
    ids = {i: now[i] + ("-small" if m["onion"] == "small" else "") for i, m in meta.items()}
    daily = pd.read_csv(HISTORY / "onion_2014_2024.csv.gz", parse_dates=["date"])
    daily["id"] = daily["id"].map(ids)
    daily = daily.groupby(["id", "date"], as_index=False).agg(price=("price", "median"), arrivals=("arrivals", "max"))
    new = {}
    for i, m in meta.items():
        if i not in moved:
            new[ids[i]] = m
    for i in sorted(moved):
        name = N.SHOW.get(meta[i]["state"], {}).get(now[i].split("-", 1)[1]) or now[i].split("-", 1)[1].replace("-", " ").title()
        new.setdefault(ids[i], {**meta[i], "place": now[i], "name": name})
    daily.to_csv(HISTORY / "onion_2014_2024.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    (HISTORY / "markets.json").write_text(json.dumps(new, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
    return len(moved)


def main() -> None:
    for name in PANELS:
        path = PARQUET_DIR / f"{name}.parquet"
        if not path.exists():
            continue
        old = pd.read_parquet(path)
        new = join_panel(old)
        if new is not old:
            new.to_parquet(path, index=False, compression="zstd")
        print(f"{name}: {old['id'].nunique()} -> {new['id'].nunique()} markets, {len(old):,} -> {len(new):,} market-days", flush=True)
    print("onion history: joined", join_history(), "old names", flush=True)
    for path in [ROOT / "data/clean/places.json", *sorted((ROOT / "data/names").glob("*.json"))]:
        old_t = json.loads(path.read_text(encoding="utf-8"))
        new_t = join_keys(old_t)
        if new_t.keys() != old_t.keys():
            path.write_text(json.dumps(new_t, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
            print(f"{path.name}: {len(old_t)} -> {len(new_t)} entries", flush=True)


if __name__ == "__main__":
    main()
