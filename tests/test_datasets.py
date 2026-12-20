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


@pytest.mark.parametrize(("stats", "open_"), [({"ok": 10, "failed": 0}, False), ({"ok": 4, "failed": 6}, True), ({}, False)])
def test_circuit_breaker(stats: dict[str, int], open_: bool) -> None:
    assert ingest_daily.breaker_open(stats) is open_


@pytest.mark.parametrize(("ratio", "label"), [(2.0, "small"), (1.2, "big"), (1.5, "")])
def test_variety_bands(ratio: float, label: str) -> None:
    assert clean.small_or_big(ratio) == label
