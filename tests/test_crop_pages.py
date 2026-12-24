"""Tomato, potato and carrot pages: judged by each crop's own model with the same rules as onion, and refreshed without training."""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import crop_publish as cp
import ingest_bulk_csv
import refresh
from clean import STOPPED_DAYS

CROPS = ("tomato", "potato", "carrot")
WEB = ROOT / "web" / "public" / "data"
JUDGED = ("look", "repeat", "stale", "normal")


def crop_page(crop: str) -> dict:
    return json.loads((WEB / "crops" / f"{crop}.json").read_text(encoding="utf-8"))


def day(text: str) -> dt.date:
    return dt.date.fromisoformat(text)


@pytest.mark.parametrize("crop", CROPS)
def test_every_crop_market_follows_the_onion_rules(crop: str) -> None:
    page = crop_page(crop)
    markets = page["markets"]
    assert page["crop"] == crop and page["totals"]["firstDate"] <= "2014-01-31"
    # Every state is listed, also one where nobody reports the crop now (carrot in Andhra Pradesh): the app then shows the nearest markets.
    assert {s["id"] for s in page["states"]} == {"AP", "KA", "KL", "MH", "TN", "TS"} and sum(s["markets"] > 0 for s in page["states"]) >= 5
    newest = max(day(m["date"]) for m in markets)
    for m in markets:
        assert m["id"].startswith(f"{crop}-") and m["onion"] == crop
        assert "crop" not in m["why"], "no crop is told the ring check is for onions only"
        assert (newest - day(m["date"])).days <= STOPPED_DAYS, f"{m['id']} stopped reporting and belongs in data/stopped"
        if m["flag"] == "weak":
            assert "block" not in m and "past" not in m, m["id"]
        if m["kind"] == "wholesale" and m["flag"] in ("look", "repeat", "normal"):
            assert {"quiet", "block", "repeats"} <= set(m), m["id"]
            assert isinstance(m["repeats"], int) and 0 <= m["repeats"] <= 24, m["id"]
            assert m["block"]["from"] <= m["block"]["to"] <= m["date"]
            for past in m.get("past", []):
                assert past["to"] < m["block"]["to"]
        if m["kind"] == "farmers" and m["flag"] in ("stale", "normal"):
            assert "sameFor" in m
    judged = [m for m in markets if m["flag"] in JUDGED]
    assert len(judged) >= 250, f"{crop}: only {len(judged)} markets judged"
    assert any(m["kind"] == "wholesale" for m in judged) and any(m["kind"] == "farmers" for m in judged)


@pytest.mark.parametrize("crop", CROPS)
def test_every_crop_market_has_a_chart_of_its_own_prices(crop: str) -> None:
    for m in crop_page(crop)["markets"]:
        series = json.loads((WEB / "series" / f"{m['id']}.json").read_text(encoding="utf-8"))
        assert len(series["d"]) == len(series["p"]) == len(series["n"]) > 0
        assert series["d"] == sorted(series["d"]) and series["d"][-1] == m["date"]
        assert series["p"][-1] == m["price"]


def test_available_crops_carry_their_model_results() -> None:
    available = json.loads((WEB / "crops" / "available.json").read_text(encoding="utf-8"))["crops"]
    report = json.loads((ROOT / "data" / "model" / "multicrop_eval_report.json").read_text(encoding="utf-8"))["crops"]
    assert [c["id"] for c in available] == list(CROPS)
    for entry in available:
        page = crop_page(entry["id"])
        assert entry["markets"] == len(page["markets"])
        assert entry["judged"] == sum(m["flag"] in JUDGED for m in page["markets"])
        ai = entry["ai"]
        held = report[entry["id"]]["locked_holdout_2025_2026"]
        assert ai["ringsFound"]["v"] == held["ensemble_calibrated"]["critical_recall"]
        assert ai["realFlagged"] == held["holdout_real_fpr"]
        for key in ("ringsFound", "flagsRight", "macroF1"):
            assert ai[key]["lo"] <= ai[key]["v"] <= ai[key]["hi"]
        assert ai["trained"].endswith("2024") and ai["tested"] == "2025-2026"
        assert set(ai["thin"]) <= {"AP", "KA", "KL", "MH", "TN", "TS"}


def test_crop_pages_are_refreshed_without_training() -> None:
    assert "publish_crops.py" in refresh.PUBLISH_STEPS
    assert refresh.PUBLISH_STEPS.index("publish_crops.py") > refresh.PUBLISH_STEPS.index("score.py")
    crops_cli = (ROOT / "pipeline" / "crops.py").read_text(encoding="utf-8")
    assert "publish_crops.main()" in crops_cli and "why=[\"crop\"]" not in crops_cli
    for crop in CROPS:
        assert (ROOT / "data" / "model" / crop / "stack.json").exists()
    assert cp.STATE_INFO.keys() == {"AP", "KA", "KL", "MH", "TN", "TS"}


def test_full_history_downloads_are_not_imported_twice(tmp_path: Path) -> None:
    drop = tmp_path / "tomato"
    drop.mkdir()
    history, manual = drop / "tomato.jsonl", drop / "agmarknet_export.jsonl"
    for f in (history, manual):
        f.write_text("{}\n", encoding="utf-8")
    (drop / "tomato_fetch.json").write_text("{}", encoding="utf-8")
    assert ingest_bulk_csv.is_history_download(history)
    assert not ingest_bulk_csv.is_history_download(manual)


@pytest.mark.parametrize("page", ["index.json", "crops/tomato.json", "crops/potato.json", "crops/carrot.json"])
def test_every_ai_verdict_shows_the_numbers_behind_it(page: str) -> None:
    markets = json.loads((WEB / page).read_text(encoding="utf-8"))["markets"]
    judged = [m for m in markets if m["kind"] == "wholesale" and m["flag"] != "weak"]
    assert judged
    for m in judged:
        assert set(m["clues"]) == {"gap", "moves", "same", "level"}, m["id"]
        now, usual = zip(*m["clues"].values(), strict=True)
        assert all(v == v and abs(v) < 1e6 for v in (*now, *usual)), m["id"]
        assert m["clues"]["gap"][0] >= 0 and m["clues"]["moves"][0] >= 0 and 0 <= m["clues"]["same"][0] <= 24, m["id"]
        assert round(m["clues"]["same"][0]) == m["repeats"], f"{m['id']}: two numbers for the same thing"
    # The app opens here: a wholesale market judged by the AI, not flagged, with a recent price.
    newest = max(m["date"] for m in markets)
    assert any(m["flag"] == "normal" and (day(newest) - day(m["date"])).days <= 3 for m in judged)


def test_clues_turn_model_inputs_back_into_plain_numbers() -> None:
    import math

    import score_markets
    vec = {"raw_steady": math.log(0.05 + 1e-3), "d_steady": math.log(0.05 + 1e-3) - math.log(0.10 + 1e-3), "raw_still": math.log(0.8), "d_still": math.log(0.8) - math.log(1.2),
           "raw_repeats": 6 / 24, "d_repeats": 4 / 24, "raw_gap_level": math.log(0.9), "d_level": math.log(0.9) - math.log(1.1)}
    assert score_markets.clues(vec) == {"gap": [5.0, 10.0], "moves": [80.0, 120.0], "same": [6.0, 2.0], "level": [-10.0, 10.0]}


@pytest.mark.parametrize("crop", ("onion", *CROPS))
def test_ai_summary_reads_the_real_report_of_every_crop(crop: str) -> None:
    if crop == "onion":
        report = json.loads((ROOT / "eval_report.json").read_text(encoding="utf-8"))
    else:
        report = json.loads((ROOT / "data" / "model" / "multicrop_eval_report.json").read_text(encoding="utf-8"))["crops"][crop]
    ai = cp.ai_summary(report)
    assert ai["markets"] > 100 and ai["blocks"] > 1000 and ai["byState"]
    published = json.loads((WEB / "validation.json").read_text(encoding="utf-8"))["ai"] if crop == "onion" else next(
        c["ai"] for c in json.loads((WEB / "crops" / "available.json").read_text(encoding="utf-8"))["crops"] if c["id"] == crop)
    assert published == json.loads(json.dumps(ai))
