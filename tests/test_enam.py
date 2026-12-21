"""eNAM: the Ministry's lists from data.gov.in, joined without claiming more than they say."""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import datasets
import db
import enam
import pandas as pd


def test_list_rows_keep_only_our_states_and_fix_spellings() -> None:
    reply = {"records": [
        {"state": "TELANGANA (44)", "apmc": "Mahbubnagar"},
        {"state": "ANDHRA PRADESH (12)", "apmc": "Vijaywada"},
        {"state": "GUJARAT (40)", "apmc": "Ahmedabad"},
        {"state": "TELANGANA (44)", "apmc": "  "},
    ]}
    rows = enam.market_rows(reply)
    assert [(r["state"], r["market"], r["listed_name"]) for r in rows] == [("TS", "Mahabubnagar", "Mahbubnagar"), ("AP", "Vijayawada", "Vijaywada")]
    assert all(r["as_of"] == enam.NAMES_AS_OF for r in rows)


def test_saved_lists_are_the_official_replies() -> None:
    with enam.OUT_MARKETS.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 56 and {r["state"] for r in rows} == {"TS", "AP"}
    with enam.OUT_COUNTS.open(encoding="utf-8") as f:
        counts = {r["state"]: int(r["mandis_on_enam"]) for r in csv.DictReader(f)}
    assert set(counts) == {"AP", "KA", "KL", "MH", "TN", "TS"} and counts["TS"] >= 44
    for resource in (enam.NAMES_RESOURCE, enam.COUNTS_RESOURCE):
        saved = json.loads((ROOT / "data" / "raw" / "enam" / f"{resource}.json").read_text(encoding="utf-8"))
        assert saved["records"] and saved["fetched_on"]


def test_unlisted_markets_stay_unknown_not_false() -> None:
    meta = pd.DataFrame([{"id": "ts-mahabubnagar", "place": "ts-mahabubnagar", "state": "TS"},
                         {"id": "tn-kangayam", "place": "tn-kangayam", "state": "TN"}])
    out, stats = db._attach_enam_status(meta, enam.OUT_MARKETS)
    assert out.loc[0, "enam_verified"] is True
    assert out.loc[1, "enam_verified"] is None
    assert stats["matched_markets"] == 1


def test_enam_datasets_are_registered_with_consumers() -> None:
    ids = {d.id: d for d in datasets.DATASETS}
    for key in ("enam_mandi_list", "enam_state_counts"):
        assert not ids[key].optional
        for path, token in ids[key].consumers:
            assert token in (ROOT / path).read_text(encoding="utf-8"), (path, token)


def test_slice_report_compares_like_with_like() -> None:
    report = ROOT / "artifacts" / "reports" / "enam_slice.json"
    r = json.loads(report.read_text(encoding="utf-8"))
    assert r["holdout_from"] == "2025-01-01"
    for group in ("listed_on_enam", "not_listed"):
        g = r["all_crops"][group]
        assert g["markets"] > 0 and g["lo"] <= g["v"] <= g["hi"]
    assert r["listed_markets_matched"] >= 10 and r["reading"]
