"""Dataset registry: every dataset MandiScreen uses, its licence, hash, size, date range and the code that consumes it.

    python pipeline/datasets.py        # writes artifacts/dataset_registry.json

The registry is the evidence for "all datasets are used": tests/test_datasets.py fails if a registered dataset
has no consumer in the code, or if a dataset sitting in data/bulk/kaggle_raw is not registered.

It also runs one cross-source check: the deliberately messy Kaggle file (arunkumargiri, 811k rows with missing
names and prices) is cleaned with our own rules and compared, market-day by market-day, with the 2023-2026 panel.
It is never used for training, because its corruption is artificial.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import names as name_mod  # noqa: E402

OUT = ROOT / "artifacts" / "dataset_registry.json"
KAGGLE_RAW = ROOT / "data" / "bulk" / "kaggle_raw"
MESSY = KAGGLE_RAW / "arunkumargiri__indian-agricultural-mandi-prices-20232025" / "Agriculture_price_dataset_unclean_full_more_messy.csv"
CROPS = {"onion": "onion", "tomato": "tomato", "potato": "potato", "carrot": "carrot"}


@dataclass(frozen=True)
class Dataset:
    id: str
    path: str  # repo-relative
    licence: str
    source: str
    consumers: tuple[tuple[str, str], ...]  # (repo-relative file, token that proves it reads this dataset)
    date_sql: str | None = None  # duckdb expression for (min, max) of the date column, if any
    optional: bool = False  # True when the file is supplied by the owner (absence = BLOCKED, not failure)
    kaggle_dir: str | None = None
    notes: str = ""
    tags: tuple[str, ...] = field(default_factory=tuple)


DATASETS: tuple[Dataset, ...] = (
    Dataset("agmarknet_onion_daily", "data/raw/onion.csv.gz", "Government Open Data Licence - India",
            "data.gov.in resource 35985678 (Variety-wise Daily Market Prices)",
            (("pipeline/clean.py", "onion.csv.gz"), ("pipeline/newest.py", "onion.csv.gz"))),
    Dataset("agmarknet_onion_history", "data/raw/onion_feed_history.parquet", "Government Open Data Licence - India",
            "data.gov.in resource 35985678, whole onion history since 2001, checked against the feed's own totals (artifacts/reports/onion_history.json)",
            (("pipeline/rename_audit.py", "onion_feed_history.parquet"), ("pipeline/onion_history.py", "onion_feed_history.parquet"))),
    Dataset("onion_training_2014_2024", "data/history/onion_training.parquet", "Government Open Data Licence - India; arrivals CC BY 4.0",
            "agmarknet_onion_history cleaned by today's rules, with the Mendeley dataset's arrivals (pipeline/onion_history.py)",
            (("pipeline/db.py", "onion_training.parquet"),), date_sql="parquet:data/history/onion_training.parquet:date"),
    Dataset("agmarknet_crops_daily", "data/crops/tomato.jsonl", "Government Open Data Licence - India",
            "data.gov.in resource 35985678 (tomato, potato, carrot; also data/crops/potato.jsonl, carrot.jsonl)",
            (("pipeline/crops.py", "def fetch_days"), ("pipeline/ingest_kaggle_verified.py", "def merge_recent_days"))),
    *(Dataset(f"agmarknet_{c}_history", f"data/bulk/{c}/{c}.jsonl", "Government Open Data Licence - India",
              f"data.gov.in resource 35985678, every {c} row for the six states (pipeline/crops.py history)",
              (("pipeline/crops.py", "def fetch_history"), ("pipeline/ingest_kaggle_verified.py", "feed_panel_"), ("pipeline/crop_publish.py", f"feed_panel_{c}")),
              date_sql=f"parquet:data/parquet/feed_panel_{c}.parquet:date", optional=True,
              notes="Bulk download kept out of git; its cleaned panel data/parquet/feed_panel_<crop>.parquet is tracked.")
      for c in ("tomato", "potato", "carrot")),
    Dataset("mendeley_onion_history_2014_2024", "data/history/onion_2014_2024.csv.gz", "CC BY 4.0",
            "Mendeley Data doi:10.17632/ds9jmxp9zy.1", (("pipeline/history.py", "onion_2014_2024.csv.gz"), ("pipeline/onion_history.py", "onion_2014_2024.csv.gz"), ("pipeline/arrivals.py", "onion_2014_2024.csv.gz")),
            notes="Gives the training history its daily arrivals; the prices come from the government feed."),
    Dataset("kaggle_market_panel_2023_2026", "data/bulk/kaggle_raw/adrianmcmahon__india-onion-tomato-potato-mandi-prices/mandi_prices_2023_2026.parquet",
            "Kaggle dataset licence (see dataset page); Agmarknet-derived", "kaggle.com/datasets/adrianmcmahon/india-onion-tomato-potato-mandi-prices",
            (("pipeline/ingest_kaggle_verified.py", "mandi_prices_2023_2026"), ("pipeline/crop_publish.py", "market_panel_2023_2026")),
            date_sql="parquet:data/parquet/market_panel_2023_2026.parquet:date", optional=True,
            kaggle_dir="adrianmcmahon__india-onion-tomato-potato-mandi-prices"),
    Dataset("kaggle_state_supply_2022_2026", "data/bulk/kaggle_raw/manishchopraa__indian-agriculture-dataset-2022-2026/merged_preprocessed_all_reports.csv",
            "CC BY 4.0", "kaggle.com/datasets/manishchopraa/indian-agriculture-dataset-2022-2026",
            (("pipeline/ingest_kaggle_verified.py", "merged_preprocessed_all_reports"), ("pipeline/crop_publish.py", "state_supply_daily_2022_2026")),
            date_sql="parquet:data/parquet/state_supply_daily_2022_2026.parquet:date", optional=True,
            kaggle_dir="manishchopraa__indian-agriculture-dataset-2022-2026"),
    Dataset("kaggle_messy_mandi_2023_2025", MESSY.relative_to(ROOT).as_posix(), "Kaggle dataset licence (see dataset page)",
            "kaggle.com/datasets/arunkumargiri/indian-agricultural-mandi-prices-20232025",
            (("pipeline/datasets.py", "Agriculture_price_dataset_unclean_full_more_messy"),), optional=True,
            kaggle_dir="arunkumargiri__indian-agricultural-mandi-prices-20232025",
            notes="Artificially corrupted copy of Agmarknet; used only as a cleaning benchmark and cross-source check, never for training."),
    Dataset("state_board_arrivals", "data/arrivals/arrivals.csv", "Public state board pages (MSAMB, Krishi Marata Vahini, TS)",
            "Maharashtra, Karnataka and Telangana agricultural marketing boards", (("pipeline/arrivals.py", "arrivals.csv"), ("pipeline/db.py", "arrivals"))),
    Dataset("open_meteo_weather", "data/clean/weather_full.json.gz", "CC BY 4.0 (Open-Meteo ERA5 archive)", "open-meteo.com archive API",
            (("pipeline/fetch_weather_full.py", "weather_full.json.gz"), ("pipeline/db.py", "weather_full"))),
    Dataset("open_meteo_rain_recent", "data/clean/rain.json", "CC BY 4.0 (Open-Meteo)", "open-meteo.com forecast API (recent rain)",
            (("pipeline/rain.py", "rain.json"), ("pipeline/train_eval.py", "rain.json"))),
    Dataset("onion_policy_regimes", "pipeline/config.py", "Government notifications (DGFT, Ministry of Finance)",
            "DGFT notifications and MoF customs notifications 2023-2025", (("pipeline/db.py", "ONION_POLICY_REGIMES"), ("pipeline/features.py", "policy_regime"))),
    Dataset("enam_mandi_list", "data/raw/enam_mandis.csv", "Government Open Data Licence - India",
            "data.gov.in 3b13a9de-bbcf-4408-8096-d93e8ab3e950 (e-NAM mandi names, Sept 2016; Ministry of Agriculture), via pipeline/enam.py",
            (("pipeline/enam.py", "enam_mandis.csv"), ("pipeline/db.py", "enam_mandis.csv"), ("pipeline/train_eval.py", "enam_mandis.csv")),
            notes="enam.gov.in itself answers every address with one fallback page (checked 2026-12-20 and 2026-12-21), so the Ministry's "
                  "lists on data.gov.in are used. Only Telangana (44) and Andhra Pradesh (12) markets are named; unlisted markets stay unknown."),
    Dataset("enam_state_counts", "data/raw/enam_state_counts.csv", "Government Open Data Licence - India",
            "data.gov.in a5803bc1-f194-48be-a916-74a0406de068 (mandis on e-NAM per state, 31-10-2024)",
            (("pipeline/enam.py", "enam_state_counts.csv"), ("pipeline/train_eval.py", "enam_state_counts.csv"))),
    Dataset("market_places", "data/clean/places.json", "OpenStreetMap Nominatim (ODbL) + TN marketing board", "geocoded market positions",
            (("pipeline/places.py", "places.json"), ("pipeline/score.py", "places.json"))),
    Dataset("local_names", "data/names/tn.json", "Team-made (state marketing board spellings) + OpenStreetMap (ODbL)", "data/names/*.json for 6 states: checked positions and names in the state's language",
            (("pipeline/score.py", "data/names"), ("pipeline/crop_publish.py", "names"), ("pipeline/places.py", "data/names"))),
    Dataset("feed_names", "data/clean/feed_names.json", "Government Open Data Licence - India", "the feed's newest spelling of each market, via pipeline/feed_names.py",
            (("pipeline/crop_publish.py", "feed_names.json"),)),
    Dataset("districts", "data/districts.json", "Team-made from Census district names", "district lookup",
            (("pipeline/score.py", "districts.json"),)),
    Dataset("state_outlines", "web/public/data/states.json", "Natural Earth (public domain)", "naturalearthdata.com admin-1",
            (("web/src/MapPage.tsx", "states.json"),)),
)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def count_rows(path: Path) -> int | None:
    name = path.name.lower()
    if name.endswith(".parquet"):
        return int(duckdb.execute(f"SELECT count(*) FROM read_parquet('{path.as_posix()}')").fetchall()[0][0])
    if name.endswith(".csv.gz"):
        with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:
            return max(sum(1 for _ in f) - 1, 0)
    if name.endswith(".csv"):
        with path.open("rb") as f:
            return max(sum(1 for _ in f) - 1, 0)
    if name.endswith(".jsonl"):
        with path.open("rb") as f:
            return sum(1 for _ in f)
    return None


def date_range(spec: str | None) -> str | None:
    if not spec or not spec.startswith("parquet:"):
        return None
    _, rel, col = spec.split(":")
    p = ROOT / rel
    if not p.exists():
        return None
    lo, hi = duckdb.execute(f"SELECT min({col}), max({col}) FROM read_parquet('{p.as_posix()}')").fetchall()[0]
    return f"{str(lo)[:10]} to {str(hi)[:10]}"


def consumer_ok(file: str, token: str) -> bool:
    p = ROOT / file
    return p.exists() and token in p.read_text(encoding="utf-8", errors="replace")


def messy_cross_check() -> dict[str, Any]:
    """Clean the messy file with our own rules and compare modal prices with the 2023-2026 market panel."""
    panel = ROOT / "data" / "parquet" / "market_panel_2023_2026.parquet"
    if not MESSY.exists() or not panel.exists():
        return {"status": "BLOCKED", "reason": "messy file or market panel not present"}
    con = duckdb.connect()
    raw = con.sql(
        f"SELECT * FROM read_csv_auto('{MESSY.as_posix()}', all_varchar=true, ignore_errors=true)"
    ).df()
    funnel: dict[str, int] = {"rows_in": len(raw)}
    raw.columns = [c.strip().lower().replace(" ", "_") for c in raw.columns]
    raw["state_std"] = raw["state"].fillna("").str.strip().str.title().replace({"Keralam": "Kerala"})
    raw["st"] = raw["state_std"].map(name_mod.STATES)
    df = raw[raw["st"].notna()].copy()
    funnel["in_our_6_states"] = len(df)
    df["crop"] = df["commodity"].fillna("").str.strip().str.lower().map(CROPS)
    df = df[df["crop"].notna()]
    funnel["our_4_crops"] = len(df)
    df = df[df["market_name"].fillna("").str.strip() != ""]
    funnel["market_name_present"] = len(df)
    df["modal"] = pd.to_numeric(df["modal_price"].str.replace(",", "", regex=False), errors="coerce")
    df = df[(df["modal"] > 0) & (df["modal"] < 200_000)]
    funnel["valid_modal_price"] = len(df)
    df["date"] = pd.to_datetime(df["price_date"], format="%d/%m/%Y", errors="coerce")
    alt = pd.to_datetime(df["price_date"], format="%m/%d/%Y", errors="coerce")
    df["date"] = df["date"].fillna(alt)
    df = df[df["date"].notna()]
    funnel["valid_date"] = len(df)
    pairs = df[["st", "market_name"]].drop_duplicates()
    key = {(s, m): f"{s.lower()}-{name_mod.market_key(str(m).strip(), s)}" for s, m in zip(pairs["st"], pairs["market_name"])}
    df["place"] = [key[(s, m)] for s, m in zip(df["st"], df["market_name"])]
    df = df.groupby(["crop", "place", "date"], as_index=False)["modal"].median()
    funnel["market_days_after_dedup"] = len(df)
    con.register("messy", df)
    joined = con.sql(
        f"""SELECT m.crop, m.modal, p.price FROM messy m
            JOIN (SELECT crop, place, CAST(date AS DATE) AS date, median(price) AS price
                  FROM read_parquet('{panel.as_posix()}') GROUP BY 1, 2, 3) p
            ON p.crop = m.crop AND p.place = m.place AND p.date = CAST(m.date AS DATE)"""
    ).df()
    out: dict[str, Any] = {"status": "MEASURED", "cleaning_funnel": funnel, "matched_market_days": len(joined)}
    if len(joined):
        rel = (joined["modal"] - joined["price"]).abs() / joined["price"]
        out["agree_within_2pct"] = round(float((rel <= 0.02).mean()), 4)
        out["agree_within_10pct"] = round(float((rel <= 0.10).mean()), 4)
        out["by_crop"] = {c: {"n": int(len(g)), "agree_within_2pct": round(float(((g["modal"] - g["price"]).abs() / g["price"] <= 0.02).mean()), 4)}
                          for c, g in joined.groupby("crop")}
    return out


def build(hash_large: bool = True) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for d in DATASETS:
        p = ROOT / d.path
        present = p.exists()
        entry: dict[str, Any] = {
            "id": d.id, "path": d.path, "licence": d.licence, "source": d.source, "present": present,
            "status": "PRESENT" if present else ("BLOCKED" if d.optional else "MISSING"),
            "consumers": [f for f, _ in d.consumers],
            "consumers_verified": all(consumer_ok(f, t) for f, t in d.consumers),
            "notes": d.notes,
        }
        if present and p.is_file():
            big = p.stat().st_size > 50_000_000
            entry["bytes"] = p.stat().st_size
            entry["sha256"] = sha256(p) if (hash_large or not big) else None
            entry["rows"] = count_rows(p)
            entry["range"] = date_range(d.date_sql)
        rows.append(entry)
    registered_dirs = {d.kaggle_dir for d in DATASETS if d.kaggle_dir}
    on_disk = sorted(x.name for x in KAGGLE_RAW.iterdir() if x.is_dir()) if KAGGLE_RAW.exists() else []
    report = {
        "datasets": rows,
        "unregistered_kaggle_dirs": [x for x in on_disk if x not in registered_dirs],
        "cross_checks": {"kaggle_messy_vs_market_panel": messy_cross_check()},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8", newline="\n")
    return report


if __name__ == "__main__":
    r = build()
    for d in r["datasets"]:
        print(f"{d['status']:8} {d['id']:34} rows={d.get('rows')} consumers_ok={d['consumers_verified']}")
    print("unregistered:", r["unregistered_kaggle_dirs"])
    print("cross-check:", json.dumps(r["cross_checks"])[:600])
