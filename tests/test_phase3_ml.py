"""Phase 3 tests: deterministic ML, ONNX parity, multi-crop eval & real app crop coverage."""
from __future__ import annotations

import json
import math
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parent.parent
DUCKDB_PATH = ROOT / "data" / "mandiscreen.duckdb"
MODEL_DIR = ROOT / "data" / "model"
WEB_DATA = ROOT / "web" / "public" / "data"


def _assert_finite(obj: object, path: str = "") -> None:
    if isinstance(obj, float):
        assert math.isfinite(obj), f"Non-finite float at {path}: {obj}"
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _assert_finite(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _assert_finite(v, f"{path}[{i}]")


def test_onion_eval_report_contract() -> None:
    report_path = ROOT / "eval_report.json"
    assert report_path.exists(), "eval_report.json missing"
    rep = json.loads(report_path.read_text(encoding="utf-8"))
    _assert_finite(rep)

    assert rep["seed"] == 42
    det = rep["deterministic_flags"]
    assert det["lightgbm_deterministic"] is True
    assert det["lightgbm_force_row_wise"] is True
    assert det["lightgbm_num_threads"] == 1
    assert det["causal_past_only_baseline"] is True
    assert len(det["prediction_sha256_prefix"]) == 16

    cal = rep["locked_holdout_2025_2026"]["ensemble_calibrated"]
    for key in (
        "macro_recall",
        "critical_recall",
        "macro_precision",
        "critical_precision",
        "macro_f1",
        "weighted_f1",
        "accuracy",
        "balanced_accuracy",
        "mcc",
        "auprc",
        "ece",
        "brier",
    ):
        assert key in cal, f"Missing mandatory metric: {key}"
    assert cal["auprc"] >= 0.70, f"Unexpectedly low holdout AUPRC: {cal['auprc']}"
    assert cal["macro_f1"] >= 0.65, f"Unexpectedly low holdout Macro-F1: {cal['macro_f1']}"
    assert 0.0 <= cal["ece"] <= 0.25

    sil = rep["unsupervised_clustering"]["silhouette_score_kmeans"]
    assert -1.0 <= sil <= 1.0
    assert len(rep["explicit_failure_cases"]) == 3
    assert rep["system_benchmarks"]["onnx"]["parity_ok"] is True
    assert rep["system_benchmarks"]["onnx"]["max_abs_diff"] < 1e-3

    # Verify domain-shift missingness indicators were excluded from tree splits.
    dropped = set(rep["data_summary"].get("dropped_shift_features", []))
    assert "arrivals_missing" in dropped
    assert "rain_missing" in dropped

    # Verify Onion model & scores exist.
    assert (MODEL_DIR / "lightgbm_screen.onnx").exists()
    assert not list(MODEL_DIR.glob("*.pkl")), "model bundles must not be pickled"
    for name in ("lgb.txt", "stack.npz", "stack.json"):
        assert (MODEL_DIR / "onion" / name).exists()
    scores = json.loads((MODEL_DIR / "market_scores.json").read_text(encoding="utf-8"))
    assert scores["seed"] == 42
    assert len(scores["markets"]) >= 40
    for s in scores["markets"].values():
        assert s["flag"] in ("look", "repeat", "normal")
        assert s["band"] in ("look", "borderline", "normal")
        assert (s["quiet"] >= 95) == (s["flag"] == "look"), "meter and label must agree"
        if s["flag"] == "look":
            assert s["gap_level"] <= 0, "a market above its peers is never flagged"


def test_onion_v4_evidence_sections() -> None:
    rep = json.loads((ROOT / "eval_report.json").read_text(encoding="utf-8"))
    ci = rep["statistics"]["holdout_ci95"]
    for k, v in ci.items():
        assert v["lo"] - 1e-9 <= v["v"] <= v["hi"] + 1e-9, k
    assert set(rep["unseen_pattern_suite"]) == {"ring5", "ring6", "ring7"}
    assert rep["unseen_pattern_suite"]["ring6"]["blind_test"] is False
    assert "oof_nested_selection" in rep["cv_results"]
    assert 0.0 <= rep["real_world"]["holdout_real_fpr"] <= 1.0
    assert rep["unsupervised_clustering"]["k_sweep"][0]["k"] == 2
    assert rep["system_benchmarks"]["saved_model"]["pickle_free"] is True
    assert rep["system_benchmarks"]["saved_model"]["sklearn_parity_max_abs_diff"] < 1e-9
    assert rep["system_benchmarks"]["saved_model"]["reload_max_abs_diff"] == 0.0
    manifest = json.loads((ROOT / "artifacts" / "eval_manifest.json").read_text(encoding="utf-8"))
    assert manifest["seed"] == 42
    assert manifest["prediction_sha256_prefix"] == rep["deterministic_flags"]["prediction_sha256_prefix"]
    import hashlib

    for rel, want in manifest["models"].items():
        assert hashlib.sha256((MODEL_DIR / rel).read_bytes()).hexdigest() == want, rel


def test_multicrop_eval_report_and_onnx() -> None:
    mc_path = MODEL_DIR / "multicrop_eval_report.json"
    if not mc_path.exists():
        pytest.skip("multicrop_eval_report.json not built")
    mc = json.loads(mc_path.read_text(encoding="utf-8"))
    _assert_finite(mc)
    assert mc["seed"] == 42

    for crop in ("tomato", "potato"):
        rep = mc["crops"][crop]
        cal = rep["locked_holdout_2025_2026"]["ensemble_calibrated"]
        assert cal["auprc"] >= 0.65, f"{crop} AUPRC too low: {cal['auprc']}"
        assert cal["macro_f1"] >= 0.60, f"{crop} Macro-F1 too low: {cal['macro_f1']}"
        assert rep["onnx"]["parity_ok"] is True
        assert rep["saved_model"]["pickle_free"] is True
        assert (MODEL_DIR / crop / "stack.json").exists()
        assert (MODEL_DIR / f"lightgbm_{crop}_v3.onnx").exists()
        assert len(rep["explicit_failure_cases"]) == 3
        assert rep["data_summary"]["judged_markets"] >= 50

    carrot = mc["crops"]["carrot_state_aggregate"]
    assert carrot["granularity"] == "state_aggregate"
    assert carrot["total_state_days"] >= 5000
    assert len(carrot["by_state"]) == 6


def test_web_public_crop_data_has_all_six_states() -> None:
    crops_dir = WEB_DATA / "crops"
    if not (crops_dir / "tomato.json").exists():
        pytest.skip("web crop json missing")

    for crop in ("tomato", "potato"):
        idx = json.loads((crops_dir / f"{crop}.json").read_text(encoding="utf-8"))
        states = {s["id"] for s in idx["states"] if s["markets"] > 0}
        assert states == {"TN", "KL", "KA", "AP", "TS", "MH"}, f"{crop} missing states: {states}"
        judged = sum(1 for m in idx["markets"] if m["flag"] in ("look", "repeat", "stale", "normal"))
        assert judged >= 50, f"{crop} has too few judged markets: {judged}"
        assert idx["totals"]["rows"] >= 100_000, f"{crop} should be backed by multi-year panel"

    carrot = json.loads((crops_dir / "carrot.json").read_text(encoding="utf-8"))
    sup = carrot.get("stateSupply", {})
    assert sup.get("granularity") == "state_aggregate"
    assert {s["state"] for s in sup.get("by_state", [])} == {"TN", "KL", "KA", "AP", "TS", "MH"}


def test_duckdb_multicrop_scores_table() -> None:
    if not DUCKDB_PATH.exists():
        pytest.skip("DuckDB not present in CI before db build")
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
        if "multicrop_market_scores" not in tables:
            pytest.skip("multicrop_market_scores not yet built")
        rows = con.execute("SELECT crop, COUNT(*) FROM multicrop_market_scores GROUP BY 1").fetchall()
        counts = dict(rows)
        assert counts.get("tomato", 0) >= 30
        assert counts.get("potato", 0) >= 20
        c_cnt = con.execute("SELECT COUNT(*) FROM carrot_state_daily_stats").fetchone()[0]
        assert c_cnt >= 5000
    finally:
        con.close()


def test_every_listed_market_has_its_price_series() -> None:
    """score.py rewrites onion series; it must not delete the other crops' series (regression)."""
    series = WEB_DATA / "series"
    have = {p.stem for p in series.glob("*.json")}
    blobs = {"onion": WEB_DATA / "index.json"} | {c: WEB_DATA / "crops" / f"{c}.json" for c in ("tomato", "potato", "carrot")}
    for crop, path in blobs.items():
        if not path.exists():
            continue
        ids = {m["id"] for m in json.loads(path.read_text(encoding="utf-8"))["markets"]}
        missing = sorted(ids - have)
        assert not missing, f"{crop}: {len(missing)} markets without a series, e.g. {missing[:3]}"
