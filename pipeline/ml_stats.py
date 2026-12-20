"""Statistics for honest evaluation: market-level bootstrap intervals, paired tests, drift checks and clustering sweeps.

Every resampling uses SEED-derived generators, so the same inputs always give the same intervals.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np
from config import SEED
from scipy.stats import binomtest
from sklearn.cluster import HDBSCAN, KMeans
from sklearn.metrics import (
    adjusted_rand_score,
    average_precision_score,
    calinski_harabasz_score,
    davies_bouldin_score,
    f1_score,
    matthews_corrcoef,
    normalized_mutual_info_score,
    precision_score,
    recall_score,
    roc_auc_score,
    silhouette_score,
)
from sklearn.mixture import GaussianMixture
from sklearn.model_selection import GroupKFold
from sklearn.preprocessing import StandardScaler

B_DEFAULT = 1000


def _group_index(groups: np.ndarray) -> list[np.ndarray]:
    _, inv = np.unique(groups, return_inverse=True)
    order = np.argsort(inv, kind="stable")
    bounds = np.flatnonzero(np.diff(inv[order])) + 1
    return np.split(order, bounds)


def _resample(groups: np.ndarray, b: int, seed: int) -> list[np.ndarray]:
    """b row-index arrays, each drawn by resampling whole markets with replacement."""
    members = _group_index(groups)
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, len(members), size=(b, len(members)))
    return [np.concatenate([members[i] for i in row]) for row in picks]


def decision_metrics(y: np.ndarray, pred: np.ndarray, prob: np.ndarray | None = None) -> dict[str, float]:
    out = {
        "accuracy": float(np.mean(y == pred)),
        "macro_precision": float(precision_score(y, pred, average="macro", zero_division=0)),
        "macro_recall": float(recall_score(y, pred, average="macro", zero_division=0)),
        "critical_precision": float(precision_score(y, pred, pos_label=1, zero_division=0)),
        "critical_recall": float(recall_score(y, pred, pos_label=1, zero_division=0)),
        "macro_f1": float(f1_score(y, pred, average="macro", zero_division=0)),
        "weighted_f1": float(f1_score(y, pred, average="weighted", zero_division=0)),
        "mcc": float(matthews_corrcoef(y, pred)) if len(np.unique(pred)) > 1 or len(np.unique(y)) > 1 else 0.0,
    }
    if prob is not None and len(np.unique(y)) > 1:
        out["auprc"] = float(average_precision_score(y, prob))
        out["roc_auc"] = float(roc_auc_score(y, prob))
        out["brier"] = float(np.mean((np.clip(prob, 0, 1) - y) ** 2))
    return out


def bootstrap_ci(y: np.ndarray, pred: np.ndarray, prob: np.ndarray, groups: np.ndarray, b: int = B_DEFAULT, seed: int = SEED) -> dict[str, dict[str, float]]:
    """Point estimate and 95% percentile interval for each metric, resampling whole markets."""
    point = decision_metrics(y, pred, prob)
    draws: dict[str, list[float]] = {k: [] for k in point}
    for idx in _resample(groups, b, seed):
        if len(np.unique(y[idx])) < 2:
            continue
        m = decision_metrics(y[idx], pred[idx], prob[idx])
        for k in point:
            draws[k].append(m[k])
    out = {}
    for k, v in point.items():
        lo, hi = np.percentile(draws[k], [2.5, 97.5]) if draws[k] else (np.nan, np.nan)
        out[k] = {"v": round(v, 4), "lo": round(float(lo), 4), "hi": round(float(hi), 4)}
    return out


def mcnemar(y: np.ndarray, pred_a: np.ndarray, pred_b: np.ndarray) -> dict[str, float]:
    """Exact McNemar test on paired decisions: does A get right what B gets wrong more often than the reverse?"""
    a_ok, b_ok = pred_a == y, pred_b == y
    only_a, only_b = int(np.sum(a_ok & ~b_ok)), int(np.sum(~a_ok & b_ok))
    n = only_a + only_b
    p = float(binomtest(only_a, n, 0.5).pvalue) if n else 1.0
    return {"a_right_b_wrong": only_a, "a_wrong_b_right": only_b, "p_value": round(p, 6)}


def paired_auprc(y: np.ndarray, prob_a: np.ndarray, prob_b: np.ndarray, groups: np.ndarray, b: int = B_DEFAULT, seed: int = SEED) -> dict[str, float]:
    """AUPRC(A) - AUPRC(B) with a market-bootstrap 95% interval and a two-sided bootstrap p-value."""
    diff = float(average_precision_score(y, prob_a) - average_precision_score(y, prob_b))
    draws = []
    for idx in _resample(groups, b, seed + 1):
        if len(np.unique(y[idx])) < 2:
            continue
        draws.append(average_precision_score(y[idx], prob_a[idx]) - average_precision_score(y[idx], prob_b[idx]))
    d = np.asarray(draws)
    p = float(min(1.0, 2 * min(np.mean(d <= 0), np.mean(d >= 0)))) if len(d) else 1.0
    lo, hi = np.percentile(d, [2.5, 97.5]) if len(d) else (np.nan, np.nan)
    return {"diff": round(diff, 4), "lo": round(float(lo), 4), "hi": round(float(hi), 4), "p_value": round(p, 4)}


def market_rate(flags: np.ndarray, groups: np.ndarray, b: int = 300, seed: int = SEED) -> dict[str, float | None]:
    """Share of True with a 95% interval from resampling markets (the app's "lo to hi" ranges)."""
    flags = np.asarray(flags, dtype=float)
    if not len(flags):
        return {"v": None, "lo": None, "hi": None}
    members = _group_index(groups)
    sums = np.array([flags[m].sum() for m in members])
    sizes = np.array([len(m) for m in members], dtype=float)
    pick = np.random.default_rng(seed).integers(0, len(members), (b, len(members)))
    boots = sums[pick].sum(1) / sizes[pick].sum(1)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"v": round(float(flags.mean()), 4), "lo": round(float(lo), 4), "hi": round(float(hi), 4)}


def psi(expected: np.ndarray, actual: np.ndarray, bins: int = 10) -> float:
    """Population stability index of one feature (train quantile bins). < 0.1 stable, 0.1-0.25 moderate, > 0.25 shifted."""
    edges = np.unique(np.quantile(expected, np.linspace(0, 1, bins + 1)))
    if len(edges) < 3:
        return 0.0
    e = np.histogram(np.clip(expected, edges[0], edges[-1]), edges)[0] / len(expected)
    a = np.histogram(np.clip(actual, edges[0], edges[-1]), edges)[0] / len(actual)
    e, a = np.clip(e, 1e-4, None), np.clip(a, 1e-4, None)
    return round(float(np.sum((a - e) * np.log(a / e))), 4)


def adversarial_auc(x_a: np.ndarray, x_b: np.ndarray, groups_a: np.ndarray, groups_b: np.ndarray, fit: Callable[[np.ndarray, np.ndarray], Any]) -> float:
    """How well a classifier tells set A from set B (0.5 = indistinguishable). Grouped by market so a market never leaks."""
    x = np.vstack([x_a, x_b])
    y = np.r_[np.zeros(len(x_a)), np.ones(len(x_b))]
    g = np.r_[np.asarray(groups_a, dtype=object), np.asarray(["ho:" + str(v) for v in groups_b], dtype=object)]
    p = np.zeros(len(y))
    for tr, va in GroupKFold(n_splits=5).split(x, y, g):
        p[va] = fit(x[tr], y[tr])(x[va])
    return round(float(roc_auc_score(y, p)), 4)


def cluster_sweep(x: np.ndarray, y: np.ndarray, ks: range = range(2, 9), seed: int = SEED, sample: int = 3000) -> dict[str, Any]:
    """KMeans and Gaussian-mixture sweep over k, plus density clustering, scored with and without the labels."""
    xs = StandardScaler().fit_transform(x)
    if len(xs) > sample:
        keep = np.sort(np.random.default_rng(seed).choice(len(xs), sample, replace=False))
        xs, y = xs[keep], y[keep]
    rows = []
    for k in ks:
        km = KMeans(n_clusters=k, n_init=10, random_state=seed).fit(xs)
        gm = GaussianMixture(n_components=k, covariance_type="diag", random_state=seed).fit(xs)
        lab = km.labels_
        rows.append({"k": k, "silhouette": round(float(silhouette_score(xs, lab, random_state=seed)), 4), "davies_bouldin": round(float(davies_bouldin_score(xs, lab)), 4),
                     "calinski_harabasz": round(float(calinski_harabasz_score(xs, lab)), 1), "gmm_bic": round(float(gm.bic(xs)), 1),
                     "ari_vs_labels": round(float(adjusted_rand_score(y, lab)), 4), "nmi_vs_labels": round(float(normalized_mutual_info_score(y, lab)), 4)})
    best = max(rows, key=lambda r: r["silhouette"])
    hd = HDBSCAN(min_cluster_size=max(25, len(xs) // 100), min_samples=5).fit(xs)
    hl = hd.labels_
    core = hl >= 0
    hdb = {"clusters": int(len(set(hl[core].tolist()))), "noise_fraction": round(float(np.mean(~core)), 4),
           "ari_vs_labels": round(float(adjusted_rand_score(y[core], hl[core])), 4) if core.any() else None,
           "noise_share_planted": round(float(np.mean(y[~core])), 4) if (~core).any() else None}
    return {"rows": len(xs), "k_sweep": rows, "best_k_by_silhouette": best["k"], "best_silhouette": best["silhouette"],
            "silhouette_ground_truth": round(float(silhouette_score(xs, y, random_state=seed)), 4), "hdbscan": hdb}
