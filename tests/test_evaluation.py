"""Stage 3: every crop is measured the same way, on windows that lie wholly in 2025-2026, and the written results match the files."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import evaluate as ev
import model_card
import names as N

CROPS = ("onion", "tomato", "potato", "carrot")
SAME = ("cv_results", "locked_holdout_2025_2026", "statistics", "shift_diagnosis", "unseen_pattern_suite", "leave_one_ring_type_out", "leave_one_state_out",
        "real_world", "calibration", "curves", "unsupervised_clustering", "shap", "still_gap_rule")


@pytest.fixture(scope="module")
def reports() -> dict:
    return model_card.reports()


@pytest.mark.parametrize("crop", CROPS)
def test_every_crop_has_every_section(crop: str, reports: dict) -> None:
    r = reports[crop]
    assert set(SAME) <= set(r), set(SAME) - set(r)
    assert set(r["locked_holdout_2025_2026"]) >= {"ensemble_calibrated", "selective_answered_only", "pattern_breakdown", "isolation_forest_fully_unsupervised"}
    assert set(r["leave_one_ring_type_out"]) == {"ring1", "ring2", "ring3", "ring4"} and set(r["unseen_pattern_suite"]) == {"ring5", "ring6", "ring7"}
    assert len(r["statistics"]["paired_tests_vs_baselines"]) == 7
    assert r["saved_model" if crop != "onion" else "system_benchmarks"]


def test_test_windows_lie_wholly_after_training() -> None:
    blocks = {"a": [{"start_iso": "2024-12-20"}, {"start_iso": "2025-01-02"}], "b": [{"start_iso": "2023-01-02"}]}
    assert ev.holdout_blocks(blocks) == {"a": [{"start_iso": "2025-01-02"}]}


def test_model_card_is_what_the_result_files_say(reports: dict) -> None:
    versions = json.loads(model_card.VERSIONS.read_text(encoding="utf-8"))
    tried = json.loads((ROOT / "artifacts/reports/experiments.json").read_text(encoding="utf-8"))
    assert model_card.card(reports, versions, tried) == (ROOT / "docs/MODEL_CARD.md").read_text(encoding="utf-8")
    assert versions["4"]["onion"]["macro_f1"] == 0.854, "the version before stays on record"


def test_settings_in_the_model_are_the_ones_the_experiment_chose() -> None:
    import stack as stk

    tried = json.loads((ROOT / "artifacts/reports/experiments.json").read_text(encoding="utf-8"))
    assert tried["trained_and_tested_on"] == "2014-2024 only"
    ai, rule, inputs, months = re.fullmatch(r"ai ([\d.]+) \+ rule ([\d.]+), (\w+), (\d+) months", tried["chosen"]).groups()
    assert (stk.ALPHA_LOOK, stk.RULE_ALPHA) == (float(ai) / 100, float(rule) / 100)
    assert inputs == "both" and stk.RULE_INPUTS == ["raw_steady", "d_steady"] and months == "24" and stk.RECENT_FROM == "2023-01-01"


@pytest.mark.parametrize("crop", CROPS)
def test_saved_model_does_not_use_the_tried_rule(crop: str) -> None:
    limits = json.loads((ROOT / "data/model" / crop / "stack.json").read_text(encoding="utf-8"))["limits"]
    assert "still_gap" not in limits, "the rule missed its condition, so it stays out of the app"
    assert limits["calibration_window_from"] == "2023-01-01"


def test_the_two_mixed_yards_are_apart() -> None:
    """Karimnagar and Kurnool have a wholesale yard and a farmers' market whose prices are two to three times apart."""
    mixed = {f"{st.lower()}-{key}" for st, keys in N.TWO_YARDS.items() for key in keys}
    for path in sorted((ROOT / "data/parquet").glob("feed_panel_*.parquet")):
        df = pd.read_parquet(path, columns=["place", "kind"])
        assert set(df.loc[df["place"].isin(mixed), "kind"]) <= {"wholesale"}, path.name
        assert set(df.loc[df["place"].isin({p + N.RYTHU for p in mixed}), "kind"]) <= {"farmers"}, path.name


def test_readme_quotes_the_result_files(reports: dict) -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    ds = reports["onion"]["data_summary"]
    for n in (ds["train_blocks"], ds["train_markets"], ds["holdout_blocks"], ds["holdout_markets"]):
        assert f"{n:,}" in text, n
    for crop in CROPS[1:]:
        h = reports[crop]["locked_holdout_2025_2026"]
        e = h["ensemble_calibrated"]
        row = next(line for line in text.splitlines() if line.startswith(f"| {crop.capitalize()} |"))
        for want in (f"{reports[crop]['data_summary']['holdout_blocks']:,}", f"{e['critical_recall']:.0%}", f"{e['critical_precision']:.0%}", f"{e['macro_f1']:.2f}", f"{h['holdout_real_fpr']:.0%}"):
            assert want in row, (crop, want)


def test_the_page_shows_the_unseen_state_result(reports: dict) -> None:
    shown = json.loads((ROOT / "web/public/data/validation.json").read_text(encoding="utf-8"))
    found = [s["critical_recall"] for s in reports["onion"]["leave_one_state_out"]]
    assert shown["newState"] == {**shown["newState"], "states": len(found), "ringsFound": [min(found), max(found)]}
    assert shown["blocks"] == reports["onion"]["data_summary"]["holdout_blocks"]
