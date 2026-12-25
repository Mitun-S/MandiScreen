"""One evaluation for every crop: the same measurements, computed by the same code (used by train_eval.py and train_multicrop.py).

Everything here reads a finished model. Nothing is chosen, tuned or refitted on the 2025-2026 test prices.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import features as feat
import injections as inj
import ml_stats as ms
import numpy as np
import pandas as pd
import stack as stk
from config import SEED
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
from sklearn.model_selection import LeaveOneGroupOut, TimeSeriesSplit
from sklearn.preprocessing import StandardScaler

RINGS = inj.RINGS
HOLDOUT_FROM = "2025-01-01"
CLUSTER_COLS = ["d_cv", "d_steady", "d_still", "d_swing", "raw_var_ratio_peers", "d_skew", "d_kurtosis", "d_repeats", "raw_lag1_autocorr", "persistent_gap_mean"]


def holdout_blocks(blocks: dict[str, list[dict[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
    """Windows that lie wholly in 2025-2026. Their own past may reach further back, as it would have on the day."""
    out = {k: [b for b in bs if b["start_iso"] >= HOLDOUT_FROM] for k, bs in blocks.items()}
    return {k: v for k, v in out.items() if v}


def compute_ece(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 10) -> float:
    return stk.ece(y_true, y_prob, n_bins)


def metric_bundle(y_true: np.ndarray, y_prob: np.ndarray, threshold: float | None = None, pred: np.ndarray | None = None) -> dict[str, float]:
    """All decision and ranking metrics. Decisions come from `pred` when given, else from `y_prob >= threshold`."""
    y_pred = (np.asarray(pred) if pred is not None else (y_prob >= threshold)).astype(int)
    out: dict[str, Any] = {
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


def _small_lgb_fit(x: np.ndarray, y: np.ndarray) -> Any:
    booster = stk.fit_lgb(x, y, np.ones(len(y)), {"num_boost_round": 120, "num_leaves": 15, "learning_rate": 0.05, "min_child_samples": 40}, [f"f{i}" for i in range(x.shape[1])])
    return lambda xv: stk.lgb_proba(booster, xv, [f"f{i}" for i in range(x.shape[1])])




@dataclass
class Tested:
    """One finished model with its training rows and the test rows built from the locked 2025-2026 windows."""
    stack: stk.Stack
    fit: stk.FitResult
    params: dict[str, Any]
    train: pd.DataFrame
    test: pd.DataFrame       # rings planted by a fixed recipe
    matched: pd.DataFrame    # the same windows with the training recipe
    unseen: pd.DataFrame     # ring families never trained on
    spread: dict[str, float]
    screens: dict[str, Any]
    reference_threshold: float

    def __post_init__(self) -> None:
        cols = self.stack.feat_cols
        self.x_tr, self.x_ho = (d[cols].to_numpy(dtype=np.float64) for d in (self.train, self.test))
        self.y_tr, self.y_ho = (d["y"].to_numpy(dtype=int) for d in (self.train, self.test))
        self.w_tr = self.train["w"].to_numpy(dtype=np.float64)
        self.g_tr, self.g_ho = self.train["id"].to_numpy(), self.test["id"].to_numpy()
        self.st_tr, self.st_ho = self.train["state"].to_numpy(), self.test["state"].to_numpy()
        self.k_tr, self.k_ho = self.train["kind"].to_numpy(), self.test["kind"].to_numpy()
        self.e_tr = self.train["end_iso"].to_numpy()
        self.parts = self.stack.components(self.x_ho)
        self.prob = self.parts["cal"]
        self.bands = self.stack.decide(self.prob, self.st_ho)
        self.look = self.bands == "look"
        self.rule = stk.still_gap_fires(self.fit.tried_rule or {}, self.x_ho, self.st_ho, cols)
        self.oof_bands = self.stack.decide(self.fit.oof_cal, self.st_tr)
        self.nested_bands = self.stack.decide(self.fit.nested_cal, self.st_tr)

    def booster(self, keep: np.ndarray) -> Any:
        return stk.fit_lgb(self.x_tr[keep], self.y_tr[keep], self.w_tr[keep], self.params, self.stack.feat_cols)

    def lgb(self, booster: Any, x: np.ndarray) -> np.ndarray:
        return stk.lgb_proba(booster, x, self.stack.feat_cols)


def cross_validation(t: Tested) -> dict[str, Any]:
    order = np.argsort(t.e_tr)
    ap, f1 = [], []
    for tr_i, va_i in TimeSeriesSplit(n_splits=4).split(order):
        tr, va = order[tr_i], order[va_i]
        if len(np.unique(t.y_tr[va])) < 2:
            continue
        p = t.lgb(stk.fit_lgb(t.x_tr[tr], t.y_tr[tr], t.w_tr[tr], t.params, t.stack.feat_cols), t.x_tr[va])
        ap.append(float(average_precision_score(t.y_tr[va], p)))
        f1.append(float(f1_score(t.y_tr[va], (p >= 0.5).astype(int), average="macro", zero_division=0)))
    oof = metric_bundle(t.y_tr, t.fit.oof_cal, pred=t.oof_bands == "look")
    nested = metric_bundle(t.y_tr, t.fit.nested_cal, pred=t.nested_bands == "look")
    return {"oof_ensemble_raw": metric_bundle(t.y_tr, t.fit.oof_raw, t.reference_threshold), "oof_ensemble_calibrated": oof, "oof_nested_selection": nested,
            "selection_optimism_macro_f1": round(oof["macro_f1"] - nested["macro_f1"], 4), "calibration_cv_ece": t.fit.calibration_ece,
            "timeseries_split_mean_auprc": round(float(np.mean(ap)), 4) if ap else None, "timeseries_split_mean_macro_f1": round(float(np.mean(f1)), 4) if f1 else None}


def holdout(t: Tested) -> dict[str, Any]:
    cal = metric_bundle(t.y_ho, t.prob, pred=t.look) | {"abstain_rate": round(float(np.mean(t.bands == "borderline")), 4)}
    answered = t.bands != "borderline"
    ho = t.test[["kind", "strength", "repeated"]].assign(prob=t.prob, look=t.look, border=t.bands == "borderline")
    breakdown = {}
    for (kind, strength), g in ho.groupby(["kind", "strength"], sort=True):
        breakdown[f"{kind}_{strength}" if strength else kind] = {"n": len(g), "ai_flag_rate": round(float(g["look"].mean()), 4), "borderline_rate": round(float(g["border"].mean()), 4),
                                                                 "repeat_flag_rate": round(float(g["repeated"].mean()), 4), "mean_prob": round(float(g["prob"].mean()), 4)}
    real = t.k_ho == "real"
    return {"operating_threshold_policy": "per-state split-conformal (5%), borderline band 5-10%", "limits": t.stack.limits, "reference_global_threshold": t.reference_threshold,
            "holdout_real_fpr": round(float(t.look[real].mean()), 4), "oof_real_fpr_at_threshold": round(float((t.oof_bands[t.k_tr == "real"] == "look").mean()), 4),
            "ensemble_calibrated": cal, "selective_answered_only": metric_bundle(t.y_ho[answered], t.prob[answered], pred=t.look[answered]),
            "ensemble_calibrated_global_threshold_v3": metric_bundle(t.y_ho, t.prob, t.reference_threshold), "ensemble_raw": metric_bundle(t.y_ho, t.parts["raw"], t.reference_threshold),
            "lightgbm_only": metric_bundle(t.y_ho, t.parts["lgb"], t.reference_threshold), "isolation_forest_unsupervised": metric_bundle(t.y_ho, t.parts["iso"], 0.50),
            "pattern_breakdown": breakdown}


def statistics(t: Tested) -> tuple[dict[str, Any], dict[str, Any]]:
    """Market-bootstrap ranges and paired tests against simpler screens. Second value: an outlier model that never saw a label."""
    import score_markets as sm

    sc = StandardScaler().fit(t.x_tr)
    iso = IsolationForest(n_estimators=200, contamination="auto", random_state=SEED, n_jobs=1).fit(sc.transform(t.x_tr))
    s = -iso.score_samples(sc.transform(t.x_ho))
    limit = float(np.quantile(-iso.score_samples(sc.transform(t.x_tr[t.k_tr == "real"])), 0.95))
    old, rule = sm.screen_scores(t.test, t.spread)
    simpler = {"lightgbm_only": (t.parts["lgb"], t.parts["lgb"] >= t.reference_threshold), "logistic_screens": (t.parts["lr"], t.parts["lr"] >= 0.5),
               "isolation_forest_novelty": (t.parts["iso"], t.parts["iso"] >= 0.5), "isolation_forest_unsupervised": (s, s >= limit),
               "variance_screen_old": (old, old > t.screens["old_limit"]), "rule_screen": (rule, rule > t.screens["rule_limit"]),
               "ensemble_global_threshold_v3": (t.prob, t.prob >= t.reference_threshold)}
    paired = {name: {"auprc": ms.paired_auprc(t.y_ho, t.prob, prob, t.g_ho), "mcnemar": ms.mcnemar(t.y_ho, t.look.astype(int), pred.astype(int)),
                     "baseline_auprc": round(float(average_precision_score(t.y_ho, prob)), 4),
                     "baseline_macro_f1": round(float(f1_score(t.y_ho, pred.astype(int), average="macro", zero_division=0)), 4)} for name, (prob, pred) in simpler.items()}
    stats = {"holdout_ci95": ms.bootstrap_ci(t.y_ho, t.look.astype(int), t.prob, t.g_ho),
             "oof_nested_ci95": ms.bootstrap_ci(t.y_tr, (t.nested_bands == "look").astype(int), t.fit.nested_cal, t.g_tr, b=300),
             "paired_tests_vs_baselines": paired, "bootstrap": {"resamples": ms.B_DEFAULT, "unit": "market", "seed": SEED}}
    return stats, metric_bundle(t.y_ho, s, limit)


def shift(t: Tested) -> dict[str, Any]:
    """Why test scores differ from cross-validation."""
    cols, tr, ho = t.stack.feat_cols, t.k_tr == "real", t.k_ho == "real"
    behaviour = [i for i, c in enumerate(cols) if c not in feat.FEATURE_GROUPS["controls"]]
    auc = ms.adversarial_auc(t.x_tr[tr], t.x_ho[ho], t.g_tr[tr], t.g_ho[ho], _small_lgb_fit)
    auc_b = ms.adversarial_auc(t.x_tr[tr][:, behaviour], t.x_ho[ho][:, behaviour], t.g_tr[tr], t.g_ho[ho], _small_lgb_fit)
    drift: list[dict[str, Any]] = [{"feature": c, "psi": ms.psi(t.x_tr[tr][:, i], t.x_ho[ho][:, i])} for i, c in enumerate(cols)]
    psi = sorted(drift, key=lambda d: -d["psi"])
    xm = t.matched[cols].to_numpy(dtype=np.float64)
    pm = t.stack.components(xm)["cal"]
    matched = metric_bundle(t.matched["y"].to_numpy(dtype=int), pm, pred=t.stack.decide(pm, t.matched["state"].to_numpy()) == "look")
    cal, oof = metric_bundle(t.y_ho, t.prob, pred=t.look), metric_bundle(t.y_tr, t.fit.oof_cal, pred=t.oof_bands == "look")
    return {"adversarial_auc_real_blocks": auc, "adversarial_auc_behaviour_features_only": auc_b, "psi_top": psi[:10], "psi_over_0_25": [d["feature"] for d in psi if d["psi"] > 0.25],
            "holdout_matched_recipe": matched,
            "explanation": ("The fixed-recipe holdout plants every ring at full length (start day 0) with a 5% discount and has no 'calm' look-alikes, "
                            "while training draws 2-10% discounts, 40% late starts and calm look-alikes. Scoring the same holdout markets with the "
                            f"training recipe gives Macro-F1 {matched['macro_f1']} and critical recall {matched['critical_recall']} versus "
                            f"{cal['macro_f1']} / {cal['critical_recall']} on the fixed recipe and {oof['macro_f1']} / {oof['critical_recall']} out-of-fold; "
                            f"the rest of the gap is era shift in untouched prices (adversarial AUC {auc} with era-coded controls such as season, "
                            f"{auc_b} on price-behaviour features only).")}


def unseen_families(t: Tested) -> dict[str, Any]:
    x = t.unseen[t.stack.feat_cols].to_numpy(dtype=np.float64)
    p = t.stack.components(x)["cal"]
    band = t.stack.decide(p, t.unseen["state"].to_numpy())
    neg, out = t.y_ho == 0, {}
    for fam in sorted(inj.UNSEEN_RINGS):
        m = (t.unseen["kind"] == fam).to_numpy()
        rate = ms.market_rate((band[m] == "look").astype(float), t.unseen.loc[m, "id"].to_numpy())
        out[fam] = {"n": int(m.sum()), "blind_test": fam not in inj.DESIGN_INFORMED_RINGS, "deployed_recall": rate["v"], "borderline_rate": round(float(np.mean(band[m] == "borderline")), 4),
                    "recall_ci": [rate["lo"], rate["hi"]], "auprc_vs_holdout_negatives": round(float(average_precision_score(np.r_[np.ones(m.sum()), np.zeros(neg.sum())], np.r_[p[m], t.prob[neg]])), 4)}
    return out


def leave_one_ring_out(t: Tested) -> dict[str, Any]:
    """Train without one planted shape, then look for it: what an unknown trick would meet."""
    out = {}
    rule = t.rule
    for ring in sorted(RINGS):
        booster, rows = t.booster(t.k_tr != ring), t.k_ho == ring
        p = t.lgb(booster, t.x_ho)
        mixed = 0.70 * p + 0.30 * t.parts["iso"]
        # Limit of the model that never saw this ring: 95th percentile of its scores on untouched training windows.
        limit = float(np.quantile(t.lgb(booster, t.x_tr[t.k_tr == "real"]), 1 - stk.ALPHA_LOOK))
        hit = p[rows] >= limit
        ci, mask = ms.market_rate(hit.astype(float), t.g_ho[rows]), rows | (t.y_ho == 0)
        out[ring] = {"lgb_only_recall": round(float(np.mean(p[rows] >= 0.5)), 4), "hybrid_with_unsupervised_recall": round(float(np.mean(mixed[rows] >= 0.5)), 4),
                     "deployed_recall": ci["v"], "deployed_recall_ci": [ci["lo"], ci["hi"]],
                     "with_still_gap_rule_recall": round(float((hit | rule[rows]).mean()), 4),
                     "auprc": round(float(average_precision_score(t.y_ho[mask], mixed[mask])), 4), "n_ring": int(rows.sum())}
    return out


def leave_one_state_out(t: Tested) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if len(np.unique(t.st_tr)) < 2:
        return out
    for tr, va in LeaveOneGroupOut().split(t.x_tr, t.y_tr, t.st_tr):
        p = t.lgb(stk.fit_lgb(t.x_tr[tr], t.y_tr[tr], t.w_tr[tr], t.params, t.stack.feat_cols), t.x_tr[va])
        out.append({"state": str(t.st_tr[va][0]), "rows": len(va), **metric_bundle(t.y_tr[va], p, t.reference_threshold)})
    return out


def by_state(t: Tested) -> dict[str, Any]:
    trained = t.train.groupby("state")["id"].nunique()
    return {st: {"rows": int((t.st_ho == st).sum()), "windows": int(((t.st_ho == st) & (t.k_ho == "real")).sum()), "markets": int(len(set(t.g_ho[t.st_ho == st]))), "train_markets": int(trained.get(st, 0)),
                 **metric_bundle(t.y_ho[t.st_ho == st], t.prob[t.st_ho == st], pred=t.look[t.st_ho == st])} for st in sorted(set(t.st_ho))}


def real_prices(t: Tested) -> dict[str, Any]:
    """Untouched 2025-2026 prices: a good screen stays quiet, in every state."""
    real = t.k_ho == "real"
    return {"holdout_real_fpr": round(float(t.look[real].mean()), 4), "holdout_real_borderline": round(float(np.mean(t.bands[real] == "borderline")), 4),
            "holdout_real_fpr_by_state": {st: round(float(t.look[real & (t.st_ho == st)].mean()), 4) for st in sorted(set(t.st_ho[real]))},
            "holdout_real_fpr_by_state_ci": {st: ms.market_rate(t.look[real & (t.st_ho == st)], t.g_ho[real & (t.st_ho == st)]) | {"windows": int((real & (t.st_ho == st)).sum())} for st in sorted(set(t.st_ho[real]))},
            "holdout_real_fpr_global_threshold_v3": round(float(np.mean(t.prob[real] >= t.reference_threshold)), 4),
            "oof_real_fpr": round(float((t.oof_bands[t.k_tr == "real"] == "look").mean()), 4)}


def tried_rule(t: Tested) -> dict[str, Any]:
    """The still-gap rule beside the same model: what it would add and what it would cost. Not used in the app."""
    look, real = t.look | t.rule, t.k_ho == "real"
    flagged = {st: ms.market_rate(look[real & (t.st_ho == st)], t.g_ho[real & (t.st_ho == st)]) for st in sorted(set(t.st_ho[real].tolist()))}
    return {"in_use": False, "condition": "real prices flagged under 6% in every state", "condition_met": all(v["v"] is not None and v["v"] < 0.06 for v in flagged.values()), "limits": t.fit.tried_rule,
            "ensemble_calibrated": metric_bundle(t.y_ho, t.prob, pred=look), "holdout_real_fpr": round(float(look[real].mean()), 4), "holdout_real_fpr_by_state_ci": flagged}


def clustering(t: Tested) -> dict[str, Any]:
    cols = [c for c in CLUSTER_COLS if c in t.test]
    x = StandardScaler().fit_transform(t.test[cols].to_numpy(dtype=np.float64))
    km = KMeans(n_clusters=2, n_init=20, random_state=SEED).fit(x)
    sweep, n = ms.cluster_sweep(t.test[cols].to_numpy(dtype=np.float64), t.y_ho), min(2500, len(x))
    return {"algorithm": "KMeans(k=2, n_init=20, random_state=42)", "features_used": cols,
            "silhouette_score_kmeans": round(float(silhouette_score(x, km.labels_, sample_size=n, random_state=SEED)), 4),
            "silhouette_score_ground_truth": round(float(silhouette_score(x, t.y_ho, sample_size=n, random_state=SEED)), 4),
            "davies_bouldin_index": round(float(davies_bouldin_score(x, km.labels_)), 4), "k_sweep": sweep["k_sweep"],
            "best_k_by_silhouette": sweep["best_k_by_silhouette"], "hdbscan": sweep["hdbscan"],
            "reading": "Low silhouette is expected: planted rings are small perturbations of real blocks, so they do not form separate clusters; the supervised screen is needed."}


def explanations(t: Tested) -> dict[str, Any]:
    cols = t.stack.feat_cols
    size = np.abs(t.stack.contributions(t.x_ho[t.k_ho == "real"])).mean(axis=0)
    share = size / (float(size.sum()) + 1e-12)
    weights: list[dict[str, Any]] = [{"feature": c, "mean_abs_shap": round(float(v), 5), "share": round(float(s), 4)} for c, v, s in zip(cols, size, share)]
    top = sorted(weights, key=lambda d: -d["mean_abs_shap"])
    return {"by_group": {g: round(float(sum(share[cols.index(c)] for c in cs if c in cols)), 4) for g, cs in feat.FEATURE_GROUPS.items()}, "top_features": top[:15],
            "method": "LightGBM exact TreeSHAP (pred_contrib) on untouched holdout blocks"}


def measure(t: Tested) -> dict[str, Any]:
    """Every section all four crops report."""
    stats, unsupervised = statistics(t)
    test = holdout(t) | {"isolation_forest_fully_unsupervised": unsupervised}
    return {"cv_results": cross_validation(t), "locked_holdout_2025_2026": test, "statistics": stats, "shift_diagnosis": shift(t), "unseen_pattern_suite": unseen_families(t),
            "leave_one_ring_type_out": leave_one_ring_out(t), "leave_one_state_out": leave_one_state_out(t), "by_state": by_state(t), "real_world": real_prices(t), "still_gap_rule": tried_rule(t),
            "calibration": {"reliability_bins": reliability_bins(t.y_ho, t.prob), "ece_holdout": test["ensemble_calibrated"]["ece"], "brier_holdout": test["ensemble_calibrated"]["brier"]},
            "curves": {"pr": pr_curve(t.y_ho, t.prob)}, "unsupervised_clustering": clustering(t), "shap": explanations(t)}
