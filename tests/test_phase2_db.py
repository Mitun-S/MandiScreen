"""Phase 2 verification tests: DuckDB, Parquet, SQLite WAL, arrivals join, weather & quality guards."""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import duckdb
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

from config import (
    DATA_DIR,
    DUCKDB_PATH,
    PARQUET_DIR,
    SQLITE_PATH,
    policy_regime_for_date,
)


def test_parquet_and_duckdb_exist_and_consistent() -> None:
    if not DUCKDB_PATH.exists():
        pytest.skip("DuckDB not built yet")
    for name in (
        "onion_daily.parquet",
        "onion_history_2014_2024.parquet",
        "crop_daily.parquet",
        "markets_meta.parquet",
        "policy_regimes.parquet",
        "crop_coverage.parquet",
    ):
        p = PARQUET_DIR / name
        assert p.exists() and p.stat().st_size > 0, f"Missing or empty {name}"

    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
        assert {"onion_daily", "onion_history", "crop_daily", "markets_meta", "policy_regimes", "crop_coverage"} <= tables
        assert con.execute("SELECT COUNT(*) FROM onion_daily WHERE price <= 0").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM onion_history WHERE price <= 0").fetchone()[0] == 0
        # Verify official daily arrivals actually joined (> 0 non-null rows)!
        arr_cnt = con.execute("SELECT COUNT(*) FROM onion_daily WHERE arrivals IS NOT NULL").fetchone()[0]
        assert arr_cnt > 1000, f"Expected >1000 joined arrival rows, got {arr_cnt}"
        # Verify 14-day rainfall joined!
        rain_cnt = con.execute("SELECT COUNT(*) FROM onion_daily WHERE rain_14d_mm IS NOT NULL").fetchone()[0]
        assert rain_cnt > 500, f"Expected >500 rain rows, got {rain_cnt}"
        # Verify all 4 crops normalized in crop_daily and 24 cells in crop_coverage!
        crops = {r[0] for r in con.execute("SELECT DISTINCT crop FROM crop_daily").fetchall()}
        assert {"onion", "tomato", "potato", "carrot"} <= crops
        assert con.execute("SELECT COUNT(*) FROM crop_coverage").fetchone()[0] == 24
        # Verify geographic bounds inside India!
        bad_geo = con.execute(
            "SELECT COUNT(*) FROM markets_meta WHERE lat IS NOT NULL AND (lat < 6 OR lat > 38 OR lon < 68 OR lon > 98)"
        ).fetchone()[0]
        assert bad_geo == 0
    finally:
        con.close()


def test_sqlite_wal_mode_and_ingestion_log() -> None:
    if not SQLITE_PATH.exists():
        pytest.skip("SQLite not initialized yet")
    conn = sqlite3.connect(SQLITE_PATH)
    try:
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        assert mode.lower() == "wal"
        cnt = conn.execute("SELECT COUNT(*) FROM ingestion_runs WHERE status = 'ok'").fetchone()[0]
        assert cnt >= 1
    finally:
        conn.close()


def test_data_audit_report() -> None:
    p = DATA_DIR / "data_audit.json"
    if not p.exists():
        pytest.skip("data_audit.json not generated yet")
    audit = json.loads(p.read_text(encoding="utf-8"))
    assert audit["arrivals_join"]["joined_daily_rows"] > 1000
    assert audit["arrivals_join"]["cross_check_same_rate"] >= 0.95
    assert audit["quality_guards"]["variety_mismatch_count"] >= 1
    assert audit["quality_guards"]["midpoint_market_count"] >= 1


@settings(max_examples=50, deadline=None)
@given(
    year=st.integers(min_value=2008, max_value=2027),
    month=st.integers(min_value=1, max_value=12),
    day=st.integers(min_value=1, max_value=28),
)
def test_policy_regime_always_valid_code(year: int, month: int, day: int) -> None:
    code = policy_regime_for_date(f"{year:04d}-{month:02d}-{day:02d}")
    assert code in (0, 1, 2, 3)


def test_bulk_csv_column_aliases_and_cleaning() -> None:
    import ingest_bulk_csv as ibc
    import pandas as pd

    sample = pd.DataFrame(
        [
            {"state_name": "Tamil Nadu", "district_name": "Coimbatore", "market_name": "Coimbatore", "date": "15/12/2026", "min": 2000, "max": 3000, "modal": 2500},
            {"state_name": "Keralam", "district_name": "Thrissur", "market_name": "Thrissur", "date": "15/12/2026", "min": 4000, "max": 2000, "modal": 3000},  # invalid low > high
            {"state_name": "Gujarat", "district_name": "Rajkot", "market_name": "Rajkot", "date": "15/12/2026", "min": 1500, "max": 2000, "modal": 1800},  # outside 6 states
        ]
    )
    cleaned, rejected = ibc._clean_frame(sample, "tomato")
    assert len(cleaned) == 1
    assert rejected == 1
    assert cleaned.iloc[0]["State"] == "Tamil Nadu"
    assert cleaned.iloc[0]["Modal_Price"] == 2500


def test_enam_status_join_helper(tmp_path: Path) -> None:
    import db
    import pandas as pd

    sample_meta = pd.DataFrame(
        [
            {"id": "mh-lasalgaon", "place": "mh-lasalgaon", "state": "MH"},
            {"id": "tn-kangayam", "place": "tn-kangayam", "state": "TN"},
        ]
    )
    # Missing file -> stays honestly None/unverified.
    out_missing, st_missing = db._attach_enam_status(sample_meta, tmp_path / "missing.csv")
    assert st_missing["file_present"] == 0
    assert out_missing["enam_verified"].isna().all()

    # Present file -> matches canonical place key accurately.
    enam_csv = tmp_path / "enam_mandis.csv"
    enam_csv.write_text("state,market\nMaharashtra,Lasalgaon APMC\n", encoding="utf-8")
    out_ok, st_ok = db._attach_enam_status(sample_meta, enam_csv)
    assert st_ok["matched_markets"] == 1
    assert bool(out_ok.loc[out_ok["id"] == "mh-lasalgaon", "enam_verified"].iloc[0]) is True
    # Not on the (partial, dated) official list -> unknown, never "not on eNAM".
    assert out_ok.loc[out_ok["id"] == "tn-kangayam", "enam_verified"].isna().all()


def test_kaggle_multi_crop_panels_loaded() -> None:
    kp = PARQUET_DIR / "market_panel_2023_2026.parquet"
    sp = PARQUET_DIR / "state_supply_daily_2022_2026.parquet"
    if not kp.exists() or not sp.exists():
        pytest.skip("Kaggle multi-crop Parquets not built")
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        m_cnt = con.execute("SELECT COUNT(*) FROM market_panel_2023_2026").fetchone()[0]
        s_cnt = con.execute("SELECT COUNT(*) FROM state_supply_daily_2022_2026").fetchone()[0]
        m_crops = {r[0] for r in con.execute("SELECT DISTINCT crop FROM market_panel_2023_2026").fetchall()}
        s_crops = {r[0] for r in con.execute("SELECT DISTINCT crop FROM state_supply_daily_2022_2026").fetchall()}
        assert m_cnt > 500_000
        assert s_cnt > 20_000
        assert {"onion", "tomato", "potato"} <= m_crops
        assert {"onion", "tomato", "potato", "carrot"} <= s_crops
    finally:
        con.close()
