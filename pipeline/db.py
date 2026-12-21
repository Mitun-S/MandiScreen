"""Build Layer-3 storage layer: Parquet snapshots + DuckDB OLAP + SQLite WAL app state.

Zero fabricated data: loads ONLY verified datasets inside data/:
  - data.gov.in Agmarknet daily prices (onion, tomato, potato, carrot)
  - Mendeley Data 2014-2024 historical onion panel WITH daily arrivals (CC BY 4.0)
  - Official daily arrivals from KA (Krishi Marata Vahini), MH (MSAMB), TS (TG Marketing)
  - Open-Meteo 14-day rainfall cache (data/clean/rain.json)
  - Verified Indian onion policy regimes (export duty, MEP, export ban; NO statutory MSP)

Key accuracy & bug fixes:
  1. Properly joins state marketing board arrivals via `arrivals.match()` (price-tuple matching
     handles Marathi/regional spellings!) + fallback slug matching — no silent all-NaN arrivals.
  2. Joins real 14-day causal rainfall (`rain_14d_mm`) into `onion_daily` where coordinates exist.
  3. Builds normalized `crop_daily` table across ALL 4 crops (onion, tomato, potato, carrot).
  4. Adds data-quality guards: `overnight_spike` (>=25% 1-day jump), `variety_mismatch`
     (>=30% persistent small-onion gap or >=45% general gap), `is_midpoint_market` (e.g. Pune).
  5. Enforces strict DuckDB data-integrity assertions + writes `data/data_audit.json`.
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "pipeline") not in sys.path:
    sys.path.insert(0, str(ROOT / "pipeline"))

import arrivals as arr_mod
import clean as clean_mod
import names as name_mod
import screen as legacy_s
from config import (
    DATA_DIR,
    DUCKDB_PATH,
    ONION_POLICY_REGIMES,
    OVERNIGHT_SPIKE_PCT,
    PARQUET_DIR,
    SQLITE_PATH,
    VARIETY_MISMATCH_GAP,
    ensure_dirs,
    policy_regime_for_date,
)

CROPS = ("onion", "tomato", "potato", "carrot")


def init_sqlite(db_path: Path = SQLITE_PATH) -> None:
    """Create crash-safe SQLite WAL transactional database for live app writes."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                market_id TEXT NOT NULL,
                useful INTEGER NOT NULL CHECK (useful IN (0, 1)),
                client_hash TEXT NOT NULL,
                day TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(market_id, client_hash, day)
            );
            CREATE TABLE IF NOT EXISTS crowd_offers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                market_id TEXT NOT NULL,
                crop TEXT NOT NULL,
                offered_price_quintal REAL NOT NULL CHECK (offered_price_quintal > 0 AND offered_price_quintal < 50000),
                role TEXT NOT NULL CHECK (role IN ('sell', 'buy')),
                note TEXT,
                client_hash TEXT NOT NULL,
                day TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ingestion_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                as_of TEXT NOT NULL,
                rows_loaded INTEGER NOT NULL,
                status TEXT NOT NULL,
                notes TEXT,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_feedback_market ON feedback(market_id);
            CREATE INDEX IF NOT EXISTS idx_offers_market ON crowd_offers(market_id, day);
            """
        )
        conn.commit()
    finally:
        conn.close()


def _join_official_arrivals(onion_full: pd.DataFrame, onion_markets: dict[str, dict[str, Any]]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Match state-board daily arrivals (KA, MH, TS) to our canonical market places & dates."""
    arr_path = DATA_DIR / "arrivals" / "arrivals.csv"
    stats: dict[str, Any] = {"source_rows": 0, "matched_markets": 0, "joined_daily_rows": 0, "cross_check_same_rate": None, "by_state": {}}
    if not arr_path.exists():
        onion_full["arrivals"] = np.nan
        return onion_full, stats

    arr_df = pd.read_csv(arr_path, parse_dates=["date"])
    arr_df = arr_df[arr_df["tonnes"].notna() & (arr_df["tonnes"] > 0)].copy()
    stats["source_rows"] = len(arr_df)

    # Primary match: exact price-tuple match via arrivals.match() (solves Marathi/variant spellings!).
    ours_raw = clean_mod.load()
    pairs = arr_mod.match(arr_df, ours_raw)
    stats["matched_markets"] = len(pairs)
    matched_arr = arr_df.merge(pairs[["state", "market", "key"]], on=["state", "market"], how="inner")

    # Secondary fallback for any unmatched ASCII market names in KA/TS/MH.
    unmatched = arr_df.merge(pairs[["state", "market"]], on=["state", "market"], how="left", indicator=True)
    unmatched = unmatched[unmatched["_merge"] == "left_only"].drop(columns=["_merge"]).copy()
    if not unmatched.empty:
        valid_keys = {(m["state"], name_mod.market_key(m["name"], m["state"])) for m in onion_markets.values()}
        unmatched["key"] = [name_mod.market_key(str(m), str(st)) for m, st in zip(unmatched["market"], unmatched["state"])]
        fb = unmatched[[((st, k) in valid_keys) for st, k in zip(unmatched["state"], unmatched["key"])]]
        if not fb.empty:
            matched_arr = pd.concat([matched_arr, fb], ignore_index=True)

    # Cross-check modal price agreement against data.gov.in (<=1% tolerance).
    our_prices = ours_raw.groupby(["state", "key", "date"])["modal"].agg(list)
    checks = []
    for r in matched_arr.itertuples():
        if r.modal and r.modal > 0 and (r.state, r.key, r.date) in our_prices.index:
            ok = min(abs(x / r.modal - 1.0) for x in our_prices[(r.state, r.key, r.date)]) <= 0.01
            checks.append((r.state, ok))
    if checks:
        chk_df = pd.DataFrame(checks, columns=["state", "same"])
        stats["cross_check_compared"] = len(chk_df)
        stats["cross_check_same_rate"] = round(float(chk_df["same"].mean()), 4)
        stats["by_state"] = {
            st: {"compared": len(g), "same_rate": round(float(g["same"].mean()), 4)}
            for st, g in chk_df.groupby("state")
        }

    # Aggregate tonnes per (place, date) and join cleanly to onion_full (big onion primary series).
    matched_arr["place"] = matched_arr["state"].str.lower() + "-" + matched_arr["key"]
    arr_agg = matched_arr.groupby(["place", "date"], as_index=False)["tonnes"].sum().rename(columns={"tonnes": "arrivals"})
    id_to_place = {k: v["place"] for k, v in onion_markets.items()}
    id_to_onion = {k: v["onion"] for k, v in onion_markets.items()}
    tmp = onion_full.copy()
    tmp["_place"] = tmp["id"].map(id_to_place)
    tmp["_onion"] = tmp["id"].map(id_to_onion)
    tmp = tmp.merge(arr_agg, left_on=["_place", "date"], right_on=["place", "date"], how="left").drop(columns=["_place", "place"])
    # Do not assign big-onion arrivals to small-onion series.
    tmp.loc[tmp["_onion"] != "big", "arrivals"] = np.nan
    tmp = tmp.drop(columns=["_onion"])
    stats["joined_daily_rows"] = int(tmp["arrivals"].notna().sum())
    return tmp, stats


def _attach_weather_controls(
    df: pd.DataFrame,
    markets: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    rain_fallback: dict[str, dict[str, float]],
) -> tuple[pd.DataFrame, str]:
    """Attach strictly causal 14-day rainfall & 7-day temperature controls.

    Prefers full 2025-2026 Open-Meteo Archive cache (`data/clean/weather_full.json.gz`),
    falling back to `data/clean/rain.json` (32-day rain-only) if absent.
    """
    weather_full_path = DATA_DIR / "clean" / "weather_full.json.gz"
    rain_out = np.full(len(df), np.nan, dtype=np.float64)
    tmax_out = np.full(len(df), np.nan, dtype=np.float64)
    trange_out = np.full(len(df), np.nan, dtype=np.float64)

    id_coord: dict[str, str] = {}
    for ident, m in markets.items():
        pl = places.get(m["place"])
        if pl:
            id_coord[ident] = f"{round(pl['lat'], 2)},{round(pl['lon'], 2)}"

    date_strs = df["date"].dt.strftime("%Y-%m-%d").to_numpy()
    ids = df["id"].to_numpy()

    if weather_full_path.exists():
        with gzip.open(weather_full_path, "rt", encoding="utf-8") as fh:
            wblob = json.load(fh)
        w_dates = wblob.get("dates", [])
        date_to_idx = {d: i for i, d in enumerate(w_dates)}
        grid_map: dict[str, str] = wblob.get("grid_map", {})
        coords_map: dict[str, dict[str, list[float | None]]] = wblob.get("coords", {})
        # Pre-compute rolling arrays per coordinate for O(1) lookup.
        rolling_cache: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        for ck, vals in coords_map.items():
            rain_s = pd.Series(vals.get("rain", []), dtype=np.float64)
            tmax_s = pd.Series(vals.get("tmax", []), dtype=np.float64)
            tmin_s = pd.Series(vals.get("tmin", []), dtype=np.float64)
            r14 = rain_s.rolling(14, min_periods=10).sum().to_numpy()
            tm7 = tmax_s.rolling(7, min_periods=4).mean().to_numpy()
            tr7 = (tmax_s - tmin_s).rolling(7, min_periods=4).mean().to_numpy()
            rolling_cache[ck] = (r14, tm7, tr7)

        for i in range(len(df)):
            raw_ck = id_coord.get(ids[i])
            ck = grid_map.get(raw_ck, raw_ck) if raw_ck else None
            di = date_to_idx.get(date_strs[i])
            if ck in rolling_cache and di is not None:
                r14, tm7, tr7 = rolling_cache[ck]
                if di < len(r14) and np.isfinite(r14[di]):
                    rain_out[i] = r14[di]
                if di < len(tm7) and np.isfinite(tm7[di]):
                    tmax_out[i] = tm7[di]
                if di < len(tr7) and np.isfinite(tr7[di]):
                    trange_out[i] = tr7[di]
        source_label = "open_meteo_archive_2025_2026"
    else:
        rolling_rain: dict[str, dict[str, float]] = {}
        for coord_key, day_map in rain_fallback.items():
            if not day_map:
                continue
            s = pd.Series(day_map, dtype=np.float64).sort_index()
            s.index = pd.to_datetime(s.index)
            full_idx = pd.date_range(s.index.min(), s.index.max(), freq="D")
            r14 = s.reindex(full_idx).rolling(14, min_periods=14).sum().dropna()
            rolling_rain[coord_key] = {str(d.date()): float(v) for d, v in r14.items()}
        for i in range(len(df)):
            ck = id_coord.get(ids[i])
            if ck and ck in rolling_rain:
                val = rolling_rain[ck].get(date_strs[i])
                if val is not None:
                    rain_out[i] = val
        source_label = "rain_json_32d_fallback"

    df = df.copy()
    df["rain_14d_mm"] = rain_out
    df["temp_max_7d_c"] = tmax_out
    df["temp_range_7d_c"] = trange_out
    return df, source_label


def _attach_enam_status(meta_df: pd.DataFrame, enam_path: Path | None = None) -> tuple[pd.DataFrame, dict[str, int]]:
    """Mark markets on the official eNAM list (`data/raw/enam_mandis.csv`, written by pipeline/enam.py).

    CSV format: state,market (state accepts 2-letter code like TN/MH or full name).
    Leaves `enam_verified` honestly as None/NULL when no official file is present.
    """
    path = enam_path or (DATA_DIR / "raw" / "enam_mandis.csv")
    df = meta_df.copy()
    if not path.exists():
        df["enam_verified"] = None
        return df, {"file_present": 0, "matched_markets": 0, "total_markets": len(df)}

    enam_df = pd.read_csv(path, dtype=str).fillna("")
    cols = {c.strip().lower(): c for c in enam_df.columns}
    st_col = cols.get("state")
    mk_col = cols.get("market") or cols.get("mandi")
    if not st_col or not mk_col:
        df["enam_verified"] = None
        return df, {"file_present": 1, "matched_markets": 0, "total_markets": len(df)}

    enam_places: set[str] = set()
    for st_raw, mk_raw in zip(enam_df[st_col], enam_df[mk_col]):
        st_clean = st_raw.strip()
        st_code = name_mod.STATES.get(st_clean, st_clean.upper())
        if st_code in name_mod.STATE_NAMES and mk_raw.strip():
            enam_places.add(f"{st_code.lower()}-{name_mod.market_key(mk_raw.strip(), st_code)}")

    # Listed -> True. Not listed -> unknown (None), never False: the official lists are older and shorter than today's eNAM
    # (pipeline/enam.py: 56 named markets in 2016, while by 2024 there were 391 in our six states).
    df["enam_verified"] = [True if p in enam_places else None for p in df["place"]]
    matched = int(sum(v is True for v in df["enam_verified"]))
    return df, {"file_present": 1, "matched_markets": matched, "total_markets": len(df), "listed_in_our_states": len(enam_places)}


def _build_crop_coverage_table(meta_df: pd.DataFrame, crop_daily_df: pd.DataFrame) -> pd.DataFrame:
    """Explicit 6-state x 4-crop transparency matrix explaining every single coverage gap."""
    states = ("TN", "KL", "KA", "AP", "TS", "MH")
    daily_counts = crop_daily_df.groupby(["crop", "id"], as_index=False).size().rename(columns={"size": "n_days"})
    merged = meta_df.merge(daily_counts, on=["crop", "id"], how="left")
    merged["n_days"] = merged["n_days"].fillna(0).astype(int)

    rows: list[dict[str, Any]] = []
    for crop in CROPS:
        for st in states:
            sub = merged[(merged["crop"] == crop) & (merged["state"] == st)]
            if sub.empty:
                rows.append(
                    {
                        "crop": crop,
                        "state": st,
                        "markets": 0,
                        "wholesale": 0,
                        "farmers": 0,
                        "judged": 0,
                        "total_rows": 0,
                        "median_days": 0,
                        "first_date": "",
                        "last_date": "",
                        "status": "missing_feed",
                        "reason": f"No {crop} rows in downloaded data.gov.in sample for {st}; add DATA_GOV_KEY or bulk CSV to data/bulk/{crop}/.",
                    }
                )
                continue
            ws = int((sub["kind"] == "wholesale").sum())
            fm = int((sub["kind"] == "farmers").sum())
            jd = int((sub["legacy_flag"] != "weak").sum())
            med_d = int(sub["days"].median())
            if crop == "onion":
                status = "full_ai_and_boards" if (ws > 0 and jd > 0) else ("boards_only" if fm > 0 else "limited")
                reason = "Full onion checks active." if status == "full_ai_and_boards" else "Farmers' market board check active (no auction bidding)."
            elif jd > 0:
                status = "boards_partial"
                reason = f"{jd} farmers' markets have >=40 days for board check; wholesale collusion AI requires >=125 days per crop."
            else:
                status = "short_history"
                reason = f"Median {med_d} days available (need >=30 for usual-gap, >=40 for board check, >=125 for collusion AI)."
            rows.append(
                {
                    "crop": crop,
                    "state": st,
                    "markets": len(sub),
                    "wholesale": ws,
                    "farmers": fm,
                    "judged": jd,
                    "total_rows": int(sub["n_days"].sum()),
                    "median_days": med_d,
                    "first_date": str(sub["first_date"].min()),
                    "last_date": str(sub["latest_date"].max()),
                    "status": status,
                    "reason": reason,
                }
            )
    return pd.DataFrame(rows)


def _cleaning_funnel() -> dict[str, Any]:
    """Row counts at each cleaning step of the daily onion feed (from clean.py's summary)."""
    path = DATA_DIR / "clean" / "markets.json"
    if not path.exists():
        return {"status": "NOT RUN"}
    summary = json.loads(path.read_text(encoding="utf-8")).get("summary", {})
    keys = ("rawRows", "duplicateRows", "unclearType", "rejectedRows", "goodRows", "rejectedByReason", "markets", "firstDate", "lastDate")
    return {k: summary.get(k) for k in keys}


def _detect_quality_guards(daily: pd.DataFrame, markets: dict[str, dict[str, Any]]) -> tuple[dict[str, float], set[str], set[str], set[str]]:
    """Return (latest_1d_pct_change, overnight_spike_ids, variety_mismatch_ids, midpoint_ids)."""
    last_chg: dict[str, float] = {}
    spikes: set[str] = set()
    mismatches: set[str] = set()
    midpoints: set[str] = set()
    for ident, m in markets.items():
        if "middle" in m.get("weak", []):
            midpoints.add(ident)
    for ident, g in daily.groupby("id", sort=True):
        g = g.sort_values("date")
        if len(g) >= 2:
            prev_p, cur_p = float(g.price.iloc[-2]), float(g.price.iloc[-1])
            pct = (cur_p / prev_p - 1.0) * 100.0 if prev_p > 0 else 0.0
            last_chg[ident] = round(pct, 2)
            if abs(pct) >= OVERNIGHT_SPIKE_PCT:
                spikes.add(ident)
        # Persistent cross-market level mismatch (guards KL small/big misclassification!).
        if "gap" in g.columns and g.gap.notna().sum() >= 15:
            med_gap = float(g.gap.dropna().tail(30).median())
            if markets.get(ident, {}).get("onion") == "small" and abs(med_gap) >= np.log(1.0 + VARIETY_MISMATCH_GAP) or abs(med_gap) >= np.log(1.45):
                mismatches.add(ident)
    return last_chg, spikes, mismatches, midpoints


def _build_crop_daily_table() -> pd.DataFrame:
    """Normalize time series for ALL 4 crops (onion, tomato, potato, carrot) into one DuckDB table."""
    rows: list[tuple[str, str, str, float, float | None]] = []
    series_dir = ROOT / "web" / "public" / "data" / "series"
    if not series_dir.exists():
        return pd.DataFrame(columns=["id", "crop", "date", "price", "near"])
    for p in sorted(series_dir.glob("*.json")):
        ident = p.stem
        crop = "onion"
        for c in ("tomato", "potato", "carrot"):
            if ident.startswith(f"{c}-"):
                crop = c
                break
        blob = json.loads(p.read_text(encoding="utf-8"))
        ds, ps, ns = blob.get("d", []), blob.get("p", []), blob.get("n", [])
        for i in range(min(len(ds), len(ps))):
            nv = float(ns[i]) if i < len(ns) and ns[i] is not None else np.nan
            rows.append((ident, crop, str(ds[i]), float(ps[i]), nv))
    df = pd.DataFrame(rows, columns=["id", "crop", "date", "price", "near"])
    if not df.empty:
        df["date"] = pd.to_datetime(df["date"])
    return df


def _detect_multi_crop_guards(crop_daily: pd.DataFrame, meta_df: pd.DataFrame) -> tuple[dict[str, float], set[str], set[str]]:
    """Compute (last_1d_pct, overnight_spike_ids, variety_mismatch_ids) for non-onion crops."""
    last_chg: dict[str, float] = {}
    spikes: set[str] = set()
    mismatches: set[str] = set()
    kind_map = dict(zip(meta_df["id"], meta_df["kind"]))
    for ident, g in crop_daily[crop_daily["crop"] != "onion"].groupby("id", sort=True):
        g = g.sort_values("date")
        if len(g) >= 2:
            prev_p, cur_p = float(g.price.iloc[-2]), float(g.price.iloc[-1])
            pct = (cur_p / prev_p - 1.0) * 100.0 if prev_p > 0 else 0.0
            last_chg[ident] = round(pct, 2)
            if abs(pct) >= OVERNIGHT_SPIKE_PCT:
                spikes.add(ident)
        if kind_map.get(ident) in ("wholesale", "farmers") and g["near"].notna().sum() >= 10:
            sub = g[g["near"].notna() & (g["near"] > 0)].tail(30)
            if len(sub) >= 10:
                med_gap = float(np.median(np.log(sub["price"] / sub["near"])))
                if abs(med_gap) >= np.log(1.45):
                    mismatches.add(ident)
    return last_chg, spikes, mismatches


def build_storage() -> dict[str, Any]:
    """Ingest all verified local datasets into Parquet + DuckDB + SQLite WAL + data_audit.json."""
    ensure_dirs()
    init_sqlite(SQLITE_PATH)

    places = json.loads((DATA_DIR / "clean" / "places.json").read_text(encoding="utf-8"))
    stored = json.loads((DATA_DIR / "clean" / "markets.json").read_text(encoding="utf-8"))
    onion_markets = stored["markets"]
    rain_map = json.loads((DATA_DIR / "clean" / "rain.json").read_text(encoding="utf-8"))

    # Live/recent onion panel (2025-2026 + long histories from data.gov.in).
    onion_daily = pd.read_csv(DATA_DIR / "clean" / "daily.csv.gz", parse_dates=["date"])
    onion_full = legacy_s.add_nearby(onion_daily, onion_markets, places)
    onion_full["crop"] = "onion"
    onion_full["policy_regime"] = onion_full["date"].dt.strftime("%Y-%m-%d").map(policy_regime_for_date)
    onion_full["spread_ratio"] = ((onion_full["high"] - onion_full["low"]) / onion_full["price"].clip(lower=1.0)).clip(0.0, 5.0)
    onion_full, arrival_stats = _join_official_arrivals(onion_full, onion_markets)
    onion_full, weather_source = _attach_weather_controls(onion_full, onion_markets, places, rain_map)

    # Historical 2014-2024 training panel (real Mendeley CC BY 4.0 data WITH daily arrivals!).
    hist_markets = json.loads((DATA_DIR / "history" / "markets.json").read_text(encoding="utf-8"))
    hist_df = pd.read_csv(DATA_DIR / "history" / "onion_2014_2024.csv.gz", parse_dates=["date"])
    hist_where = {m["place"]: places.get(m["place"]) or {"lat": m["lat"], "lon": m["lon"]} for m in hist_markets.values()}
    hist_full = legacy_s.add_nearby(hist_df, hist_markets, hist_where)
    hist_full["policy_regime"] = hist_full["date"].dt.strftime("%Y-%m-%d").map(policy_regime_for_date)

    # Multi-crop market metadata.
    meta_rows: list[dict[str, Any]] = []
    for crop in CROPS:
        idx_path = (ROOT / "web/public/data/index.json") if crop == "onion" else (ROOT / f"web/public/data/crops/{crop}.json")
        if not idx_path.exists():
            continue
        blob = json.loads(idx_path.read_text(encoding="utf-8"))
        for m in blob.get("markets", []):
            meta_rows.append(
                {
                    "id": m["id"],
                    "crop": crop,
                    "place": m["place"],
                    "name": m["name"],
                    "local": m.get("local"),
                    "state": m["state"],
                    "district": m["district"],
                    "district_local": m.get("districtLocal"),
                    "kind": m["kind"],
                    "label": m.get("label"),
                    "variety_group": m.get("onion", crop),
                    "lat": float(m["lat"]) if m.get("lat") is not None else np.nan,
                    "lon": float(m["lon"]) if m.get("lon") is not None else np.nan,
                    "exact_coord": bool(m.get("exact", False)),
                    "latest_price": float(m["price"]),
                    "latest_low": float(m["low"]),
                    "latest_high": float(m["high"]),
                    "latest_date": str(m["date"]),
                    "days_old": int(m["daysOld"]),
                    "days": int(m["days"]),
                    "first_date": str(m["first"]),
                    "enam_verified": None,  # Explicitly unverified until linked to official eNAM CSV
                    "legacy_flag": m.get("flag"),
                }
            )

    # All-crop daily table + guards across ALL 4 crops (not just onion!).
    crop_daily_df = _build_crop_daily_table()
    last_chg, spikes, mismatches, midpoints = _detect_quality_guards(onion_full, onion_markets)
    meta_df = pd.DataFrame(meta_rows)
    meta_df, enam_stats = _attach_enam_status(meta_df)
    c_chg, c_spikes, c_mismatches = _detect_multi_crop_guards(crop_daily_df, meta_df)
    last_chg.update(c_chg)
    spikes |= c_spikes
    mismatches |= c_mismatches

    meta_df["last_1d_pct"] = meta_df["id"].map(last_chg)
    meta_df["overnight_spike"] = meta_df["id"].isin(spikes)
    meta_df["variety_mismatch"] = meta_df["id"].isin(mismatches)
    meta_df["is_midpoint_market"] = meta_df["id"].isin(midpoints)

    # Policy regimes + explicit 6-state x 4-crop coverage matrix.
    policy_df = pd.DataFrame(
        [{"start_date": s, "end_date": e, "regime_code": c, "description": d} for s, e, c, d in ONION_POLICY_REGIMES]
    )
    coverage_df = _build_crop_coverage_table(meta_df, crop_daily_df)

    # Strict data integrity assertions (fail fast if any invariant breaks!).
    assert int((onion_full["price"] <= 0).sum()) == 0, "Negative/zero onion price found"
    assert int((hist_full["price"] <= 0).sum()) == 0, "Negative/zero historical price found"
    assert int(onion_full["id"].isna().sum()) == 0, "Null market id found"
    assert arrival_stats["joined_daily_rows"] > 0, "Official arrivals join produced 0 rows!"
    assert len(coverage_df) == 24, "crop_coverage must contain all 4 crops x 6 states = 24 cells"
    valid_geo = meta_df[meta_df["lat"].notna() & meta_df["lon"].notna()]
    assert bool(((valid_geo["lat"] >= 6.0) & (valid_geo["lat"] <= 38.0)).all()), "Latitude outside India"
    assert bool(((valid_geo["lon"] >= 68.0) & (valid_geo["lon"] <= 98.0)).all()), "Longitude outside India"

    # Write immutable Zstd-compressed Parquet snapshots.
    onion_pq = PARQUET_DIR / "onion_daily.parquet"
    hist_pq = PARQUET_DIR / "onion_history_2014_2024.parquet"
    crop_pq = PARQUET_DIR / "crop_daily.parquet"
    meta_pq = PARQUET_DIR / "markets_meta.parquet"
    policy_pq = PARQUET_DIR / "policy_regimes.parquet"
    coverage_pq = PARQUET_DIR / "crop_coverage.parquet"

    onion_full.to_parquet(onion_pq, index=False, compression="zstd")
    hist_full.to_parquet(hist_pq, index=False, compression="zstd")
    crop_daily_df.to_parquet(crop_pq, index=False, compression="zstd")
    meta_df.to_parquet(meta_pq, index=False, compression="zstd")
    policy_df.to_parquet(policy_pq, index=False, compression="zstd")
    coverage_df.to_parquet(coverage_pq, index=False, compression="zstd")

    # Optional verified Kaggle multi-crop Parquets (created by pipeline/ingest_kaggle_verified.py).
    k_market_pq = PARQUET_DIR / "market_panel_2023_2026.parquet"
    k_supply_pq = PARQUET_DIR / "state_supply_daily_2022_2026.parquet"

    # Build DuckDB analytical database from Parquet snapshots.
    if DUCKDB_PATH.exists():
        DUCKDB_PATH.unlink()
    con = duckdb.connect(str(DUCKDB_PATH))
    try:
        con.execute(f"CREATE TABLE onion_daily AS SELECT * FROM read_parquet('{onion_pq.as_posix()}')")
        con.execute(f"CREATE TABLE onion_history AS SELECT * FROM read_parquet('{hist_pq.as_posix()}')")
        con.execute(f"CREATE TABLE crop_daily AS SELECT * FROM read_parquet('{crop_pq.as_posix()}')")
        con.execute(f"CREATE TABLE markets_meta AS SELECT * FROM read_parquet('{meta_pq.as_posix()}')")
        con.execute(f"CREATE TABLE policy_regimes AS SELECT * FROM read_parquet('{policy_pq.as_posix()}')")
        con.execute(f"CREATE TABLE crop_coverage AS SELECT * FROM read_parquet('{coverage_pq.as_posix()}')")
        if k_market_pq.exists():
            con.execute(f"CREATE TABLE market_panel_2023_2026 AS SELECT * FROM read_parquet('{k_market_pq.as_posix()}')")
            con.execute("CREATE INDEX idx_k_market_crop_date ON market_panel_2023_2026(crop, state, date)")
        if k_supply_pq.exists():
            con.execute(f"CREATE TABLE state_supply_daily_2022_2026 AS SELECT * FROM read_parquet('{k_supply_pq.as_posix()}')")
            con.execute("CREATE INDEX idx_k_supply_crop_state ON state_supply_daily_2022_2026(crop, state, date)")
        # Feed-history panels (ingest_kaggle_verified.py) and tables written by train_multicrop.py, restored on every rebuild.
        for table in ("multicrop_market_scores", "carrot_state_daily_stats", "feed_panel_tomato", "feed_panel_potato", "feed_panel_carrot"):
            pq = PARQUET_DIR / f"{table}.parquet"
            if pq.exists():
                con.execute(f"CREATE TABLE {table} AS SELECT * FROM read_parquet('{pq.as_posix()}')")
        con.execute("CREATE INDEX idx_onion_daily_id_date ON onion_daily(id, date)")
        con.execute("CREATE INDEX idx_onion_history_id_date ON onion_history(id, date)")
        con.execute("CREATE INDEX idx_crop_daily_crop_date ON crop_daily(crop, date)")
        con.execute("CREATE INDEX idx_markets_meta_crop_state ON markets_meta(crop, state)")
    finally:
        con.close()

    as_of = str(onion_full["date"].max().date())
    now_iso = dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()
    conn = sqlite3.connect(SQLITE_PATH)
    try:
        conn.execute(
            "INSERT INTO ingestion_runs(source, as_of, rows_loaded, status, notes, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                "local_verified_bundle_v3",
                as_of,
                int(len(onion_full) + len(hist_full) + len(crop_daily_df)),
                "ok",
                f"markets={len(meta_df)}, arr_joined={arrival_stats['joined_daily_rows']}, spikes={len(spikes)}, mismatches={len(mismatches)}",
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    audit = {
        "schema_version": "3.0.0",
        "as_of": as_of,
        "generated_at": now_iso,
        "counts": {
            "onion_daily_rows": len(onion_full),
            "onion_daily_rain_present": int(onion_full["rain_14d_mm"].notna().sum()),
            "onion_daily_rain_pct": round(100.0 * float(onion_full["rain_14d_mm"].notna().mean()), 2),
            "onion_daily_temp_present": int(onion_full["temp_max_7d_c"].notna().sum()),
            "weather_source": weather_source,
            "onion_history_rows": len(hist_full),
            "onion_history_arrivals_present": int(hist_full["arrivals"].notna().sum()),
            "crop_daily_rows": len(crop_daily_df),
            "crop_daily_by_crop": {str(k): int(v) for k, v in crop_daily_df["crop"].value_counts().items()},
            "markets_meta_rows": len(meta_df),
            "markets_meta_by_crop": {str(k): int(v) for k, v in meta_df["crop"].value_counts().items()},
            "policy_regime_rows": len(policy_df),
            "crop_coverage_cells": len(coverage_df),
        },
        "crop_coverage_matrix": coverage_df.to_dict(orient="records"),
        "arrivals_join": arrival_stats,
        "enam_join": enam_stats,
        "kaggle_panels": {
            "market_panel_2023_2026_present": k_market_pq.exists(),
            "market_panel_2023_2026_mb": round(k_market_pq.stat().st_size / 1e6, 2) if k_market_pq.exists() else 0.0,
            "state_supply_daily_2022_2026_present": k_supply_pq.exists(),
            "state_supply_daily_2022_2026_mb": round(k_supply_pq.stat().st_size / 1e6, 2) if k_supply_pq.exists() else 0.0,
        },
        "cleaning_funnel_onion": _cleaning_funnel(),
        "quality_guards": {
            "overnight_spike_count": len(spikes),
            "overnight_spikes": sorted(spikes),
            "variety_mismatch_count": len(mismatches),
            "variety_mismatches": sorted(mismatches),
            "midpoint_market_count": len(midpoints),
            "midpoint_markets": sorted(midpoints),
        },
        "sizes_kb": {
            "onion_daily_parquet": round(onion_pq.stat().st_size / 1024, 1),
            "onion_history_parquet": round(hist_pq.stat().st_size / 1024, 1),
            "crop_daily_parquet": round(crop_pq.stat().st_size / 1024, 1),
            "markets_meta_parquet": round(meta_pq.stat().st_size / 1024, 1),
            "duckdb": round(DUCKDB_PATH.stat().st_size / 1024, 1),
        },
        "msp_note": "India has no statutory MSP for onion; verified DGFT/MoF export-duty/MEP/ban policy regimes stored in policy_regimes table.",
        "enam_note": "eNAM status from the Ministry of Agriculture list on data.gov.in (pipeline/enam.py): listed markets true, all others NULL (unknown), never false.",
    }
    (DATA_DIR / "data_audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps(audit, indent=2))
    return audit


if __name__ == "__main__":
    build_storage()
