"""Layer-3 maths and report checks, carried over from the IDE draft (tests/test_v3_pipeline.py) without its API test,
which belongs to Phase 4. Property cases are derandomized: the same inputs run every time.
  - Huber & Imhof screens never return NaN/Inf (property test), constant prices do not crash.
  - Seed 42 reproduces, policy-regime dates are the notified ones, a planted ring moves the features the right way.
  - The evaluation report has every metric the dossier prints.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import config
import features as feat
import train_eval as te


def test_seed_lock_is_42() -> None:
    assert config.SEED == 42
    rng1 = config.seed_everything(42)
    a = rng1.random(5)
    rng2 = config.seed_everything(42)
    b = rng2.random(5)
    assert np.allclose(a, b)


@settings(max_examples=80, deadline=None, derandomize=True)
@given(
    prices=st.lists(st.floats(min_value=1.0, max_value=50000.0, allow_nan=False, allow_infinity=False), min_size=10, max_size=40),
    peers=st.lists(st.floats(min_value=1.0, max_value=50000.0, allow_nan=False, allow_infinity=False), min_size=10, max_size=40),
)
def test_measure_window_never_returns_nan_or_inf(prices: list[float], peers: list[float]) -> None:
    n = min(len(prices), len(peers))
    lp = np.log(np.asarray(prices[:n], dtype=np.float64))
    near = np.log(np.asarray(peers[:n], dtype=np.float64))
    moves = np.abs(np.diff(near, prepend=near[0]))
    raw = feat.measure_window(lp, near, moves)
    for k, v in raw.items():
        assert math.isfinite(v), f"{k} returned non-finite value {v}"
    vec = feat.build_feature_vector(raw, [raw], lp - near, np.zeros(25), "2026-12-15")
    for k, v in vec.items():
        assert math.isfinite(v), f"feature {k} returned non-finite value {v}"


def test_constant_prices_no_crash() -> None:
    lp = np.full(25, math.log(2500.0))
    near = np.full(25, math.log(2800.0))
    raw = feat.measure_window(lp, near, np.zeros(25))
    assert raw["repeats"] == 1.0
    assert raw["cv"] < 1e-6
    assert all(math.isfinite(v) for v in raw.values())


def test_policy_regime_dates_verified() -> None:
    assert config.policy_regime_for_date("2022-05-01") == 0
    assert config.policy_regime_for_date("2023-09-01") == 1
    assert config.policy_regime_for_date("2023-11-15") == 2
    assert config.policy_regime_for_date("2024-02-01") == 3
    assert config.policy_regime_for_date("2025-05-01") == 0


def test_zero_error_synthetic_variance_compression_shifts_features() -> None:
    rng = config.seed_everything(42)
    near = np.log(3000.0 * np.exp(np.cumsum(rng.normal(0, 0.04, 25))))
    lp = near + rng.normal(0, 0.09, 25)
    b = {
        "lp": lp,
        "near": near,
        "moves": np.abs(np.diff(near, prepend=near[0])),
        "low": None,
        "high": None,
        "step": np.full(25, 10.0),
        "raw": feat.measure_window(lp, near, np.abs(np.diff(near, prepend=near[0]))),
        "past_raw": [],
        "past_gaps": np.array([], dtype=np.float64),
        "end_iso": "2026-12-01",
        "arrivals_z": 0.0,
        "arrivals_missing": 1.0,
        "rain_14d_mm": 0.0,
        "rain_missing": 1.0,
    }
    base_raw = feat.measure_window(lp, near, b["moves"])
    ring1_lp = te.ring1_follow_discount(b, k=0.90, drop=0.05)
    ring1_raw = feat.measure_window(ring1_lp, near, b["moves"])
    assert ring1_raw["steady"] < base_raw["steady"]
    assert ring1_raw["level"] < base_raw["level"]


def test_eval_report_schema_when_present() -> None:
    p = ROOT / "eval_report.json"
    if not p.exists():
        pytest.skip("eval_report.json not generated yet")
    r = json.loads(p.read_text(encoding="utf-8"))
    assert r["seed"] == 42
    cal = r["locked_holdout_2025_2026"]["ensemble_calibrated"]
    for key in (
        "macro_recall", "critical_recall", "macro_precision", "critical_precision",
        "macro_f1", "weighted_f1", "accuracy", "balanced_accuracy", "mcc", "auprc", "ece",
    ):
        assert key in cal and math.isfinite(cal[key])
    assert "silhouette_score_kmeans" in r["unsupervised_clustering"]
    assert len(r["explicit_failure_cases"]) == 3
