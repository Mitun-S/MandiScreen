"""Phase 2 data-layer tests: dataset registry, key handling, ingest circuit breaker, variety stability."""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import clean
import datasets
import fetch
import ingest_daily


def test_every_registered_dataset_has_a_verified_consumer() -> None:
    for d in datasets.DATASETS:
        assert d.consumers, d.id
        for file, token in d.consumers:
            assert datasets.consumer_ok(file, token), f"{d.id}: {file} does not read '{token}'"


def test_dataset_ids_unique() -> None:
    ids = [d.id for d in datasets.DATASETS]
    assert len(ids) == len(set(ids))


@pytest.mark.skipif(not datasets.KAGGLE_RAW.exists(), reason="bulk Kaggle files are not in the repository")
def test_no_downloaded_dataset_is_unregistered() -> None:
    registered = {d.kaggle_dir for d in datasets.DATASETS if d.kaggle_dir}
    on_disk = {p.name for p in datasets.KAGGLE_RAW.iterdir() if p.is_dir()}
    assert on_disk <= registered, on_disk - registered


def test_missing_key_raises_instead_of_falling_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fetch, "ROOT", tmp_path)
    monkeypatch.delenv("DATA_GOV_KEY", raising=False)
    assert not hasattr(fetch, "SAMPLE_KEY")
    with pytest.raises(fetch.MissingKeyError):
        fetch.read_key()


def test_key_from_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fetch, "ROOT", tmp_path)
    monkeypatch.setenv("DATA_GOV_KEY", "abc123")
    assert fetch.read_key() == "abc123"


def test_blocked_run_is_recorded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = tmp_path / "state.sqlite"
    monkeypatch.setattr(fetch, "ROOT", tmp_path)
    monkeypatch.delenv("DATA_GOV_KEY", raising=False)
    monkeypatch.setattr(ingest_daily, "SQLITE_PATH", db)
    real_record = ingest_daily.record
    monkeypatch.setattr(ingest_daily, "record", lambda *a, **k: real_record(*a, db_path=db))
    assert ingest_daily.main([]) == 2
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT status FROM ingestion_runs").fetchall() == [("BLOCKED",)]


@pytest.mark.parametrize(("failed", "open_"), [([], False), (["Kerala"], False), (["Kerala", "Keralam", "Karnataka"], True)])
def test_circuit_breaker(failed: list[str], open_: bool) -> None:
    assert ingest_daily.breaker_open({"onion": {"asked": 7, "failed": failed}}) is open_
    assert ingest_daily.breaker_open({}), "nothing asked is not a good run"


@pytest.mark.parametrize(("ratio", "label"), [(2.0, "small"), (1.2, "big"), (1.5, "")])
def test_variety_bands(ratio: float, label: str) -> None:
    assert clean.small_or_big(ratio) == label


def test_recent_feed_days_merge_into_panel_idempotently(tmp_path, monkeypatch) -> None:
    import json

    import ingest_kaggle_verified as panels

    row = {"Arrival_Date": "02/11/2025", "Commodity": "Carrot", "District": "Ernakulam", "Grade": "FAQ", "Market": "Angamaly",
           "Max_Price": 4200, "Min_Price": 3800, "Modal_Price": 4000, "State": "Keralam", "Variety": "Other"}
    src = tmp_path / "carrot.jsonl"
    src.write_text(json.dumps(row) + "\n", encoding="utf-8")
    monkeypatch.setattr(panels, "PARQUET_DIR", tmp_path)
    base = panels.feed_rows_to_daily(src, "carrot")
    assert len(base) == 1 and base["state"].iloc[0] == "KL"
    base.iloc[:0].to_parquet(tmp_path / "feed_panel_carrot.parquet", index=False)
    first = panels.merge_recent_days("carrot", src)
    again = panels.merge_recent_days("carrot", src)
    assert first["added"] == 1 and again["added"] == 0


def test_crop_history_downloads_are_complete_and_cleaned():
    """Every state spelling of every backfilled crop matched the feed's own total, and the panel spans 2014-2026."""
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    report = json.loads((root / "artifacts" / "reports" / "crop_history.json").read_text(encoding="utf-8"))
    assert set(report) == {"tomato", "potato", "carrot"}
    for crop, rec in report.items():
        states = rec["download"]["by_state"]
        assert {"Tamil Nadu", "Kerala", "Karnataka", "Andhra Pradesh", "Telangana", "Maharashtra"} <= set(states), crop
        for name, s in states.items():
            assert s["status"] == "COMPLETE" and s["rows_saved"] == s["reported_total"] and s["failed_calls"] == 0, (crop, name)
        assert sum(s["rows_saved"] for s in states.values()) == rec["raw_rows"]
        assert 0 < rec["clean_daily_rows"] <= rec["raw_rows"]
        assert rec["date_min"] < "2014-01-01" and rec["date_max"] >= "2026-01-01"
        assert set(rec["by_state"]) == {"AP", "KA", "KL", "MH", "TN", "TS"}
        assert (root / "data" / "parquet" / f"feed_panel_{crop}.parquet").exists()
