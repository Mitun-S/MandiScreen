"""Phase 3 tests: the shared ensemble (no pickle, exact parity, honest selection, conformal limits) and the statistics."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import ml_stats as ms
import stack as stk

COLS = [f"f{i}" for i in range(6)]


@pytest.fixture(scope="module")
def fitted() -> tuple[stk.FitResult, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(7)
    n = 1800
    x = rng.normal(size=(n, len(COLS)))
    y = (x[:, 0] + 0.6 * x[:, 1] + rng.normal(scale=0.8, size=n) > 1.2).astype(int)
    groups = np.arange(n) % 45
    states = np.where(groups % 3 == 0, "KL", np.where(groups % 3 == 1, "MH", "AP"))
    kinds = np.where(y == 0, "real", "ring1")
    ends = np.where(np.arange(n) % 2 == 0, "2024-06-01", "2022-06-01")
    fit = stk.fit_stack(x, y, np.ones(n), groups, kinds, states, ends, {"num_boost_round": 40, "num_leaves": 7}, COLS, {"crop": "test"}, recent_from="2024-01-01")
    return fit, x, states


def test_saved_arrays_match_sklearn_exactly(fitted: tuple[stk.FitResult, np.ndarray, np.ndarray]) -> None:
    fit, x, _ = fitted
    par = stk.parity(fit.stack, fit.members, x)
    assert par["ok"] == 1.0
    assert max(v for k, v in par.items() if k != "ok") < 1e-9


def test_save_load_round_trip_and_no_pickle(tmp_path: Path, fitted: tuple[stk.FitResult, np.ndarray, np.ndarray]) -> None:
    fit, x, _ = fitted
    fit.stack.save(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["lgb.txt", "stack.json", "stack.npz"]
    for name in ("lgb.txt", "stack.json"):  # LF only, so the sha256 survives a git checkout on any OS
        assert b"\r" not in (tmp_path / name).read_bytes(), name
    with np.load(tmp_path / "stack.npz", allow_pickle=False) as z:
        assert all(z[k].dtype != object for k in z.files)
    again = stk.Stack.load(tmp_path)
    assert np.array_equal(again.components(x)["cal"], fit.stack.components(x)["cal"])


def test_tampered_model_is_refused(tmp_path: Path, fitted: tuple[stk.FitResult, np.ndarray, np.ndarray]) -> None:
    fit, _, _ = fitted
    fit.stack.save(tmp_path)
    with open(tmp_path / "lgb.txt", "a", encoding="utf-8") as f:
        f.write("\n# changed\n")
    with pytest.raises(ValueError, match="sha256"):
        stk.Stack.load(tmp_path)


def test_unknown_format_is_refused(tmp_path: Path, fitted: tuple[stk.FitResult, np.ndarray, np.ndarray]) -> None:
    fit, _, _ = fitted
    fit.stack.save(tmp_path)
    doc = json.loads((tmp_path / "stack.json").read_text(encoding="utf-8"))
    doc["format"] = "something-else"
    (tmp_path / "stack.json").write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="format"):
        stk.Stack.load(tmp_path)


def test_conformal_limit_has_finite_sample_coverage() -> None:
    """Averaged over calibration sets, the share of new untouched blocks above the limit is at most alpha."""
    rng = np.random.default_rng(3)
    exceed = [1.0 - stk.conformal_limit(rng.uniform(size=99), 0.05) for _ in range(2000)]  # P(U >= limit) for uniform scores
    assert np.mean(exceed) <= 0.05 + 0.002
    assert np.mean(exceed) >= 0.05 - 0.02  # and the limit is not needlessly conservative
    assert stk.conformal_limit(np.array([]), 0.05) == 1.0


def test_bands_are_ordered(fitted: tuple[stk.FitResult, np.ndarray, np.ndarray]) -> None:
    fit, x, states = fitted
    prob = fit.stack.components(x)["cal"]
    bands = fit.stack.decide(prob, states)
    assert set(bands) <= {"look", "borderline", "normal"}
    for st in set(states):
        lim = fit.stack.limits["by_state"].get(st, fit.stack.limits["pooled"])
        assert lim["border"] <= lim["look"] + 1e-12
        m = states == st
        if (bands[m] == "look").any() and (bands[m] == "normal").any():
            assert prob[m][bands[m] == "look"].min() > prob[m][bands[m] == "normal"].max()


def test_limits_come_from_recent_untouched_blocks_only(fitted: tuple[stk.FitResult, np.ndarray, np.ndarray]) -> None:
    fit, _, _ = fitted
    assert fit.recent_mask.sum() > 0
    assert fit.stack.limits["calibration_window_from"] == "2024-01-01"


def test_nested_selection_never_sees_the_scored_fold(fitted: tuple[stk.FitResult, np.ndarray, np.ndarray]) -> None:
    """Changing the labels of one fold must not change that fold's nested predictions (no selection leakage)."""
    fit, _, _ = fitted
    y = (fit.oof_cal > np.median(fit.oof_cal)).astype(int)
    base = stk.nested_oof(fit.oof, y, fit.fold)
    flipped = y.copy()
    held = fit.fold == 0
    flipped[held] = 1 - flipped[held]
    again = stk.nested_oof(fit.oof, flipped, fit.fold)
    assert np.array_equal(base[held], again[held])
    assert not np.array_equal(base[~held], again[~held])


def test_percentile_meter(fitted: tuple[stk.FitResult, np.ndarray, np.ndarray]) -> None:
    fit, _, _ = fitted
    ref = fit.stack.real_reference
    assert fit.stack.percentile(np.array([ref.max() + 1]))[0] == 100
    assert fit.stack.percentile(np.array([ref.min() - 1]))[0] == 0


def test_bootstrap_interval_brackets_point() -> None:
    rng = np.random.default_rng(11)
    n = 900
    y = rng.integers(0, 2, n)
    prob = np.clip(y * 0.6 + rng.uniform(0, 0.5, n), 0, 1)
    pred = (prob >= 0.5).astype(int)
    groups = np.arange(n) % 30
    ci = ms.bootstrap_ci(y, pred, prob, groups, b=200)
    for k, v in ci.items():
        assert v["lo"] - 1e-9 <= v["v"] <= v["hi"] + 1e-9, k
    again = ms.bootstrap_ci(y, pred, prob, groups, b=200)
    assert ci == again


def test_paired_tests() -> None:
    rng = np.random.default_rng(5)
    n = 600
    y = rng.integers(0, 2, n)
    good = np.clip(y * 0.7 + rng.uniform(0, 0.4, n), 0, 1)
    bad = rng.uniform(size=n)
    groups = np.arange(n) % 20
    res = ms.paired_auprc(y, good, bad, groups, b=200)
    assert res["diff"] > 0 and res["lo"] > 0 and res["p_value"] < 0.05
    same = ms.mcnemar(y, (good > 0.5).astype(int), (good > 0.5).astype(int))
    assert same["p_value"] == 1.0 and same["a_right_b_wrong"] == 0


def test_psi_and_market_rate() -> None:
    rng = np.random.default_rng(9)
    a = rng.normal(size=5000)
    assert ms.psi(a, rng.normal(size=5000)) < 0.05
    assert ms.psi(a, rng.normal(loc=2.0, size=5000)) > 0.25
    r = ms.market_rate(np.r_[np.ones(50), np.zeros(50)], np.repeat(np.arange(10), 10))
    assert r["v"] == 0.5 and r["lo"] <= 0.5 <= r["hi"]
    assert ms.market_rate(np.array([]), np.array([]))["v"] is None


def test_cluster_sweep_shapes() -> None:
    rng = np.random.default_rng(2)
    x = np.vstack([rng.normal(0, 1, (150, 4)), rng.normal(5, 1, (150, 4))])
    y = np.r_[np.zeros(150), np.ones(150)].astype(int)
    out = ms.cluster_sweep(x, y, ks=range(2, 5))
    assert out["best_k_by_silhouette"] == 2
    assert out["k_sweep"][0]["ari_vs_labels"] > 0.9
    assert 0.0 <= out["hdbscan"]["noise_fraction"] <= 1.0


def test_lead_lag_sees_a_late_copy_but_not_a_same_day_copy() -> None:
    import features as feat

    rng = np.random.default_rng(7)
    near = np.cumsum(rng.normal(0, 0.03, 25))
    late = np.concatenate([np.full(3, near[0]), near[:-3]])
    assert feat._lead_lag(late, near) > 0.5
    assert feat._lead_lag(near + 0.01, near) <= 0.0
    assert feat._lead_lag(np.zeros(25), near) == 0.0


def test_still_gap_rule_keeps_its_budget_and_needs_every_input() -> None:
    rng = np.random.default_rng(5)
    real = rng.normal(size=(4000, 2))
    states = np.where(np.arange(4000) % 2 == 0, "KL", "MH")
    rule = stk.still_gap_limits(real, ["raw_steady", "d_steady"], states, np.ones(4000, dtype=bool), 0.01)
    for i, st in enumerate(("KL", "MH")):
        below = rule["by_state"][st]["below"]
        fires = (real[i::2] < below).all(axis=1)
        assert 0.0 < fires.mean() <= 0.01, "at most the agreed share of untouched windows"
    few = stk.still_gap_limits(real[:60], ["raw_steady", "d_steady"], states[:60], np.ones(60, dtype=bool), 0.01)
    assert few["by_state"]["KL"]["pooled"] is True


def test_still_gap_rule_needs_every_input_below_its_limit() -> None:
    rule = {"inputs": ["a", "b"], "pooled": {"below": [0.0, 0.0]}, "by_state": {"KL": {"below": [-1.0, -1.0]}}}
    x = np.array([[-0.5, -0.5], [-0.5, 0.5], [-0.5, -0.5], [-2.0, -2.0]])
    assert stk.still_gap_fires(rule, x, np.array(["MH", "MH", "KL", "KL"]), ["a", "b"]).tolist() == [True, False, False, True]
