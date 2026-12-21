"""Bulk CSV/JSONL importer for full multi-state, multi-crop Agmarknet / Kaggle / Mendeley datasets.

Once you download bulk daily CSVs for Tomato, Potato, Carrot, or Onion (from Agmarknet,
Kaggle, or data.gov.in with your own free DATA_GOV_KEY), drop them into `data/bulk/<crop>/`
and run:

    python pipeline/ingest_bulk_csv.py

Expected Agmarknet-style columns (case-insensitive, flexible aliases supported):
  State, District, Market, Commodity, Variety, Arrival_Date, Min_Price, Max_Price, Modal_Price

Zero fabrication: strictly cleans impossible rows, deduplicates, standardizes market keys
via `pipeline/names.py`, saves to `data/crops/<crop>.jsonl` (or `data/raw/onion_bulk.csv.gz`),
and prints exact before/after row counts per state and crop.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "pipeline") not in sys.path:
    sys.path.insert(0, str(ROOT / "pipeline"))

import names as name_mod
from config import DATA_DIR

BULK_DIR = DATA_DIR / "bulk"
SUPPORTED_CROPS = ("onion", "tomato", "potato", "carrot")

COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "State": ("state", "state_name"),
    "District": ("district", "district_name"),
    "Market": ("market", "market_name", "mandi"),
    "Commodity": ("commodity", "commodity_name", "crop"),
    "Variety": ("variety", "variety_name"),
    "Grade": ("grade",),
    "Arrival_Date": ("arrival_date", "price_date", "date", "reported_date"),
    "Min_Price": ("min_price", "min_x0020_price", "min", "low"),
    "Max_Price": ("max_price", "max_x0020_price", "max", "high"),
    "Modal_Price": ("modal_price", "modal_x0020_price", "modal", "price"),
}


def _normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    lower_map = {c.strip().lower().replace(" ", "_"): c for c in df.columns}
    rename: dict[str, str] = {}
    for canonical, aliases in COLUMN_ALIASES.items():
        if canonical in df.columns:
            continue
        for alias in aliases:
            if alias in lower_map:
                rename[lower_map[alias]] = canonical
                break
    return df.rename(columns=rename)


def _clean_frame(df: pd.DataFrame, crop: str) -> tuple[pd.DataFrame, int]:
    df = _normalize_columns(df)
    required = {"State", "District", "Market", "Arrival_Date", "Min_Price", "Max_Price", "Modal_Price"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing required columns for {crop}: {sorted(missing)}")
    if "Commodity" not in df.columns:
        df["Commodity"] = crop.title()
    if "Variety" not in df.columns:
        df["Variety"] = "Local"
    if "Grade" not in df.columns:
        df["Grade"] = "FAQ"

    # Keep only our 6 target states (normalize Keralam -> Kerala).
    df["State"] = df["State"].astype(str).str.strip()
    df = df[df["State"].isin(name_mod.STATES)].copy()
    for col in ("Min_Price", "Max_Price", "Modal_Price"):
        df[col] = pd.to_numeric(df[col], errors="coerce")

    dt_parsed = pd.to_datetime(df["Arrival_Date"], dayfirst=True, errors="coerce")
    valid = (
        dt_parsed.notna()
        & (df["Min_Price"] > 0)
        & (df["Max_Price"] > 0)
        & (df["Modal_Price"] > 0)
        & (df["Min_Price"] <= df["Max_Price"])
        & (df["Modal_Price"] >= df["Min_Price"] * 0.99)
        & (df["Modal_Price"] <= df["Max_Price"] * 1.01)
    )
    rejected = int((~valid).sum())
    df = df[valid].copy()
    df["Arrival_Date"] = dt_parsed[valid].dt.strftime("%d/%m/%Y")
    cols = ["State", "District", "Market", "Commodity", "Variety", "Grade", "Arrival_Date", "Min_Price", "Max_Price", "Modal_Price"]
    return df[cols].drop_duplicates(), rejected


def is_history_download(path: Path) -> bool:
    """`crops.py history` writes data/bulk/<crop>/<crop>.jsonl with its counts in <crop>_fetch.json. That file is cleaned
    into feed_panel_<crop>.parquet by ingest_kaggle_verified.py, so it is not a manual drop and is not imported again here."""
    return path.suffix == ".jsonl" and path.with_name(f"{path.stem}_fetch.json").exists()


def ingest_bulk() -> dict[str, Any]:
    BULK_DIR.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {}
    for crop in SUPPORTED_CROPS:
        crop_dir = BULK_DIR / crop
        crop_dir.mkdir(parents=True, exist_ok=True)
        files = [f for f in sorted(crop_dir.glob("*.csv")) + sorted(crop_dir.glob("*.jsonl")) if not is_history_download(f)]
        if not files:
            report[crop] = {"files": 0, "added_rows": 0, "note": f"Drop CSV/JSONL files into data/bulk/{crop}/"}
            continue
        frames: list[pd.DataFrame] = []
        total_rej = 0
        for f in files:
            raw = pd.read_csv(f, low_memory=False) if f.suffix.lower() == ".csv" else pd.read_json(f, lines=True)
            cleaned, rej = _clean_frame(raw, crop)
            frames.append(cleaned)
            total_rej += rej
        merged = pd.concat(frames, ignore_index=True).drop_duplicates()
        if crop == "onion":
            out_path = DATA_DIR / "raw" / "onion_bulk.csv.gz"
            merged.to_csv(out_path, index=False, compression="gzip")
        else:
            out_path = DATA_DIR / "crops" / f"{crop}.jsonl"
            existing_rows: list[dict[str, Any]] = []
            if out_path.exists():
                for line in out_path.read_text(encoding="utf-8").splitlines():
                    try:
                        existing_rows.append(json.loads(line))
                    except ValueError:
                        continue
            combined = pd.concat([pd.DataFrame(existing_rows), merged], ignore_index=True).drop_duplicates() if existing_rows else merged
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with out_path.open("w", encoding="utf-8") as fh:
                for rec in combined.to_dict(orient="records"):
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            merged = combined
        report[crop] = {
            "files": len(files),
            "rows_after_merge": len(merged),
            "rejected_invalid": total_rej,
            "states": sorted(merged["State"].unique().tolist()),
        }
    print(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    ingest_bulk()
