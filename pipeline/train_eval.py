"""Train and evaluate the onion screening ensemble (deterministic, SEED = 42).

    python pipeline/train_eval.py                     # full run with Optuna (about 6 minutes, one thread)
    python pipeline/train_eval.py --use-saved-optuna  # reuse the last tuned LightGBM parameters

What it guarantees
  - One seed (42) for Python, NumPy, LightGBM (deterministic, row-wise, one thread), scikit-learn and Optuna TPE.
  - No shuffled splits: GroupKFold by market, forward TimeSeriesSplit, LeaveOneGroupOut by state.
  - The 2025-2026 holdout is scored once, after every choice was made on 2014-2024 data.
  - Weights and calibrator are chosen on out-of-fold predictions; `oof_nested_selection` repeats the choice with each
    fold held out, so its numbers carry no selection optimism.
  - The deployed limit is set per state by split-conformal calibration on untouched 2024 blocks (target: at most 5% of
    real blocks flagged), with a 5-10% "borderline" band where the screen abstains.

Three kinds of evidence, reported separately (labels are synthetic; no public ground truth of real cartels exists):
  1. synthetic detection   rings planted into real 2025-2026 prices (ring1-4, three strengths)
  2. unseen shapes         two ring families never used in training, and leave-one-ring-type-out
  3. real-world checks     flag rate on untouched prices by policy period and supply/rain shocks, and Kurnool 2021

Writes artifacts/eval_report.json (+ copy at repo root), artifacts/eval_manifest.json, docs/eval_report.md,
data/model/onion/ (saved ensemble, no pickle), data/model/lightgbm_screen.onnx, data/model/market_scores.json,
data/model/example.json, data/model/validation.json and data/model/case_kurnool.json.
"""
from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import time
import tracemalloc
from pathlib import Path
from typing import Any

import duckdb
import features as feat
import injections as inj
import lightgbm as lgb
import ml_stats as ms
import numpy as np
import optuna
import pandas as pd
import psutil
import score_markets as sm
import sklearn
import stack as stk
from config import (
    DEFAULT_OPTUNA_TRIALS,
    DOCS_DIR,
    DUCKDB_PATH,
    MODEL_DIR,
    ONION_POLICY_REGIMES,
    REPEAT_RULE_THRESHOLD,
    REPORTS_DIR,
    ROOT,
    SEED,
    ensure_dirs,
    seed_everything,
)
from sklearn.cluster import KMeans
from sklearn.ensemble import IsolationForest
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    davies_bouldin_score,
    f1_score,
    matthews_corrcoef,
    precision_score,
    recall_score,
    silhouette_score,
)
from sklearn.model_selection import GroupKFold, LeaveOneGroupOut, TimeSeriesSplit
from sklearn.preprocessing import StandardScaler

optuna.logging.set_verbosity(optuna.logging.WARNING)

# Re-exported for older callers and tests.
DROP_DEFAULT = inj.DROP_DEFAULT
STRENGTH = inj.STRENGTH
RINGS = inj.RINGS
snap = inj.snap
ring1_follow_discount = inj.ring1_follow_discount
ring2_hold_price = inj.ring2_hold_price
ring3_ceiling = inj.ring3_ceiling
ring4_slow_track = inj.ring4_slow_track
_build_dataset = inj.build_dataset
_fit_lgb = stk.fit_lgb

RECENT_FROM = "2024-01-01"          # untouched blocks from here on calibrate the per-state limits
ENAM_SLICE = ROOT / "artifacts" / "reports" / "enam_slice.json"  # from data/raw/enam_mandis.csv and enam_state_counts.csv
GLOBAL_FPR_CAP = 0.06               # the v3 single-threshold policy, kept as a reference
KURNOOL = {"market": "ap-kurnool", "state": "AP", "around": ("2021-06-01", "2021-10-31"),
           "claim": {"date": "2021-08-11", "source": "Deccan Chronicle",
                     "url": "https://www.deccanchronicle.com/nation/in-other-news/100821/onion-traders-make-farmers-cry-in-kurnool.html"}}


def compute_ece(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 10) -> float:
    return stk.ece(y_true, y_prob, n_bins)


def metric_bundle(y_true: np.ndarray, y_prob: np.ndarray, threshold: float | None = None, pred: np.ndarray | None = None) -> dict[str, float]:
    """All decision and ranking metrics. Decisions come from `pred` when given, else from `y_prob >= threshold`."""
    y_pred = (np.asarray(pred) if pred is not None else (y_prob >= threshold)).astype(int)
    out = {
        "threshold": round(float(threshold), 4) if threshold is not None else "per-state conformal",
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "balanced_accuracy": round(float(balanced_accuracy_score(y_true, y_pred)), 4),
        "macro_precision": round(float(precision_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "critical_precision": round(float(precision_score(y_true, y_pred, pos_label=1, zero_division=0)), 4),
        "macro_recall": round(float(recall_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "critical_recall": round(float(recall_score(y_true, y_pred, pos_label=1, zero_division=0)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "weighted_f1": round(float(f1_score(y_true, y_pred, average="weighted", zero_division=0)), 4),
        "mcc": round(float(matthews_corrcoef(y_true, y_pred)), 4),
        "auprc": round(float(average_precision_score(y_true, y_prob)), 4),
        "brier": round(float(brier_score_loss(y_true, np.clip(y_prob, 0.0, 1.0))), 5),
        "ece": compute_ece(y_true, y_prob),
    }
    return out


def reliability_bins(y: np.ndarray, p: np.ndarray, n_bins: int = 10) -> list[dict[str, float]]:
    edges = np.linspace(0, 1, n_bins + 1)
    out = []
    for i in range(n_bins):
        m = (p >= edges[i]) & ((p < edges[i + 1]) if i < n_bins - 1 else (p <= 1))
        if m.any():
            out.append({"lo": round(float(edges[i]), 2), "hi": round(float(edges[i + 1]), 2), "n": int(m.sum()), "mean_prob": round(float(p[m].mean()), 4), "observed": round(float(y[m].mean()), 4)})
    return out


def pr_curve(y: np.ndarray, p: np.ndarray, points: int = 40) -> list[dict[str, float]]:
    from sklearn.metrics import precision_recall_curve

    prec, rec, _ = precision_recall_curve(y, p)
    idx = np.unique(np.linspace(0, len(prec) - 1, points).astype(int))
    return [{"recall": round(float(rec[i]), 4), "precision": round(float(prec[i]), 4)} for i in idx]


def _tune_lightgbm(train_df: pd.DataFrame, feat_cols: list[str], n_trials: int = DEFAULT_OPTUNA_TRIALS) -> tuple[dict[str, Any], float]:
    """Optuna TPESampler(seed=42) + MedianPruner over GroupKFold(by market), maximising AUPRC."""
    x = train_df[feat_cols].to_numpy(dtype=np.float64)
    y = train_df["y"].to_numpy(dtype=int)
    w = train_df["w"].to_numpy(dtype=np.float64)
    splits = list(GroupKFold(n_splits=4).split(x, y, train_df["id"].to_numpy()))

    def objective(trial: optuna.Trial) -> float:
        params = {
            "learning_rate": trial.suggest_float("learning_rate", 0.02, 0.12, log=True),
            "num_leaves": trial.suggest_int("num_leaves", 7, 31),
            "min_child_samples": trial.suggest_int("min_child_samples", 30, 140),
            "subsample": trial.suggest_float("subsample", 0.65, 0.95),
            "subsample_freq": 1,
            "colsample_bytree": trial.suggest_float("colsample_bytree", 0.55, 0.95),
            "reg_alpha": trial.suggest_float("reg_alpha", 1e-3, 5.0, log=True),
            "reg_lambda": trial.suggest_float("reg_lambda", 0.5, 20.0, log=True),
            "num_boost_round": trial.suggest_int("num_boost_round", 120, 320),
        }
        scores: list[float] = []
        for step, (tr, va) in enumerate(splits):
            booster = stk.fit_lgb(x[tr], y[tr], w[tr], params, feat_cols)
            scores.append(float(average_precision_score(y[va], stk.lgb_proba(booster, x[va], feat_cols))))
            trial.report(float(np.mean(scores)), step)
            if trial.should_prune():
                raise optuna.TrialPruned()
        return float(np.mean(scores))

    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=SEED), pruner=optuna.pruners.MedianPruner(n_startup_trials=6, n_warmup_steps=1))
    study.optimize(objective, n_trials=n_trials, show_progress_bar=False)
    best = dict(study.best_params)
    best["subsample_freq"] = 1
    return best, round(float(study.best_value), 4)


def _export_onnx_and_verify(booster: lgb.Booster, x_sample: np.ndarray, feat_cols: list[str], out_path: Path) -> dict[str, Any]:
    """LightGBM member as ONNX (for edge/browser use) with an FP32 parity check."""
    import onnxruntime as ort
    from onnxmltools import convert_lightgbm
    from onnxmltools.convert.common.data_types import FloatTensorType

    model = convert_lightgbm(booster, initial_types=[("input", FloatTensorType([None, x_sample.shape[1]]))], zipmap=False, target_opset=15)
    out_path.write_bytes(model.SerializeToString())
    sess = ort.InferenceSession(str(out_path), providers=["CPUExecutionProvider"])
    batch = x_sample[:64].astype(np.float32)
    onnx_out = sess.run(None, {sess.get_inputs()[0].name: batch})[1][:, 1]
    diff = float(np.max(np.abs(stk.lgb_proba(booster, batch, feat_cols) - onnx_out)))
    return {"path": out_path.resolve().relative_to(ROOT.resolve()).as_posix(), "size_kb": round(out_path.stat().st_size / 1024.0, 1),
            "max_abs_diff": round(diff, 7), "parity_ok": bool(diff < 1e-3)}


def _select_threshold(y_true: np.ndarray, y_prob: np.ndarray) -> float:
    """Threshold with the best Macro-F1 (reference only)."""
    grid = np.linspace(0.20, 0.85, 66)
    scores = [float(f1_score(y_true, (y_prob >= t).astype(int), average="macro", zero_division=0)) for t in grid]
    return round(float(grid[int(np.argmax(scores))]), 4)


def _select_threshold_fpr_capped(y_true: np.ndarray, y_prob: np.ndarray, kinds: np.ndarray, max_real_fpr: float = GLOBAL_FPR_CAP) -> float:
    """v3 policy (reference only): one threshold maximising Macro-F1 with OOF real-block FPR <= cap."""
    real = kinds == "real"
    best_t, best_f1 = 0.90, -1.0
    for t in np.linspace(0.40, 0.97, 115):
        if float(np.mean(y_prob[real] >= t)) <= max_real_fpr:
            score = float(f1_score(y_true, (y_prob >= t).astype(int), average="macro", zero_division=0))
            if score > best_f1:
                best_f1, best_t = score, float(t)
    return round(best_t, 4)


def _git_sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _small_lgb_fit(x: np.ndarray, y: np.ndarray):  # type: ignore[no-untyped-def]
    booster = stk.fit_lgb(x, y, np.ones(len(y)), {"num_boost_round": 120, "num_leaves": 15, "learning_rate": 0.05, "min_child_samples": 40}, [f"f{i}" for i in range(x.shape[1])])
    return lambda xv: stk.lgb_proba(booster, xv, [f"f{i}" for i in range(x.shape[1])])


def _rates(frame: pd.DataFrame, col: str) -> dict[str, float | None]:
    return ms.market_rate(frame[col].to_numpy(), frame["id"].to_numpy())


def _app_validation(train_df: pd.DataFrame, ho: pd.DataFrame, shap_groups: dict[str, float], loro: dict[str, Any], old_blocks: dict[str, Any]) -> dict[str, Any]:
    """The numbers the app's "How it works" page shows, in its existing format. AI hits count only "look" (not "repeat")."""
    real = ho[ho["kind"] == "real"]
    innocent = ho[ho["kind"].isin(["resent", "drop", "shock"])]
    medium = ho[ho["strength"] == "medium"]

    def rings(frame: pd.DataFrame, col: str) -> dict[str, Any]:
        return {"ring1": _rates(frame[frame["kind"] == "ring1"], col), "ring2": _rates(frame[frame["kind"] == "ring2"], col)}

    methods = [{"id": mid, **rings(medium, col), "innocent": _rates(innocent, col), "real": _rates(real, col)} for mid, col in (("old", "old_flag"), ("rule", "rule_flag"), ("ai", "ai_look"))]
    by_state = []
    for st, g in ho.groupby("state"):
        gm = g[g["strength"] == "medium"]
        by_state.append({"state": st, "blocks": int((g["kind"] == "real").sum()), "markets": int(g["id"].nunique()), **rings(gm, "ai_look"),
                         "innocent": _rates(g[g["kind"].isin(["resent", "drop", "shock"])], "ai_look"), "real": _rates(g[g["kind"] == "real"], "ai_look")})
    strength = {s: rings(ho[ho["strength"] == s], "ai_look") for s in ("weak", "medium", "strong")}
    labels = {k: {"look": round(float(ho.loc[ho["kind"] == k, "ai_look"].mean()), 4), "repeat": round(float(ho.loc[ho["kind"] == k, "repeat_flag"].mean()), 4)}
              for k in ("real", "ring1", "ring2")}
    clues = [{"k": "steady", "share": shap_groups.get("variance_compression", 0.0)}, {"k": "still", "share": round(shap_groups.get("shape_rigidity", 0.0) + shap_groups.get("comovement", 0.0), 4)},
             {"k": "low", "share": shap_groups.get("persistent_level", 0.0)}, {"k": "other", "share": shap_groups.get("controls", 0.0)}]
    new_ring = {r: {"v": loro[r]["deployed_recall"], "lo": loro[r]["deployed_recall_ci"][0], "hi": loro[r]["deployed_recall_ci"][1]} for r in ("ring1", "ring2") if r in loro}
    ends = sorted(b["end_iso"] for bs in old_blocks.values() for b in bs)
    return {"blocks": int(len(real)), "markets": int(real["id"].nunique()), "states": int(real["state"].nunique()), "limit": 95,
            "trained": {"blocks": int((train_df["kind"] == "real").sum()), "markets": int(train_df["id"].nunique()), "from": int(ends[0][:4]), "to": int(ends[-1][:4])},
            "drop": DROP_DEFAULT, "methods": methods, "byState": by_state, "strength": strength, "newRing": new_ring or None, "labels": labels,
            "clues": clues, "model": "v4 ensemble; per-state conformal limits; ai counts only look"}


def run_all(n_trials: int = DEFAULT_OPTUNA_TRIALS, use_saved_optuna: bool = False) -> dict[str, Any]:
    seed_everything(SEED)
    ensure_dirs()
    tracemalloc.start()
    t0 = time.perf_counter()

    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        hist_df = con.execute("SELECT * FROM onion_history ORDER BY id, date").df()
        live_df = con.execute("SELECT * FROM onion_daily ORDER BY id, date").df()
        meta_df = con.execute("SELECT * FROM markets_meta WHERE crop = 'onion'").df()
    finally:
        con.close()
    hist_markets = json.loads((ROOT / "data/history/markets.json").read_text(encoding="utf-8"))
    live_markets = json.loads((ROOT / "data/clean/markets.json").read_text(encoding="utf-8"))["markets"]
    places = json.loads((ROOT / "data/clean/places.json").read_text(encoding="utf-8"))
    rain_map = json.loads((ROOT / "data/clean/rain.json").read_text(encoding="utf-8"))

    old_blocks = feat.make_causal_blocks(hist_df, hist_markets, rain_map=rain_map, places=places)
    new_blocks = feat.make_causal_blocks(live_df, live_markets, rain_map=rain_map, places=places)
    print(f"[v4] history blocks {sum(map(len, old_blocks.values()))} ({len(old_blocks)} markets) | holdout blocks {sum(map(len, new_blocks.values()))} ({len(new_blocks)} markets)", flush=True)

    train_df = inj.build_dataset(old_blocks, SEED, include_all_strengths=False)
    holdout_df = inj.build_dataset(new_blocks, SEED + 500, include_all_strengths=True)
    matched_df = inj.build_dataset(new_blocks, SEED + 500, include_all_strengths=False)
    unseen_df = inj.unseen_suite(new_blocks)

    # Missingness flags and features constant in 2014-2024 would only encode the train/holdout era, not behaviour.
    drop_shift_cols = {"arrivals_missing", "rain_missing"} | {c for c in feat.FEATURE_NAMES if train_df[c].std() < 1e-8}
    feat_cols = [c for c in feat.FEATURE_NAMES if c not in drop_shift_cols]
    print(f"[v4] features {len(feat_cols)}/{len(feat.FEATURE_NAMES)}; dropped {sorted(drop_shift_cols)}", flush=True)

    def arrays(df: pd.DataFrame) -> tuple[np.ndarray, ...]:
        return (df[feat_cols].to_numpy(dtype=np.float64), df["y"].to_numpy(dtype=int), df["w"].to_numpy(dtype=np.float64), df["id"].to_numpy(),
                df["state"].to_numpy(), df["kind"].to_numpy(), df["end_iso"].to_numpy())

    X_tr, y_tr, w_tr, g_tr, st_tr, k_tr, e_tr = arrays(train_df)
    X_ho, y_ho, _, g_ho, st_ho, k_ho, _ = arrays(holdout_df)

    # 1. LightGBM hyperparameters (Optuna TPE, GroupKFold by market, AUPRC).
    saved = REPORTS_DIR / "eval_report.json"
    if use_saved_optuna and saved.exists():
        prev = json.loads(saved.read_text(encoding="utf-8"))["optuna"]
        best_params, optuna_auprc, n_trials = dict(prev["best_params"]), float(prev["best_auprc"]), int(prev.get("trials", n_trials))
        print(f"[v4] reusing Optuna parameters (AUPRC {optuna_auprc})", flush=True)
    else:
        best_params, optuna_auprc = _tune_lightgbm(train_df, feat_cols, n_trials)
        print(f"[v4] Optuna best GroupKFold AUPRC {optuna_auprc}", flush=True)

    # 2. Ensemble: out-of-fold members, weights, calibrator, nested re-selection, per-state conformal limits.
    spread = sm.screen_spread(train_df)
    screens = sm.screen_reference(train_df, spread)
    fit = stk.fit_stack(X_tr, y_tr, w_tr, g_tr, k_tr, st_tr, e_tr, best_params, feat_cols, RECENT_FROM,
                        meta={"crop": "onion", "seed": SEED, "trained_on": "2014-2024", "screens": screens, "lgb_params": best_params})
    S = fit.stack
    v3_threshold = _select_threshold_fpr_capped(y_tr, fit.oof_cal, k_tr)
    oof_bands = S.decide(fit.oof_cal, st_tr)
    nested_bands = stk.decide(fit.nested_cal, st_tr, S.limits)
    print(f"[v4] weights {S.weights}; calibrator {S.calibrator['kind']}; pooled limits look {S.limits['pooled']['look']:.4f} border {S.limits['pooled']['border']:.4f}", flush=True)

    # 3. Forward-chaining check on 2014-2024 (LightGBM member).
    order = np.argsort(e_tr)
    ts_ap, ts_f1 = [], []
    for tr_i, va_i in TimeSeriesSplit(n_splits=4).split(order):
        tr_idx, va_idx = order[tr_i], order[va_i]
        if len(np.unique(y_tr[va_idx])) < 2:
            continue
        p = stk.lgb_proba(stk.fit_lgb(X_tr[tr_idx], y_tr[tr_idx], w_tr[tr_idx], best_params, feat_cols), X_tr[va_idx], feat_cols)
        ts_ap.append(float(average_precision_score(y_tr[va_idx], p)))
        ts_f1.append(float(f1_score(y_tr[va_idx], (p >= 0.5).astype(int), average="macro", zero_division=0)))

    # 4. The locked 2025-2026 holdout, scored once.
    parts_h = S.components(X_ho)
    p_cal_h = parts_h["cal"]
    bands_h = S.decide(p_cal_h, st_ho)
    look_h = bands_h == "look"
    ho = holdout_df[["id", "state", "kind", "strength", "y", "repeated", "end_iso"]].copy()
    ho["prob"], ho["band"], ho["ai_look"] = p_cal_h, bands_h, look_h.astype(int)
    ho["repeat_flag"] = ho["repeated"].astype(int)
    old_h, rule_h = sm.screen_scores(holdout_df, spread)
    ho["old_flag"], ho["rule_flag"] = (old_h > screens["old_limit"]).astype(int), (rule_h > screens["rule_limit"]).astype(int)

    cal_metrics = metric_bundle(y_ho, p_cal_h, pred=look_h)
    cal_metrics["abstain_rate"] = round(float(np.mean(bands_h == "borderline")), 4)
    answered = bands_h != "borderline"
    selective = metric_bundle(y_ho[answered], p_cal_h[answered], pred=look_h[answered])
    pattern_breakdown = {}
    for (kind, strength), g in ho.groupby(["kind", "strength"], sort=True):
        pattern_breakdown[f"{kind}_{strength}" if strength else kind] = {"n": len(g), "ai_flag_rate": round(float(g["ai_look"].mean()), 4),
                                                                       "borderline_rate": round(float((g["band"] == "borderline").mean()), 4),
                                                                       "repeat_flag_rate": round(float(g["repeat_flag"].mean()), 4), "mean_prob": round(float(g["prob"].mean()), 4)}

    # Fully unsupervised IsolationForest: fit on every training row, labels never seen (contrast with the novelty member).
    sc_all = StandardScaler().fit(X_tr)
    iso_unsup = IsolationForest(n_estimators=200, contamination="auto", random_state=SEED, n_jobs=1).fit(sc_all.transform(X_tr))
    s_unsup = -iso_unsup.score_samples(sc_all.transform(X_ho))
    unsup_limit = float(np.quantile(-iso_unsup.score_samples(sc_all.transform(X_tr[k_tr == "real"])), 0.95))

    # 5. Statistics: market-bootstrap intervals and paired tests against simpler screens.
    baselines = {
        "lightgbm_only": (parts_h["lgb"], parts_h["lgb"] >= v3_threshold),
        "logistic_screens": (parts_h["lr"], parts_h["lr"] >= 0.5),
        "isolation_forest_novelty": (parts_h["iso"], parts_h["iso"] >= 0.5),
        "isolation_forest_unsupervised": (s_unsup, s_unsup >= unsup_limit),
        "variance_screen_old": (old_h, old_h > screens["old_limit"]),
        "rule_screen": (rule_h, rule_h > screens["rule_limit"]),
        "ensemble_global_threshold_v3": (p_cal_h, p_cal_h >= v3_threshold),
    }
    paired = {name: {"auprc": ms.paired_auprc(y_ho, p_cal_h, prob, g_ho), "mcnemar": ms.mcnemar(y_ho, look_h.astype(int), pred.astype(int)),
                     "baseline_auprc": round(float(average_precision_score(y_ho, prob)), 4),
                     "baseline_macro_f1": round(float(f1_score(y_ho, pred.astype(int), average="macro", zero_division=0)), 4)}
              for name, (prob, pred) in baselines.items()}
    stats = {"holdout_ci95": ms.bootstrap_ci(y_ho, look_h.astype(int), p_cal_h, g_ho), "oof_nested_ci95": ms.bootstrap_ci(y_tr, (nested_bands == "look").astype(int), fit.nested_cal, g_tr, b=300),
             "paired_tests_vs_baselines": paired, "bootstrap": {"resamples": ms.B_DEFAULT, "unit": "market", "seed": SEED}}

    # 6. Why holdout scores differ from cross-validation (distribution shift diagnosis).
    real_tr, real_ho = k_tr == "real", k_ho == "real"
    adv_auc = ms.adversarial_auc(X_tr[real_tr], X_ho[real_ho], g_tr[real_tr], g_ho[real_ho], _small_lgb_fit)
    behaviour = [i for i, c in enumerate(feat_cols) if c not in feat.FEATURE_GROUPS["controls"]]
    adv_auc_behaviour = ms.adversarial_auc(X_tr[real_tr][:, behaviour], X_ho[real_ho][:, behaviour], g_tr[real_tr], g_ho[real_ho], _small_lgb_fit)
    psi = sorted(({"feature": c, "psi": ms.psi(X_tr[real_tr][:, i], X_ho[real_ho][:, i])} for i, c in enumerate(feat_cols)), key=lambda d: -d["psi"])
    Xm, ym = matched_df[feat_cols].to_numpy(dtype=np.float64), matched_df["y"].to_numpy(dtype=int)
    pm = S.components(Xm)["cal"]
    matched = metric_bundle(ym, pm, pred=S.decide(pm, matched_df["state"].to_numpy()) == "look")
    oof_cal_metrics = metric_bundle(y_tr, fit.oof_cal, pred=oof_bands == "look")
    shift = {"adversarial_auc_real_blocks": adv_auc, "adversarial_auc_behaviour_features_only": adv_auc_behaviour, "psi_top": psi[:10], "psi_over_0_25": [d["feature"] for d in psi if d["psi"] > 0.25],
             "holdout_matched_recipe": matched,
             "explanation": ("The fixed-recipe holdout plants every ring at full length (start day 0) with a 5% discount and has no 'calm' look-alikes, "
                             "while training draws 2-10% discounts, 40% late starts and calm look-alikes. Scoring the same holdout markets with the "
                             f"training recipe gives Macro-F1 {matched['macro_f1']} and critical recall {matched['critical_recall']} versus "
                             f"{cal_metrics['macro_f1']} / {cal_metrics['critical_recall']} on the fixed recipe and {oof_cal_metrics['macro_f1']} / "
                             f"{oof_cal_metrics['critical_recall']} out-of-fold; the rest of the gap is era shift in untouched prices "
                             f"(adversarial AUC {adv_auc} with era-coded controls such as season and policy period, {adv_auc_behaviour} on price-behaviour features only).")}

    # 7. Unseen shapes: two families never trained on, and leave-one-ring-type-out.
    Xu = unseen_df[feat_cols].to_numpy(dtype=np.float64)
    pu = S.components(Xu)["cal"]
    bu = S.decide(pu, unseen_df["state"].to_numpy())
    neg = y_ho == 0
    unseen = {}
    for fam in sorted(inj.UNSEEN_RINGS):
        m = (unseen_df["kind"] == fam).to_numpy()
        yy = np.r_[np.ones(m.sum()), np.zeros(neg.sum())]
        unseen[fam] = {"n": int(m.sum()), "blind_test": fam not in inj.DESIGN_INFORMED_RINGS, "deployed_recall": round(float(np.mean(bu[m] == "look")), 4), "borderline_rate": round(float(np.mean(bu[m] == "borderline")), 4),
                       "recall_ci": [v for v in ms.market_rate((bu[m] == "look").astype(float), unseen_df.loc[m, "id"].to_numpy()).values()][1:],
                       "auprc_vs_holdout_negatives": round(float(average_precision_score(yy, np.r_[pu[m], p_cal_h[neg]])), 4)}
    loro = {}
    for unseen_ring in sorted(RINGS):
        keep = k_tr != unseen_ring
        b_un = stk.fit_lgb(X_tr[keep], y_tr[keep], w_tr[keep], best_params, feat_cols)
        ring_rows = k_ho == unseen_ring
        p_l = stk.lgb_proba(b_un, X_ho, feat_cols)
        p_b = 0.70 * p_l + 0.30 * parts_h["iso"]
        # Deployed-style limit for the model that never saw this ring: 95th percentile of its scores on real training blocks.
        lim = float(np.quantile(stk.lgb_proba(b_un, X_tr[k_tr == "real"], feat_cols), 1 - stk.ALPHA_LOOK))
        hit = (p_l[ring_rows] >= lim).astype(float)
        ci = ms.market_rate(hit, g_ho[ring_rows])
        mask = ring_rows | (y_ho == 0)
        loro[unseen_ring] = {"lgb_only_recall": round(float(np.mean(p_l[ring_rows] >= 0.5)), 4), "hybrid_with_unsupervised_recall": round(float(np.mean(p_b[ring_rows] >= 0.5)), 4),
                             "deployed_recall": round(float(hit.mean()), 4), "deployed_recall_ci": [ci["lo"], ci["hi"]],
                             "auprc": round(float(average_precision_score(y_ho[mask], p_b[mask])), 4), "n_ring": int(ring_rows.sum())}

    # 8. Leave-one-state-out (LightGBM member at the v3 reference threshold).
    loso = []
    for tr_i, va_i in LeaveOneGroupOut().split(X_tr, y_tr, st_tr):
        p = stk.lgb_proba(stk.fit_lgb(X_tr[tr_i], y_tr[tr_i], w_tr[tr_i], best_params, feat_cols), X_tr[va_i], feat_cols)
        loso.append({"state": str(st_tr[va_i][0]), "rows": len(va_i), **metric_bundle(y_tr[va_i], p, v3_threshold)})

    # 9. Real-world checks on untouched prices (no labels needed: a good screen stays quiet on ordinary shocks).
    real_oof = train_df.loc[real_tr, ["id", "state", "end_iso", "policy_regime", "arrivals_z", "rain_14d_mm"]].copy()
    real_oof["look"] = (oof_bands[real_tr] == "look").astype(float)
    real_hold = holdout_df.loc[real_ho, ["id", "state", "end_iso", "policy_regime", "arrivals_z", "rain_14d_mm"]].copy()
    real_hold["look"] = look_h[real_ho].astype(float)
    both = pd.concat([real_oof, real_hold])
    regime_names = {code: name for _, _, code, name in ONION_POLICY_REGIMES}
    by_regime = {regime_names.get(int(code), str(code)): {"blocks": len(g), **ms.market_rate(g["look"].to_numpy(), g["id"].to_numpy())} for code, g in both.groupby("policy_regime")}
    shocks = {"supply_glut_arrivals_z_gt_2": both[both["arrivals_z"] > 2], "supply_shortfall_arrivals_z_lt_-2": both[both["arrivals_z"] < -2],
              "heavy_rain_14d_gt_150mm": both[both["rain_14d_mm"] > 150], "ordinary": both[(both["arrivals_z"].abs() <= 2) & (both["rain_14d_mm"] <= 150)]}
    real_world: dict[str, Any] = {
        "holdout_real_fpr": round(float(look_h[real_ho].mean()), 4), "holdout_real_borderline": round(float(np.mean(bands_h[real_ho] == "borderline")), 4),
        "holdout_real_fpr_by_state": {st: round(float(look_h[real_ho & (st_ho == st)].mean()), 4) for st in sorted(set(st_ho[real_ho]))},
        "holdout_real_fpr_global_threshold_v3": round(float(np.mean(p_cal_h[real_ho] >= v3_threshold)), 4),
        "oof_real_fpr": round(float(real_oof["look"].mean()), 4), "flag_rate_by_policy_regime": by_regime,
        "flag_rate_in_shocks": {k: {"blocks": len(v), **ms.market_rate(v["look"].to_numpy(), v["id"].to_numpy())} for k, v in shocks.items() if len(v)},
        "precision_at_k": {"status": "N/A", "reason": "no reviewed field labels for live flags yet; feedback votes are collected in the app for this"},
        # Measured by pipeline/enam.py slice from the Ministry's eNAM list (data/raw/enam_mandis.csv) on 2025-2026 stretches.
        "enam_slice": (json.loads(ENAM_SLICE.read_text(encoding="utf-8")) if ENAM_SLICE.exists() else
                       {"status": "NOT RUN", "reason": "run pipeline/enam.py then pipeline/enam.py slice (official list: data.gov.in 3b13a9de-bbcf-4408-8096-d93e8ab3e950)"}),
    }

    # Kurnool 2021: a market where an official spoke of collusion. Trained without any Andhra Pradesh market.
    no_ap = st_tr != KURNOOL["state"]
    b_no_ap = stk.fit_lgb(X_tr[no_ap], y_tr[no_ap], w_tr[no_ap], best_params, feat_cols)
    lim_no_ap = float(np.quantile(stk.lgb_proba(b_no_ap, X_tr[no_ap & real_tr], feat_cols), 1 - stk.ALPHA_LOOK))
    normal_no_ap = np.sort(stk.lgb_proba(b_no_ap, X_tr[no_ap & real_tr], feat_cols))
    kb = old_blocks.get(KURNOOL["market"], [])
    kurnool: dict[str, Any] = {"available": False}
    if kb:
        kv = [feat.vector_for_block(b) for b in kb]
        pk = stk.lgb_proba(b_no_ap, np.array([[r[c] for c in feat_cols] for r in kv]), feat_cols)
        blocks_k = [{"from": b["start_iso"], "to": b["end_iso"], "prob": round(float(p), 4), "score": round(100 * float(np.searchsorted(normal_no_ap, p)) / len(normal_no_ap), 1),
                     "persistent_gap_mean": round(float(r["persistent_gap_mean"]), 4),
                     "label": "repeat" if r["raw_repeats"] >= REPEAT_RULE_THRESHOLD else ("look" if p >= lim_no_ap else "normal")} for b, r, p in zip(kb, kv, pk)]
        lo, hi = KURNOOL["around"]
        around = [x for x in blocks_k if x["from"] <= hi and x["to"] >= lo]
        kurnool = {"available": True, "trained_without_state": "AP", "limit": "95th percentile of in-sample real blocks (lenient)", "around_2021_08_11": around,
                   "any_flagged_around_claim": any(x["label"] == "look" for x in around), "peak_prob_around_claim": round(max((x["prob"] for x in around), default=0.0), 4),
                   "mean_persistent_gap_2021": round(float(np.mean([x["persistent_gap_mean"] for x in around])), 4) if around else 0.0}
        app_case = {"market": "Kurnool", "claim": KURNOOL["claim"], "trainedWithout": "AP", "limitPercentile": 95,
                    "blocks": [{k: x[k] for k in ("from", "to", "score", "label")} for x in blocks_k],
                    "around": {"from": lo, "to": hi, "blocks": [{k: x[k] for k in ("from", "to", "score", "label")} for x in around], "anyFlag": any(x["label"] != "normal" for x in around)}}
        (MODEL_DIR / "case_kurnool.json").write_text(json.dumps(app_case, indent=1), encoding="utf-8", newline="\n")
    real_world["kurnool_2021"] = {k: kurnool[k] for k in ("available", "any_flagged_around_claim", "peak_prob_around_claim") if k in kurnool}

    # 10. Clustering without labels: legacy k=2 figure plus a full sweep and density clustering.
    cluster_cols = ["d_cv", "d_steady", "d_still", "d_swing", "raw_var_ratio_peers", "d_skew", "d_kurtosis", "d_repeats", "raw_lag1_autocorr", "persistent_gap_mean"]
    Xc = StandardScaler().fit_transform(holdout_df[cluster_cols].to_numpy(dtype=np.float64))
    km = KMeans(n_clusters=2, n_init=20, random_state=SEED).fit(Xc)
    sweep = ms.cluster_sweep(holdout_df[cluster_cols].to_numpy(dtype=np.float64), y_ho)
    clustering = {"algorithm": "KMeans(k=2, n_init=20, random_state=42)", "features_used": cluster_cols,
                  "silhouette_score_kmeans": round(float(silhouette_score(Xc, km.labels_, sample_size=min(2500, len(Xc)), random_state=SEED)), 4),
                  "silhouette_score_ground_truth": round(float(silhouette_score(Xc, y_ho, sample_size=min(2500, len(Xc)), random_state=SEED)), 4),
                  "davies_bouldin_index": round(float(davies_bouldin_score(Xc, km.labels_)), 4), "k_sweep": sweep["k_sweep"],
                  "best_k_by_silhouette": sweep["best_k_by_silhouette"], "hdbscan": sweep["hdbscan"],
                  "reading": "Low silhouette is expected: planted rings are small perturbations of real blocks, so they do not form separate clusters; the supervised screen is needed."}

    # 11. Explanations: exact TreeSHAP of the LightGBM member on untouched holdout blocks.
    contrib = S.contributions(X_ho[real_ho])
    mean_abs = np.abs(contrib).mean(axis=0)
    share = mean_abs / (float(mean_abs.sum()) + 1e-12)
    shap_by_feature = sorted(({"feature": c, "mean_abs_shap": round(float(v), 5), "share": round(float(s), 4)} for c, v, s in zip(feat_cols, mean_abs, share)), key=lambda d: -d["mean_abs_shap"])
    shap_by_group = {grp: round(float(sum(share[feat_cols.index(c)] for c in cols if c in feat_cols)), 4) for grp, cols in feat.FEATURE_GROUPS.items()}

    # 12. Save the ensemble (no pickle), check it reloads bit-identically, export the LightGBM member to ONNX.
    hashes = S.save(MODEL_DIR / "onion")
    S2 = stk.Stack.load(MODEL_DIR / "onion")
    reload_diff = float(np.max(np.abs(S2.components(X_ho)["cal"] - p_cal_h)))
    parity = stk.parity(S, fit.members, X_ho)
    onnx_info = _export_onnx_and_verify(S.booster, X_ho, feat_cols, MODEL_DIR / "lightgbm_screen.onnx")
    stk.write_booster(S.booster, MODEL_DIR / "lightgbm_v3.txt")

    # 13. Score every live market with the saved model, exactly as the daily refresh does.
    scores = sm.write_scores(S2, new_blocks, live_df, meta_df)
    (MODEL_DIR / "validation.json").write_text(json.dumps(_app_validation(train_df, ho, shap_by_group, loro, old_blocks), indent=1), encoding="utf-8", newline="\n")

    # 14. Failure cases taken from the results.
    failure_cases = [{"case": "Kurnool APMC (Aug 2021): chronic low price not flagged", "market_id": KURNOOL["market"], "window": "2021-06 to 2021-10",
                      "observed": f"peak prob {kurnool.get('peak_prob_around_claim', 'N/A')}, flagged {kurnool.get('any_flagged_around_claim', False)}",
                      "root_cause": "A ring that keeps prices low for years becomes the market's own baseline; without auction bids the level screen cannot separate it from quality or transport discounts."}]
    weak = ho[(ho["kind"] == "ring1") & (ho["strength"] == "weak")].sort_values("prob").head(1)
    if not weak.empty:
        r = weak.iloc[0]
        failure_cases.append({"case": f"Weak follow-and-discount ring missed ({r['id']})", "market_id": str(r["id"]), "window": "ring1 weak: 50% damping, 5% discount",
                              "observed": f"calibrated prob {float(r['prob']):.3f}, label {r['band']}",
                              "root_cause": "Halving the market's own swings stays inside normal day-to-day noise of thin markets with few peers."})
    top_real = ho[ho["kind"] == "real"].sort_values("prob", ascending=False).head(1)
    if not top_real.empty:
        r = top_real.iloc[0]
        failure_cases.append({"case": f"Highest-scoring untouched block ({r['id']}, {r['end_iso']})", "market_id": str(r["id"]), "window": str(r["end_iso"]),
                              "observed": f"calibrated prob {float(r['prob']):.3f}, label {r['band']}",
                              "root_cause": "Flat prices during closures, festivals or a single dominant lot look like rigidity; field review decides."})

    # 15. Speed and memory of the saved model.
    one = X_ho[:1]
    t_one = time.perf_counter()
    for _ in range(50):
        S2.components(one)
    ms_single = (time.perf_counter() - t_one) / 50 * 1000.0
    t_b = time.perf_counter()
    S2.components(X_ho[:500])
    ms_batch_item = (time.perf_counter() - t_b) / min(500, len(X_ho)) * 1000.0
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    digest = hashlib.sha256(np.round(p_cal_h, 6).tobytes()).hexdigest()[:16]

    prev_val = ROOT / "web/public/data/validation.json"
    prev = json.loads(prev_val.read_text(encoding="utf-8")) if prev_val.exists() else {}
    report: dict[str, Any] = {
        "schema_version": "4.0.0",
        "seed": SEED,
        "deterministic_flags": {"lightgbm_deterministic": True, "lightgbm_force_row_wise": True, "lightgbm_num_threads": 1, "optuna_sampler": "TPESampler(seed=42)",
                                "optuna_pruner": "MedianPruner", "cv_strategy": "GroupKFold(market) + TimeSeriesSplit + LeaveOneGroupOut(state)",
                                "causal_past_only_baseline": True, "prediction_sha256_prefix": digest},
        "data_summary": {"train_years": "2014-2024", "train_markets": len(old_blocks), "train_blocks": int(sum(map(len, old_blocks.values()))), "train_rows_with_injections": len(train_df),
                         "holdout_years": "2025-2026 (locked)", "holdout_markets": len(new_blocks), "holdout_blocks": int(sum(map(len, new_blocks.values()))),
                         "holdout_rows_with_injections": len(holdout_df), "feature_count": len(feat_cols), "dropped_shift_features": sorted(drop_shift_cols),
                         "calibrator_selected": S.calibrator["kind"], "ensemble_weights": dict(zip(("lgb", "extra_trees", "logistic", "isolation_forest"), S.weights)),
                         "msp_note": "India has no statutory MSP for onion; DGFT/MoF export-duty, MEP and ban periods are used as controls instead.",
                         "enam_note": "eNAM status stays unknown until the official eNAM mandi list is provided."},
        "label_provenance": {"synthetic_detection": "rings planted into real prices; measures detection of known shapes, not real-world cartel prevalence",
                             "unseen_shapes": "ring5/ring7 blind families, ring6 (shaped the lead-lag feature, so not blind) and leave-one-ring-type-out", "real_world": "flag rates on untouched prices and the Kurnool 2021 case"},
        "optuna": {"trials": n_trials, "metric": "GroupKFold AUPRC", "best_auprc": optuna_auprc, "best_params": best_params},
        "decision_policy": {"rule": "per-state split-conformal limits on untouched 2024 blocks (OOF scores)", "alpha_look": stk.ALPHA_LOOK, "alpha_borderline": stk.ALPHA_BORDER,
                            "limits": S.limits, "v3_reference_global_threshold": v3_threshold,
                            "deployment_guards": ["repeat (copied-forward prices) overrides look", "look downgraded when the market sells above its peers", "look downgraded on Kerala variety mismatch"]},
        "cv_results": {"oof_ensemble_raw": metric_bundle(y_tr, fit.oof_raw, v3_threshold), "oof_ensemble_calibrated": oof_cal_metrics,
                       "oof_nested_selection": metric_bundle(y_tr, fit.nested_cal, pred=nested_bands == "look"),
                       "selection_optimism_macro_f1": round(oof_cal_metrics["macro_f1"] - metric_bundle(y_tr, fit.nested_cal, pred=nested_bands == "look")["macro_f1"], 4),
                       "calibration_cv_ece": fit.calibration_ece,
                       "timeseries_split_mean_auprc": round(float(np.mean(ts_ap)), 4) if ts_ap else None,
                       "timeseries_split_mean_macro_f1": round(float(np.mean(ts_f1)), 4) if ts_f1 else None},
        "locked_holdout_2025_2026": {"operating_threshold_policy": "per-state split-conformal (alpha 5%), borderline band 5-10%",
                                     "oof_real_fpr_at_threshold": real_world["oof_real_fpr"], "ensemble_calibrated": cal_metrics, "selective_answered_only": selective,
                                     "ensemble_calibrated_global_threshold_v3": metric_bundle(y_ho, p_cal_h, v3_threshold),
                                     "ensemble_raw": metric_bundle(y_ho, parts_h["raw"], v3_threshold), "lightgbm_only": metric_bundle(y_ho, parts_h["lgb"], v3_threshold),
                                     "isolation_forest_unsupervised": metric_bundle(y_ho, parts_h["iso"], 0.50),
                                     "isolation_forest_fully_unsupervised": metric_bundle(y_ho, s_unsup, unsup_limit),
                                     "pattern_breakdown": pattern_breakdown},
        "statistics": stats,
        "shift_diagnosis": shift,
        "unseen_pattern_suite": unseen,
        "leave_one_ring_type_out": loro,
        "leave_one_state_out": loso,
        "real_world": real_world,
        "calibration": {"reliability_bins": reliability_bins(y_ho, p_cal_h), "ece_holdout": cal_metrics["ece"], "brier_holdout": cal_metrics["brier"]},
        "curves": {"pr": pr_curve(y_ho, p_cal_h)},
        "unsupervised_clustering": clustering,
        "shap": {"by_group": shap_by_group, "top_features": shap_by_feature[:15], "method": "LightGBM exact TreeSHAP (pred_contrib) on untouched holdout blocks"},
        "kurnool_2021_real_world_test": kurnool,
        "live_flags": pd.Series([s["flag"] for s in scores.values()]).value_counts().to_dict(),
        "non_ml_verified_checks": {"boards": prev.get("boards"), "next_sell_or_wait": prev.get("next"), "cross_check": prev.get("crossCheck")},
        "system_benchmarks": {"inference_ms_single_block": round(ms_single, 3), "inference_ms_per_item_batch500": round(ms_batch_item, 4), "python_inference_ms_per_item": round(ms_batch_item, 4),
                              "tracemalloc_peak_mb": round(peak / 1048576, 1), "process_rss_mb": round(psutil.Process().memory_info().rss / 1048576, 1),
                              "total_train_eval_seconds": round(time.perf_counter() - t0, 2), "onnx": onnx_info,
                              "saved_model": {"format": stk.FORMAT, "sha256": hashes, "sklearn_parity_max_abs_diff": max(v for k, v in parity.items() if k != "ok"),
                                              "reload_max_abs_diff": reload_diff, "pickle_free": True}},
        "explicit_failure_cases": failure_cases[:3],
        "known_blind_spots": blind_spots(unseen, loro, real_world),
    }
    for path in (REPORTS_DIR / "eval_report.json", ROOT / "eval_report.json"):
        path.write_text(json.dumps(report, indent=2), encoding="utf-8", newline="\n")
    write_manifest(report, hashes)
    _write_markdown(report, DOCS_DIR / "eval_report.md")
    print(json.dumps(cal_metrics, indent=1))
    print(f"[v4] real FPR holdout {real_world['holdout_real_fpr']} | nested OOF Macro-F1 {report['cv_results']['oof_nested_selection']['macro_f1']} | sha {digest}", flush=True)
    return report


def blind_spots(unseen: dict[str, Any], loro: dict[str, Any], real_world: dict[str, Any]) -> list[str]:
    """Weaknesses read off the results, so the report and the app never overstate what the screen can see."""
    out = [f"{k}: only {v['deployed_recall']:.0%} of planted blocks reach the limit (never-trained shape)" for k, v in unseen.items() if v["deployed_recall"] < 0.5]
    out += [f"{k} left out of training: {v['deployed_recall']:.0%} recall at a deployed-style limit" for k, v in loro.items() if v["deployed_recall"] < 0.5]
    shocks = real_world.get("flag_rate_in_shocks", {})
    base = (shocks.get("ordinary") or {}).get("v") or 0.0
    out += [f"untouched blocks in '{k.replace('_', ' ')}' are flagged {v['v']:.0%} of the time vs {base:.0%} ordinarily (n={v['blocks']})"
            for k, v in shocks.items() if k != "ordinary" and v.get("v") is not None and v["v"] > 2 * base]
    if not real_world.get("kurnool_2021", {}).get("any_flagged_around_claim"):
        out.append("a long-running low-price habit (Kurnool 2021) is not flagged: the market's own past already contains it")
    return out


def write_manifest(report: dict[str, Any], model_hashes: dict[str, str]) -> None:
    """Everything needed to reproduce the run: code version, seed, data hashes, split rule, model hashes."""
    reg_path = ROOT / "artifacts/dataset_registry.json"
    registry = json.loads(reg_path.read_text(encoding="utf-8")) if reg_path.exists() else {"datasets": []}
    manifest = {
        "git_sha": _git_sha(), "seed": SEED, "python": platform.python_version(),
        "libraries": {"lightgbm": lgb.__version__, "scikit-learn": sklearn.__version__, "numpy": np.__version__, "pandas": pd.__version__, "optuna": optuna.__version__},
        "split_rule": "train 2014-2024 (GroupKFold by market, 5 folds); locked holdout 2025-2026; limits from untouched blocks ending 2024",
        "datasets": {d["id"]: d.get("sha256") for d in registry.get("datasets", [])},
        "models": {f"onion/{k}": v for k, v in model_hashes.items()},
        "prediction_sha256_prefix": report["deterministic_flags"]["prediction_sha256_prefix"],
        "headline": {k: report["locked_holdout_2025_2026"]["ensemble_calibrated"][k] for k in ("macro_f1", "critical_recall", "auprc", "ece")},
    }
    (REPORTS_DIR.parent / "eval_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8", newline="\n")


def _write_markdown(r: dict[str, Any], out_path: Path) -> None:
    ho = r["locked_holdout_2025_2026"]
    cal, ci = ho["ensemble_calibrated"], r["statistics"]["holdout_ci95"]
    rows = [("Macro-F1", "macro_f1"), ("Weighted-F1", "weighted_f1"), ("Critical recall", "critical_recall"), ("Critical precision", "critical_precision"),
            ("Accuracy", "accuracy"), ("MCC", "mcc"), ("AUPRC", "auprc"), ("ROC-AUC", "roc_auc"), ("Brier", "brier")]
    lines = ["# MandiScreen v4 evaluation (SEED = 42)", "",
             f"Prediction hash `{r['deterministic_flags']['prediction_sha256_prefix']}`. Labels are planted rings in real prices; see `label_provenance`.", "",
             "## Locked 2025-2026 holdout (per-state conformal limits)", "", "| Metric | Value | 95% CI (market bootstrap) |", "|---|---:|---|"]
    for name, key in rows:
        if key in ci:
            lines.append(f"| {name} | {ci[key]['v']} | {ci[key]['lo']} to {ci[key]['hi']} |")
    lines += [f"| ECE | {cal['ece']} | |", f"| Abstain (borderline) rate | {cal['abstain_rate']} | |", "",
              f"Out-of-fold with nested selection: Macro-F1 {r['cv_results']['oof_nested_selection']['macro_f1']}, critical recall {r['cv_results']['oof_nested_selection']['critical_recall']} "
              f"(selection optimism {r['cv_results']['selection_optimism_macro_f1']}).", "",
              "## Against simpler screens (paired)", "", "| Baseline | Its AUPRC | AUPRC gain (95% CI) | McNemar p |", "|---|---:|---|---:|"]
    for name, v in r["statistics"]["paired_tests_vs_baselines"].items():
        a = v["auprc"]
        lines.append(f"| {name} | {v['baseline_auprc']} | {a['diff']} ({a['lo']} to {a['hi']}) | {v['mcnemar']['p_value']} |")
    lines += ["", "## Unseen ring shapes", "", "| Family | Recall at deployed limit | AUPRC |", "|---|---:|---:|"]
    for k, v in r["unseen_pattern_suite"].items():
        tag = "never trained, blind" if v.get("blind_test") else "never trained; informed the lead-lag feature"
        lines.append(f"| {k} ({tag}) | {v['deployed_recall']} | {v['auprc_vs_holdout_negatives']} |")
    for k, v in r["leave_one_ring_type_out"].items():
        lines.append(f"| {k} (left out of training) | {v['deployed_recall']} | {v['auprc']} |")
    rw = r["real_world"]
    lines += ["", "## Real-world checks", "", f"- Untouched 2025-2026 blocks flagged: {rw['holdout_real_fpr']} (v3 single threshold: {rw['holdout_real_fpr_global_threshold_v3']}).",
              f"- Kurnool 2021 (trained without AP): flagged {rw['kurnool_2021'].get('any_flagged_around_claim')}, peak prob {rw['kurnool_2021'].get('peak_prob_around_claim')}.",
              f"- Shift: adversarial AUC {r['shift_diagnosis']['adversarial_auc_real_blocks']}. {r['shift_diagnosis']['explanation']}", "", "## Failure cases", ""]
    for i, fc in enumerate(r["explicit_failure_cases"], 1):
        lines.append(f"{i}. **{fc['case']}**: {fc['observed']}. {fc['root_cause']}")
    lines += ["", f"- {r['data_summary']['msp_note']}", f"- {r['data_summary']['enam_note']}", ""]
    out_path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    import sys

    run_all(use_saved_optuna="--use-saved-optuna" in sys.argv)
