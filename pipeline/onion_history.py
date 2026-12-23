"""Bring in the full onion download (GitHub workflow "Download price history"), after checking it.

    python pipeline/onion_history.py path/to/folder     # holds <STATE>/onion.jsonl.gz and <STATE>/onion_fetch.json

Checks, per state, before anything is replaced:
  1. complete      the rows saved equal the total the feed itself reported, and no call failed
  2. agrees        on market-days we already held, the price is the same (within 1%)
Only when every state passes both does it write:
  data/raw/onion.csv.gz                          every report since SINCE, merged with the rows we already had
  data/raw/onion_feed_history.parquet            the whole download, for training and for rename_audit.py
  artifacts/reports/onion_history.json           the counts and the agreement, so completeness can be checked from git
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
import pack  # noqa: E402

SINCE = "2025-01-01"      # the training history ends in 2024, so nothing the model learned from is shown as new
MIN_AGREE = 0.98
WHOLE = ROOT / "data" / "raw" / "onion_feed_history.parquet"
REPORT = ROOT / "artifacts" / "reports" / "onion_history.json"
STATES = ("AP", "KA", "KL", "MH", "TN", "TS")


def read_state(folder: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    log = json.loads((folder / "onion_fetch.json").read_text(encoding="utf-8"))["by_state"]
    df = pd.read_json(folder / "onion.jsonl.gz", lines=True, dtype=False)[pack.COLUMNS].astype(str)
    return df, log


def day_prices(df: pd.DataFrame) -> pd.Series:
    """The middle price per market and day, on the names in force now."""
    st = df["State"].map(N.STATES)
    pairs = pd.DataFrame({"st": st, "m": df["Market"]}).drop_duplicates()
    key = {(s, m): f"{s.lower()}-{N.market_key(m, s)}" for s, m in zip(pairs.st, pairs.m)}
    place = [key[(s, m)] for s, m in zip(st, df["Market"])]
    return pd.to_numeric(df["Modal_Price"], errors="coerce").groupby([place, df["Arrival_Date"], df["Variety"]]).median()


def check(new: pd.DataFrame, log: dict[str, Any], held: pd.DataFrame) -> dict[str, Any]:
    both = pd.concat([day_prices(new), day_prices(held)], axis=1, join="inner").set_axis(["new", "held"], axis=1)
    days = pd.to_datetime(new["Arrival_Date"], format="%d/%m/%Y")
    total = sum(v.get("reported_total", 0) for v in log.values())
    return {"feedTotal": total, "rows": len(new), "failedCalls": sum(v.get("failed_calls", 1) for v in log.values()),
            "complete": len(new) == total and all(v["status"] == "COMPLETE" for v in log.values()),
            "sharedDays": len(both), "agree": round(float(((both.new / both.held - 1).abs() <= 0.01).mean()), 4) if len(both) else None,
            "heldDays": len(day_prices(held)), "first": str(days.min().date()), "last": str(days.max().date()), "markets": int(new["Market"].nunique())}


def main() -> int:
    folder = Path(sys.argv[1])
    held = pd.read_csv(pack.PACKED, dtype=str, keep_default_na=False)
    frames, report = [], {}
    for st in STATES:
        new, log = read_state(folder / st)
        report[st] = check(new, log, held[held["State"].map(N.STATES) == st])
        frames.append(new)
        print(st, report[st], flush=True)
    bad = [st for st, r in report.items() if not r["complete"] or (r["agree"] is not None and r["agree"] < MIN_AGREE)]
    if bad:
        print(f"Not switched: {', '.join(bad)} failed a check. Nothing was changed.", flush=True)
        return 1
    whole = pd.concat(frames, ignore_index=True)
    whole["date"] = pd.to_datetime(whole["Arrival_Date"], format="%d/%m/%Y")
    for c in pack.COLUMNS[-3:]:
        whole[c] = pd.to_numeric(whole[c], errors="coerce")
    whole.sort_values(["State", "Market", "date", "Variety", "Grade"], ignore_index=True).drop(columns="Arrival_Date").to_parquet(WHOLE, index=False, compression="zstd")
    recent = whole[whole["date"] >= SINCE]
    merged = pd.concat([held, recent[pack.COLUMNS].astype(str)], ignore_index=True)
    keep = pd.to_datetime(merged["Arrival_Date"], format="%d/%m/%Y") >= SINCE
    merged[keep].to_csv(pack.PACKED, index=False, compression={"method": "gzip", "mtime": 0})
    pack.main()  # one spelling per number, exact duplicates removed
    REPORT.write_text(json.dumps({"since": SINCE, "states": report}, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
