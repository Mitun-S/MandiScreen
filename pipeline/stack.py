"""The screening ensemble: fit, choose weights and calibration without peeking, set per-state limits, save without pickle.

One code path for training, batch scoring and the API:

    stack = fit_stack(X, y, w, groups, kinds, states, ends, params, feat_cols)   # training
    stack.save(MODEL_DIR / "onion")                                              # lgb.txt + stack.npz + stack.json
    stack = Stack.load(MODEL_DIR / "onion")                                      # scoring / API (sha256-checked)
    parts = stack.components(X)                                                  # lgb, et, lr, iso, raw, cal
    flags = stack.decide(parts["cal"], states, X)                                 # look / borderline / normal

Members: LightGBM (Optuna-tuned), ExtraTrees, logistic regression on standardised screens, and an IsolationForest
novelty score fit on negatives only. Weights and the calibrator are chosen on out-of-fold predictions grouped by
market; `nested_oof` repeats that choice with each fold held out so the reported cross-validation numbers never
include the selection's own optimism.

Saved format: LightGBM's own text model, every tree of the scikit-learn members as plain arrays in an .npz loaded
with allow_pickle=False, and a JSON file with weights, calibrator, limits and the sha256 of both binary files.
Predictions from the saved arrays match scikit-learn exactly (checked on save).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import lightgbm as lgb
import numpy as np
from config import SEED
from scipy.special import expit

if TYPE_CHECKING:  # training only: scoring and the server load a saved model without scikit-learn or pandas
    from sklearn.ensemble import ExtraTreesClassifier, IsolationForest
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

FORMAT = "mandiscreen-stack/1"
ALPHA_LOOK = 0.05        # target share of untouched real blocks flagged "look"
ALPHA_BORDER = 0.10      # between the two limits a block is "borderline" (the screen abstains)
RECENT_FROM = "2023-01-01"   # untouched windows ending in the last two training years set the limits
RULE_ALPHA = 0.005       # a rule tried beside the AI could add this share. It is measured in every report but NOT used (see still_gap_limits)
RULE_INPUTS = ["raw_steady", "d_steady"]  # the gap to nearby markets barely moves, and moves less than this market's own past
MIN_STATE_BLOCKS = 40    # fewer recent real blocks than this: use the pooled limit for that state
ET_PARAMS = {"n_estimators": 160, "max_depth": 12, "min_samples_leaf": 8, "random_state": SEED, "n_jobs": 1, "class_weight": "balanced"}
IF_PARAMS = {"n_estimators": 160, "contamination": 0.05, "random_state": SEED, "n_jobs": 1}
WEIGHT_GRID = [(wl, we, wlr, round(1.0 - wl - we - wlr, 4)) for wl in (0.45, 0.55, 0.65, 0.70) for we in (0.15, 0.20, 0.25, 0.30)
               for wlr in (0.05, 0.10, 0.15) if 0.05 <= round(1.0 - wl - we - wlr, 4) <= 0.20]


# ── LightGBM ─────────────────────────────────────────────────────────────────
def fit_lgb(x: np.ndarray, y: np.ndarray, w: np.ndarray, params: dict[str, Any], feat_cols: list[str], seed: int = SEED) -> lgb.Booster:
    import pandas as pd

    full = {"objective": "binary", "metric": "average_precision", "deterministic": True, "force_row_wise": True, "num_threads": 1,
            "seed": seed, "bagging_seed": seed, "feature_fraction_seed": seed, "verbose": -1, **params}
    rounds = int(full.pop("num_boost_round", 240))
    return lgb.train(full, lgb.Dataset(pd.DataFrame(x, columns=feat_cols), label=y, weight=w), num_boost_round=rounds)


def lgb_proba(booster: lgb.Booster, x: np.ndarray, feat_cols: list[str]) -> np.ndarray:
    return expit(booster.predict(np.asarray(x, dtype=np.float64), raw_score=True))


# ── Trees as arrays (exact scikit-learn parity, no pickle) ──────────────────────
@dataclass
class Forest:
    """All trees of one scikit-learn forest, flattened. `value` is what each leaf contributes."""

    left: np.ndarray
    right: np.ndarray
    feature: np.ndarray
    threshold: np.ndarray
    value: np.ndarray
    roots: np.ndarray
    depth: int

    def leaf_values(self, x: np.ndarray) -> np.ndarray:
        """(n_rows, n_trees) leaf values. Inputs are cast to float32 first, exactly as scikit-learn trees do."""
        x32 = np.asarray(x, dtype=np.float32)
        rows = np.arange(len(x32))[:, None]
        node = np.broadcast_to(self.roots, (len(x32), len(self.roots))).copy()
        for _ in range(self.depth):
            inner = self.left[node] >= 0
            if not inner.any():
                break
            go_left = x32[rows, np.maximum(self.feature[node], 0)] <= self.threshold[node]
            node = np.where(inner, np.where(go_left, self.left[node], self.right[node]), node)
        return self.value[node]

    def arrays(self, prefix: str) -> dict[str, np.ndarray]:
        return {f"{prefix}_{k}": getattr(self, k) for k in ("left", "right", "feature", "threshold", "value", "roots")} | {f"{prefix}_depth": np.array([self.depth])}

    @classmethod
    def from_arrays(cls, z: Any, prefix: str) -> Forest:
        left, right, feature, threshold, value, roots = (z[f"{prefix}_{k}"] for k in ("left", "right", "feature", "threshold", "value", "roots"))
        return cls(left, right, feature, threshold, value, roots, int(z[f"{prefix}_depth"][0]))


def _flatten(trees: list[Any], leaf_value: list[np.ndarray], features: list[np.ndarray] | None) -> Forest:
    left, right, feat, thr, val, roots, depth, offset = [], [], [], [], [], [], 0, 0
    for i, t in enumerate(trees):
        tr = t.tree_
        lf = tr.children_left.astype(np.int64)
        rt = tr.children_right.astype(np.int64)
        f = tr.feature.astype(np.int64)
        if features is not None:
            f = np.where(f >= 0, features[i][np.maximum(f, 0)], f)
        left.append(np.where(lf >= 0, lf + offset, -1))
        right.append(np.where(rt >= 0, rt + offset, -1))
        feat.append(f)
        thr.append(tr.threshold.astype(np.float64))
        val.append(leaf_value[i].astype(np.float64))
        roots.append(offset)
        depth = max(depth, int(tr.max_depth))
        offset += tr.node_count
    return Forest(np.concatenate(left), np.concatenate(right), np.concatenate(feat), np.concatenate(thr), np.concatenate(val), np.array(roots, dtype=np.int64), depth + 1)


def forest_from_extra_trees(et: ExtraTreesClassifier) -> Forest:
    vals = []
    for t in et.estimators_:
        v = t.tree_.value[:, 0, :]
        vals.append(v[:, 1] / np.maximum(v.sum(axis=1), 1e-300))
    return _flatten(et.estimators_, vals, None)


def forest_from_isolation(iso: IsolationForest) -> tuple[Forest, float]:
    """Leaf value = path length + expected remaining length; returns the forest and the score denominator."""
    from sklearn.ensemble._iforest import _average_path_length

    vals = [iso._decision_path_lengths[i] + iso._average_path_length_per_tree[i] - 1.0 for i in range(len(iso.estimators_))]
    feats = [np.asarray(f, dtype=np.int64) for f in iso.estimators_features_]
    denom = float(len(iso.estimators_) * _average_path_length([iso._max_samples])[0])
    return _flatten(iso.estimators_, vals, feats), denom


# ── Calibration as plain numbers ───────────────────────────────────────────────
def fit_calibrator(raw: np.ndarray, y: np.ndarray, kind: str) -> dict[str, Any]:
    from sklearn.isotonic import IsotonicRegression
    from sklearn.linear_model import LogisticRegression

    if kind == "isotonic":
        iso = IsotonicRegression(out_of_bounds="clip").fit(raw, y)
        return {"kind": "isotonic", "x": iso.X_thresholds_.tolist(), "y": iso.y_thresholds_.tolist()}
    pl = LogisticRegression(alpha=1.0, random_state=SEED).fit(raw.reshape(-1, 1), y)
    return {"kind": "platt", "a": float(pl.coef_[0, 0]), "b": float(pl.intercept_[0])}


def apply_calibrator(cal: dict[str, Any], raw: np.ndarray) -> np.ndarray:
    if cal["kind"] == "isotonic":
        return np.clip(np.interp(raw, cal["x"], cal["y"]), 0.0, 1.0)
    return np.clip(expit(cal["a"] * raw + cal["b"]), 0.0, 1.0)


def ece(y: np.ndarray, p: np.ndarray, n_bins: int = 10) -> float:
    """Expected calibration error with equal-width bins (lower is better)."""
    y, p = np.asarray(y, dtype=np.float64), np.clip(np.asarray(p, dtype=np.float64), 0.0, 1.0)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    total = 0.0
    for i in range(n_bins):
        m = (p >= edges[i]) & ((p < edges[i + 1]) if i < n_bins - 1 else (p <= edges[i + 1]))
        if m.any():
            total += m.mean() * abs(float(p[m].mean() - y[m].mean()))
    return round(float(total), 5)


# ── Members fit on one training set ─────────────────────────────────────────────
@dataclass
class Members:
    booster: lgb.Booster
    scaler: StandardScaler
    lr: LogisticRegression
    et: ExtraTreesClassifier
    iso: IsolationForest
    iso_med: float
    iso_iqr: float

    def predict(self, x: np.ndarray, feat_cols: list[str]) -> dict[str, np.ndarray]:
        xs = self.scaler.transform(x)
        raw_iso = -self.iso.score_samples(xs)
        return {"lgb": lgb_proba(self.booster, x, feat_cols), "et": self.et.predict_proba(x)[:, 1], "lr": self.lr.predict_proba(xs)[:, 1],
                "iso": expit(((raw_iso - self.iso_med) / self.iso_iqr) * 1.2)}


def fit_members(x: np.ndarray, y: np.ndarray, w: np.ndarray, params: dict[str, Any], feat_cols: list[str]) -> Members:
    from sklearn.ensemble import ExtraTreesClassifier, IsolationForest
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    booster = fit_lgb(x, y, w, params, feat_cols)
    scaler = StandardScaler().fit(x)
    xs = scaler.transform(x)
    lr = LogisticRegression(alpha=2.0, max_iter=500, random_state=SEED, class_weight="balanced").fit(xs, y)
    et = ExtraTreesClassifier(**ET_PARAMS).fit(x, y, sample_weight=w)
    iso = IsolationForest(**IF_PARAMS).fit(xs[y == 0])
    ref = -iso.score_samples(xs[y == 0])
    return Members(booster, scaler, lr, et, iso, float(np.median(ref)), float(np.percentile(ref, 75) - np.percentile(ref, 25)) + 1e-6)


def oof_members(x: np.ndarray, y: np.ndarray, w: np.ndarray, groups: np.ndarray, params: dict[str, Any], feat_cols: list[str], n_splits: int = 5) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Out-of-fold member probabilities grouped by market, and the fold number of every row."""
    from sklearn.model_selection import GroupKFold

    n_splits = min(n_splits, len(np.unique(groups)))
    out = {k: np.zeros(len(y)) for k in ("lgb", "et", "lr", "iso")}
    fold = np.full(len(y), -1, dtype=np.int64)
    for k, (tr, va) in enumerate(GroupKFold(n_splits=n_splits).split(x, y, groups)):
        part = fit_members(x[tr], y[tr], w[tr], params, feat_cols).predict(x[va], feat_cols)
        for name in out:
            out[name][va] = part[name]
        fold[va] = k
    return out, fold


def blend(parts: dict[str, np.ndarray], weights: tuple[float, float, float, float]) -> np.ndarray:
    return weights[0] * parts["lgb"] + weights[1] * parts["et"] + weights[2] * parts["lr"] + weights[3] * parts["iso"]


def choose_weights(parts: dict[str, np.ndarray], y: np.ndarray) -> tuple[float, float, float, float]:
    from sklearn.metrics import average_precision_score

    best, best_ap = WEIGHT_GRID[0], -1.0
    for wts in WEIGHT_GRID:
        ap = float(average_precision_score(y, blend(parts, wts)))
        if ap > best_ap:
            best, best_ap = wts, ap
    return best


def choose_calibrator(raw: np.ndarray, y: np.ndarray, fold: np.ndarray) -> tuple[dict[str, Any], np.ndarray, dict[str, float]]:
    """Isotonic or Platt, whichever has the lower cross-fitted ECE; returns it fit on all rows and the cross-fitted output."""
    cross = {"isotonic": np.zeros_like(raw), "platt": np.zeros_like(raw)}
    for k in np.unique(fold):
        tr, va = fold != k, fold == k
        for kind in cross:
            cross[kind][va] = apply_calibrator(fit_calibrator(raw[tr], y[tr], kind), raw[va])
    scores = {kind: ece(y, p) for kind, p in cross.items()}
    kind = "isotonic" if scores["isotonic"] <= scores["platt"] else "platt"
    return fit_calibrator(raw, y, kind), cross[kind], scores


# ── Per-state limits (split-conformal on recent untouched blocks) ───────────────
def conformal_limit(scores: np.ndarray, alpha: float) -> float:
    """Smallest limit with at most alpha of exchangeable future real blocks above it (finite-sample split-conformal)."""
    s = np.sort(np.asarray(scores, dtype=np.float64))
    n = len(s)
    if n == 0:
        return 1.0
    k = int(np.ceil((n + 1) * (1.0 - alpha)))
    return float(s[min(k, n) - 1]) + 1e-9


def state_limits(prob: np.ndarray, states: np.ndarray, min_n: int = MIN_STATE_BLOCKS) -> dict[str, Any]:
    pooled = {"look": conformal_limit(prob, ALPHA_LOOK), "border": conformal_limit(prob, ALPHA_BORDER), "n": len(prob)}
    by_state = {}
    for st in sorted(set(states.tolist())):
        p = prob[states == st]
        by_state[st] = {"look": conformal_limit(p, ALPHA_LOOK), "border": conformal_limit(p, ALPHA_BORDER), "n": len(p)} if len(p) >= min_n else {**pooled, "pooled": True}
    return {"pooled": pooled, "by_state": by_state, "alpha_look": ALPHA_LOOK, "alpha_border": ALPHA_BORDER, "min_state_blocks": min_n}


def still_gap_limits(values: np.ndarray, inputs: list[str], states: np.ndarray, recent: np.ndarray, alpha: float, min_n: int = MIN_STATE_BLOCKS) -> dict[str, Any]:
    """A rule tried beside the AI: the gap to nearby markets is steadier than in almost all untouched windows, on every input at once.

    Not switched on: on 2025-2026 prices more than 6% of real windows were flagged in some states, the condition set for using it.

    It learns nothing from planted rings. `values` are the untouched training windows; at most `alpha` of the recent ones pass
    all of the limits ("below"), per state where the state has enough of them."""
    ref = np.sort(values, axis=0)
    n = len(ref)
    unusual = np.min([1.0 - np.searchsorted(ref[:, j], values[:, j], side="right") / n for j in range(len(inputs))], axis=0)

    def limit(mask: np.ndarray) -> dict[str, Any]:
        rank = int(np.floor((1.0 - conformal_limit(unusual[mask], alpha)) * n))
        return {"below": [float(ref[rank, j]) if rank >= 0 else float("-1e9") for j in range(len(inputs))], "n": int(mask.sum())}

    pooled = limit(recent)
    by_state = {st: limit(recent & (states == st)) if (recent & (states == st)).sum() >= min_n else {**pooled, "pooled": True} for st in sorted(set(states.tolist()))}
    return {"inputs": inputs, "alpha": alpha, "pooled": pooled, "by_state": by_state}


def still_gap_fires(rule: dict[str, Any], x: np.ndarray, states: np.ndarray, feat_cols: list[str]) -> np.ndarray:
    fires = np.ones(len(states), dtype=bool)
    for i, col in enumerate(rule["inputs"]):
        fires &= np.asarray(x)[:, feat_cols.index(col)] < np.array([rule["by_state"].get(s, rule["pooled"])["below"][i] for s in states])
    return fires


def decide(prob: np.ndarray, states: np.ndarray, limits: dict[str, Any]) -> np.ndarray:
    look = np.array([limits["by_state"].get(s, limits["pooled"])["look"] for s in states])
    border = np.array([limits["by_state"].get(s, limits["pooled"])["border"] for s in states])
    return np.where(prob >= look, "look", np.where(prob >= np.minimum(border, look), "borderline", "normal"))


# ── The saved ensemble ─────────────────────────────────────────────────────────
@dataclass
class Stack:
    feat_cols: list[str]
    booster: lgb.Booster
    scaler_mean: np.ndarray
    scaler_scale: np.ndarray
    lr_coef: np.ndarray
    lr_intercept: float
    et: Forest
    iso: Forest
    iso_denom: float
    iso_med: float
    iso_iqr: float
    weights: tuple[float, float, float, float]
    calibrator: dict[str, Any]
    limits: dict[str, Any]
    real_reference: np.ndarray
    meta: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_members(cls, m: Members, feat_cols: list[str], weights: tuple[float, float, float, float], calibrator: dict[str, Any],
                     limits: dict[str, Any], real_reference: np.ndarray, meta: dict[str, Any]) -> Stack:
        iso_forest, denom = forest_from_isolation(m.iso)
        return cls(list(feat_cols), m.booster, m.scaler.mean_.copy(), m.scaler.scale_.copy(), m.lr.coef_[0].copy(), float(m.lr.intercept_[0]),
                   forest_from_extra_trees(m.et), iso_forest, denom, m.iso_med, m.iso_iqr, weights, calibrator, limits,
                   np.sort(np.asarray(real_reference, dtype=np.float64)), meta)

    def components(self, x: np.ndarray) -> dict[str, np.ndarray]:
        x = np.asarray(x, dtype=np.float64)
        xs = (x - self.scaler_mean) / self.scaler_scale
        p_lgb = lgb_proba(self.booster, x, self.feat_cols)
        p_et = self.et.leaf_values(x).mean(axis=1)
        p_lr = expit(xs @ self.lr_coef + self.lr_intercept)
        depth = self.iso.leaf_values(xs).sum(axis=1)
        raw_iso = 2.0 ** (-depth / self.iso_denom) if self.iso_denom else np.ones(len(x))
        p_iso = expit(((raw_iso - self.iso_med) / self.iso_iqr) * 1.2)
        parts = {"lgb": p_lgb, "et": p_et, "lr": p_lr, "iso": p_iso}
        parts["raw"] = blend(parts, self.weights)
        parts["cal"] = apply_calibrator(self.calibrator, parts["raw"])
        return parts

    def decide(self, prob: np.ndarray, states: np.ndarray) -> np.ndarray:
        return decide(np.asarray(prob), np.asarray(states), self.limits)

    def percentile(self, prob: np.ndarray) -> np.ndarray:
        """0-100: this block scores higher than that many out of 100 untouched real blocks (cross-fitted)."""
        ref = self.real_reference
        return np.clip(np.round(100.0 * np.searchsorted(ref, prob, side="right") / max(len(ref), 1)), 0, 100).astype(int)

    def contributions(self, x: np.ndarray) -> np.ndarray:
        """Exact TreeSHAP contributions of the LightGBM member (log-odds), one column per feature."""
        return np.asarray(self.booster.predict(np.asarray(x, dtype=np.float64), pred_contrib=True))[:, :-1]

    # persistence
    def save(self, folder: Path) -> dict[str, str]:
        folder.mkdir(parents=True, exist_ok=True)
        write_booster(self.booster, folder / "lgb.txt")
        arrays: dict[str, Any] = {"scaler_mean": self.scaler_mean, "scaler_scale": self.scaler_scale, "lr_coef": self.lr_coef, "real_reference": self.real_reference}
        arrays |= self.et.arrays("et") | self.iso.arrays("iso")
        with open(folder / "stack.npz", "wb") as f:
            np.savez_compressed(f, **arrays)
        hashes = {name: sha256(folder / name) for name in ("lgb.txt", "stack.npz")}
        doc = {"format": FORMAT, "feat_cols": self.feat_cols, "lr_intercept": self.lr_intercept, "iso_denom": self.iso_denom, "iso_med": self.iso_med,
               "iso_iqr": self.iso_iqr, "weights": list(self.weights), "calibrator": self.calibrator, "limits": self.limits, "sha256": hashes, "meta": self.meta}
        (folder / "stack.json").write_text(json.dumps(doc, indent=1), encoding="utf-8", newline="\n")
        return hashes | {"stack.json": sha256(folder / "stack.json")}

    @classmethod
    def load(cls, folder: Path) -> Stack:
        doc = json.loads((folder / "stack.json").read_text(encoding="utf-8"))
        if doc.get("format") != FORMAT:
            raise ValueError(f"{folder}: unknown model format {doc.get('format')!r}")
        for name, want in doc["sha256"].items():
            if sha256(folder / name) != want:
                raise ValueError(f"{folder / name}: sha256 mismatch, refusing to load")
        z = np.load(folder / "stack.npz", allow_pickle=False)
        return cls(doc["feat_cols"], lgb.Booster(model_file=str(folder / "lgb.txt")), z["scaler_mean"], z["scaler_scale"], z["lr_coef"], doc["lr_intercept"],
                   Forest.from_arrays(z, "et"), Forest.from_arrays(z, "iso"), doc["iso_denom"], doc["iso_med"], doc["iso_iqr"], tuple(doc["weights"]),
                   doc["calibrator"], doc["limits"], z["real_reference"], doc.get("meta", {}))


def write_booster(booster: lgb.Booster, path: Path) -> None:
    """Save a LightGBM model with LF line endings on every OS, so its sha256 is the same after a git checkout."""
    text = booster.model_to_string().replace("\r\n", "\n")
    path.write_text(text, encoding="utf-8", newline="\n")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parity(stack: Stack, m: Members, x: np.ndarray) -> dict[str, float]:
    """Largest difference between the saved-array path and the scikit-learn objects it came from."""
    a = stack.components(x)
    b = m.predict(x, stack.feat_cols)
    out = {k: float(np.max(np.abs(a[k] - b[k]))) for k in ("lgb", "et", "lr", "iso")}
    out["ok"] = float(max(out.values()) < 1e-9)
    return out


# ── Full fit with honest selection ────────────────────────────────────────────────
@dataclass
class FitResult:
    stack: Stack
    members: Members
    oof: dict[str, np.ndarray]
    fold: np.ndarray
    oof_raw: np.ndarray
    oof_cal: np.ndarray
    nested_cal: np.ndarray
    calibration_ece: dict[str, float]
    recent_mask: np.ndarray
    tried_rule: dict[str, Any] | None = None  # measured beside the model, never saved with it


def nested_oof(parts: dict[str, np.ndarray], y: np.ndarray, fold: np.ndarray) -> np.ndarray:
    """Calibrated OOF output where weights and calibrator for each fold were chosen on the other folds only."""
    out = np.zeros(len(y))
    for k in np.unique(fold):
        tr, va = fold != k, fold == k
        sub = {n: p[tr] for n, p in parts.items()}
        wts = choose_weights(sub, y[tr])
        inner = fold[tr]
        cal, _, _ = choose_calibrator(blend(sub, wts), y[tr], inner)
        out[va] = apply_calibrator(cal, blend({n: p[va] for n, p in parts.items()}, wts))
    return out


def fit_stack(x: np.ndarray, y: np.ndarray, w: np.ndarray, groups: np.ndarray, kinds: np.ndarray, states: np.ndarray, ends: np.ndarray,
              params: dict[str, Any], feat_cols: list[str], meta: dict[str, Any], recent_from: str = RECENT_FROM) -> FitResult:
    """Fit members out-of-fold, choose weights and calibrator, set per-state limits on recent untouched blocks, refit on all."""
    oof, fold = oof_members(x, y, w, groups, params, feat_cols)
    weights = choose_weights(oof, y)
    oof_raw = blend(oof, weights)
    calibrator, oof_cal, cal_scores = choose_calibrator(oof_raw, y, fold)
    nested = nested_oof(oof, y, fold)
    real = kinds == "real"
    recent = real & (ends >= recent_from)
    if recent.sum() < MIN_STATE_BLOCKS:
        recent = real
    limits = state_limits(oof_cal[recent], states[recent])
    tried = None
    if set(RULE_INPUTS) <= set(feat_cols):
        cols = [feat_cols.index(c) for c in RULE_INPUTS]
        tried = still_gap_limits(x[real][:, cols], RULE_INPUTS, states[real], recent[real], RULE_ALPHA)
    limits["calibration_window_from"] = recent_from if recent.sum() < real.sum() else "all"
    members = fit_members(x, y, w, params, feat_cols)
    stack = Stack.from_members(members, feat_cols, weights, calibrator, limits, oof_cal[real], meta)
    return FitResult(stack, members, oof, fold, oof_raw, oof_cal, nested, cal_scores, recent, tried)
