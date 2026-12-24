"""Strictly causal Huber & Imhof (2019) cartel screens and control features.

Key upgrades over v2 screen.py:
  1. Zero future look-ahead: every block is normalized ONLY against strictly earlier
     trailing blocks from the same market (date < block_start).
  2. Full Huber & Imhof (2019) variance & distribution-shape statistics:
     coefficient of variation (CV), range-to-modal spread, skewness, excess kurtosis,
     IQR-to-range, tail ratio, lag-1 autocorrelation, and KS divergence vs trailing past.
  3. Chronic / persistent-level screen (fixes the Kurnool 2021 blind spot):
     trailing 4-block cross-market gap level z-score and sustained discount share,
     which remain visible even when a cartel has depressed prices for years.
  4. Real controls without fake MSP: rain_14d_z, arrivals_z, arrivals_missing,
     season_sin/cos, and verified Indian onion policy regime codes.
  5. Safe numerical guards: zero NaN/Inf on constant or degenerate price windows.
"""
from __future__ import annotations

import datetime as dt
import math
from typing import TYPE_CHECKING, Any

import numpy as np
from config import BLOCK_SIZE, MIN_PAST_BLOCKS, policy_regime_for_date

if TYPE_CHECKING:
    import pandas as pd

# Core raw statistics computed on a single 25-report window.
RAW_FEATURES: tuple[str, ...] = (
    "cv",
    "steady",
    "still",
    "level",
    "swing",
    "var_ratio_peers",
    "follow",
    "lag1_autocorr",
    "repeats",
    "levels_ratio",
    "run_ratio",
    "skew",
    "kurtosis",
    "iqr_to_range",
    "tail_ratio",
    "late_var_shift",
    "late_level_shift",
    "calm_peers",
    "range_to_modal",
    "lead_lag",
)

# Strictly causal model input columns (delta vs trailing past + persistent cross-market screens + controls).
FEATURE_NAMES: tuple[str, ...] = (
    # Within-market variance compression & rigidity (causal delta vs trailing past)
    "d_cv",
    "d_steady",
    "d_still",
    "d_swing",
    "d_follow",
    "d_lag1_autocorr",
    "d_repeats",
    "d_levels_ratio",
    "d_run_ratio",
    "d_skew",
    "d_kurtosis",
    "d_iqr_to_range",
    "d_tail_ratio",
    "d_late_var_shift",
    "d_late_level_shift",
    "d_lead_lag",
    "d_level",
    "abs_d_level",
    # Direct cross-market & distribution-shape signals (NO self-normalization erasure!)
    "raw_var_ratio_peers",
    "raw_steady",
    "raw_still",
    "raw_cv",
    "raw_skew",
    "raw_kurtosis",
    "raw_repeats",
    "raw_lag1_autocorr",
    "raw_lead_lag",
    "raw_range_to_modal",
    "ks_vs_past",
    # Persistent / chronic suppression screen (Kurnool-style long-running discounts)
    "persistent_gap_mean",
    "persistent_below_share",
    "raw_gap_level",
    # Macro & environmental controls (real data only; NO fake MSP)
    "calm_peers",
    "season_sin",
    "season_cos",
    "policy_regime",
    "arrivals_z",
    "arrivals_missing",
    "rain_14d_mm",
    "rain_missing",
)

FEATURE_GROUPS: dict[str, list[str]] = {
    "variance_compression": [
        "d_cv", "d_steady", "d_still", "d_swing", "raw_var_ratio_peers",
        "raw_steady", "raw_still", "raw_cv", "d_late_var_shift", "raw_range_to_modal",
    ],
    "shape_rigidity": [
        "d_skew", "d_kurtosis", "d_iqr_to_range", "d_tail_ratio",
        "raw_skew", "raw_kurtosis", "d_repeats", "d_levels_ratio",
        "d_run_ratio", "raw_repeats", "ks_vs_past",
    ],
    "comovement": ["d_follow", "d_lag1_autocorr", "raw_lag1_autocorr", "d_lead_lag", "raw_lead_lag"],
    "persistent_level": [
        "d_level", "abs_d_level", "d_late_level_shift",
        "persistent_gap_mean", "persistent_below_share", "raw_gap_level",
    ],
    "controls": [
        "calm_peers", "season_sin", "season_cos", "policy_regime",
        "arrivals_z", "arrivals_missing", "rain_14d_mm", "rain_missing",
    ],
}

EPS = 1e-6


def _safe(val: float, fallback: float = 0.0) -> float:
    return float(val) if math.isfinite(val) else fallback


def _longest_run(x: np.ndarray) -> int:
    if len(x) <= 1:
        return len(x)
    best = run = 1
    for same in np.diff(x) == 0:
        run = run + 1 if same else 1
        best = max(best, run)
    return best


def _lag1_corr(arr: np.ndarray) -> float:
    if len(arr) < 3:
        return 0.0
    a, b = arr[:-1], arr[1:]
    sa, sb = float(np.std(a)), float(np.std(b))
    if sa < EPS or sb < EPS:
        return 1.0 if float(np.mean(np.abs(np.diff(arr)))) < EPS else 0.0
    return _safe(float(np.corrcoef(a, b)[0, 1]), 0.0)


def _lead_lag(lp: np.ndarray, near: np.ndarray, max_lag: int = 4) -> float:
    """How much better the market's moves match its neighbours' EARLIER moves than their same-report moves.

    Near 0 for a market that moves with (or independently of) its peers; positive when it copies them a few
    reports late, a classic follow-the-leader collusion signature. Uses only prices inside the window.
    """
    a, b = np.diff(lp), np.diff(near)
    if len(a) < max_lag + 6:
        return 0.0

    def corr(x: np.ndarray, y: np.ndarray) -> float:
        sx, sy = float(np.std(x)), float(np.std(y))
        return 0.0 if sx < EPS or sy < EPS else _safe(float(np.corrcoef(x, y)[0, 1]), 0.0)

    lagged = max(corr(a[k:], b[:-k]) for k in range(1, max_lag + 1))
    return float(np.clip(lagged - corr(a, b), -2.0, 2.0))


def measure_window(
    lp: np.ndarray,
    near: np.ndarray,
    near_move: np.ndarray,
    low: np.ndarray | None = None,
    high: np.ndarray | None = None,
) -> dict[str, float]:
    """Compute Huber & Imhof (2019) variance, rigidity, and shape stats on a 25-day window."""
    lp = np.asarray(lp, dtype=np.float64)
    near = np.asarray(near, dtype=np.float64)
    near_move = np.asarray(near_move, dtype=np.float64)
    prices = np.exp(np.clip(lp, 0.0, 15.0))
    mean_p = float(np.mean(prices)) + EPS
    cv = float(np.std(prices) / mean_p)

    gap = lp - near
    own_diff = np.diff(lp) if len(lp) > 1 else np.array([0.0])
    moves = float(np.mean(np.abs(own_diff)))
    others = float(np.nanmean(near_move)) if np.any(np.isfinite(near_move)) else 0.01
    gap_sd = float(np.std(gap))
    lp_sd = float(np.std(lp))
    near_sd = float(np.std(near))
    near_var = float(np.var(near))
    centred = gap - float(np.mean(gap))
    half = max(1, len(lp) // 2)

    q25, q75 = np.percentile(prices, [25, 75])
    p_range = float(np.max(prices) - np.min(prices))
    iqr_to_range = float((q75 - q25) / (p_range + EPS)) if p_range > EPS else 0.0
    q05, q95 = np.percentile(prices, [5, 95])
    tail_ratio = float((q95 - q05) / ((q75 - q25) + EPS)) if (q75 - q25) > EPS else 0.0

    # Safe skew and excess kurtosis (guarded against constant windows).
    if gap_sd > 1e-4:
        skew = float(np.mean(centred ** 3) / (gap_sd ** 3))
        kurtosis = float(np.mean(centred ** 4) / (gap_sd ** 4) - 3.0)
    else:
        skew, kurtosis = 0.0, 0.0

    if low is not None and high is not None and len(low) == len(prices) and len(high) == len(prices):
        lo_arr = np.asarray(low, dtype=np.float64)
        hi_arr = np.asarray(high, dtype=np.float64)
        range_to_modal = float(np.nanmedian(np.maximum(hi_arr - lo_arr, 0.0) / (prices + EPS)))
    else:
        range_to_modal = 0.0

    # Clip extreme moments for numerical stability under Hypothesis fuzzing.
    out = {
        "cv": _safe(min(cv, 5.0)),
        "steady": _safe(math.log(gap_sd + 1e-3)),
        "still": _safe(math.log(moves + 1e-3) - math.log(max(others, 0.0) + 1e-3)),
        "level": _safe(float(np.clip(np.mean(gap), -2.0, 2.0))),
        "swing": _safe(math.log(lp_sd + 1e-3)),
        "var_ratio_peers": _safe(math.log((lp_sd + 1e-3) / (near_sd + 1e-3))),
        "follow": _safe(float(np.clip(np.mean((lp - lp.mean()) * (near - near.mean())) / (near_var + 1e-4), -5.0, 5.0))),
        "lag1_autocorr": _safe(_lag1_corr(gap)),
        "repeats": _safe(float(np.mean(np.abs(own_diff) < 1e-9))),
        "levels_ratio": _safe(len(np.unique(np.round(lp, 6))) / max(1, len(lp))),
        "run_ratio": _safe(_longest_run(np.round(lp, 6)) / max(1, len(lp))),
        "skew": _safe(float(np.clip(skew, -6.0, 6.0))),
        "kurtosis": _safe(float(np.clip(kurtosis, -3.0, 15.0))),
        "iqr_to_range": _safe(float(np.clip(iqr_to_range, 0.0, 1.0))),
        "tail_ratio": _safe(float(np.clip(tail_ratio, 0.0, 10.0))),
        "late_var_shift": _safe(math.log(float(np.std(gap[half:])) + 1e-3) - math.log(float(np.std(gap[:half])) + 1e-3)),
        "late_level_shift": _safe(float(np.clip(np.mean(gap[half:]) - np.mean(gap[:half]), -2.0, 2.0))),
        "calm_peers": _safe(math.log(near_sd + 1e-3)),
        "range_to_modal": _safe(float(np.clip(range_to_modal, 0.0, 3.0))),
        "lead_lag": _safe(_lead_lag(lp, near)),
    }
    return out


def _ks_2samp_stat(a: np.ndarray, b: np.ndarray) -> float:
    """Exact two-sample KS statistic max|F_a(x) - F_b(x)| without scipy p-value overhead."""
    na, nb = len(a), len(b)
    if na == 0 or nb == 0:
        return 0.0
    sa = np.sort(a)
    sb = np.sort(b)
    all_v = np.concatenate((sa, sb))
    cdf_a = np.searchsorted(sa, all_v, side="right") / na
    cdf_b = np.searchsorted(sb, all_v, side="right") / nb
    return float(np.max(np.abs(cdf_a - cdf_b)))


def _day_of_year(iso: str) -> int:
    try:
        return dt.date.fromisoformat(iso[:10]).timetuple().tm_yday
    except ValueError:
        return 1


def build_feature_vector(
    raw: dict[str, float],
    past_raw: list[dict[str, float]],
    gap_series: np.ndarray,
    past_gaps: np.ndarray,
    end_date_iso: str,
    arrivals_z: float = 0.0,
    arrivals_missing: float = 1.0,
    rain_14d_mm: float = 0.0,
    rain_missing: float = 1.0,
    past_med: dict[str, float] | None = None,
) -> dict[str, float]:
    """Combine a window's raw stats with STRICTLY TRAILING past blocks + macro controls."""
    if past_med is not None:
        med = past_med
    elif not past_raw:
        med = {k: raw[k] for k in RAW_FEATURES}
    else:
        med = {k: float(np.median([o[k] for o in past_raw])) for k in RAW_FEATURES}

    # Two-sample KS statistic comparing current gap distribution vs trailing past gaps.
    ks_stat = _ks_2samp_stat(gap_series, past_gaps) if (len(past_gaps) >= 20 and len(gap_series) >= 5) else 0.0

    # Persistent/chronic suppression signal (last 4+ trailing windows including current).
    combined_gaps = np.concatenate([past_gaps[-100:], gap_series]) if len(past_gaps) else gap_series
    persistent_gap_mean = _safe(float(np.clip(np.mean(combined_gaps), -2.0, 2.0)))
    persistent_below_share = _safe(float(np.mean(combined_gaps < -0.05)))

    # Day-of-year seasonal encoding.
    angle = 2.0 * math.pi * _day_of_year(end_date_iso) / 365.25

    d_level = _safe(raw["level"] - med["level"])
    return {
        "d_cv": _safe(raw["cv"] - med["cv"]),
        "d_steady": _safe(raw["steady"] - med["steady"]),
        "d_still": _safe(raw["still"] - med["still"]),
        "d_swing": _safe(raw["swing"] - med["swing"]),
        "d_follow": _safe(raw["follow"] - med["follow"]),
        "d_lag1_autocorr": _safe(raw["lag1_autocorr"] - med["lag1_autocorr"]),
        "d_repeats": _safe(raw["repeats"] - med["repeats"]),
        "d_levels_ratio": _safe(raw["levels_ratio"] - med["levels_ratio"]),
        "d_run_ratio": _safe(raw["run_ratio"] - med["run_ratio"]),
        "d_skew": _safe(raw["skew"] - med["skew"]),
        "d_kurtosis": _safe(raw["kurtosis"] - med["kurtosis"]),
        "d_iqr_to_range": _safe(raw["iqr_to_range"] - med["iqr_to_range"]),
        "d_tail_ratio": _safe(raw["tail_ratio"] - med["tail_ratio"]),
        "d_late_var_shift": _safe(raw["late_var_shift"] - med["late_var_shift"]),
        "d_late_level_shift": _safe(raw["late_level_shift"] - med["late_level_shift"]),
        "d_lead_lag": _safe(raw["lead_lag"] - med["lead_lag"]),
        "d_level": d_level,
        "abs_d_level": abs(d_level),
        "raw_var_ratio_peers": raw["var_ratio_peers"],
        "raw_steady": raw["steady"],
        "raw_still": raw["still"],
        "raw_cv": raw["cv"],
        "raw_skew": raw["skew"],
        "raw_kurtosis": raw["kurtosis"],
        "raw_repeats": raw["repeats"],
        "raw_lag1_autocorr": raw["lag1_autocorr"],
        "raw_lead_lag": raw["lead_lag"],
        "raw_range_to_modal": raw["range_to_modal"],
        "ks_vs_past": _safe(ks_stat),
        "persistent_gap_mean": persistent_gap_mean,
        "persistent_below_share": persistent_below_share,
        "raw_gap_level": raw["level"],
        "calm_peers": raw["calm_peers"],
        "season_sin": math.sin(angle),
        "season_cos": math.cos(angle),
        "policy_regime": float(policy_regime_for_date(end_date_iso)),
        "arrivals_z": _safe(float(np.clip(arrivals_z, -5.0, 5.0))),
        "arrivals_missing": float(arrivals_missing),
        "rain_14d_mm": _safe(float(np.clip(rain_14d_mm, 0.0, 600.0))),
        "rain_missing": float(rain_missing),
    }


def make_causal_blocks(
    full: pd.DataFrame,
    markets: dict[str, dict[str, Any]],
    block_size: int = BLOCK_SIZE,
    max_span_days: int = 120,
    max_past_blocks: int = 10,
    rain_map: dict[str, dict[str, float]] | None = None,
    places: dict[str, dict[str, Any]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Build strictly causal 25-report blocks for wholesale markets.

    Unlike v2, each block ONLY looks at earlier blocks (idx < i). Zero future leakage.
    """
    import pandas as pd
    import screen as legacy_s

    out: dict[str, list[dict[str, Any]]] = {}
    for ident, g in full.groupby("id", sort=True):
        m = markets.get(ident)
        if not m or m["kind"] != "wholesale":
            continue
        f = g.dropna(subset=["gap", "near_move"]).sort_values("date")
        n = len(f) // block_size
        if n < (MIN_PAST_BLOCKS + 1):
            continue
        f = f.iloc[len(f) - n * block_size :]
        raw_frames = [f.iloc[i * block_size : (i + 1) * block_size] for i in range(n)]
        valid_frames = [fr for fr in raw_frames if (fr.date.iloc[-1] - fr.date.iloc[0]).days <= max_span_days]
        if len(valid_frames) < (MIN_PAST_BLOCKS + 1):
            continue

        # Pre-compute arrivals baseline strictly causally (expanding median/MAD).
        has_arr = "arrivals" in f.columns and f["arrivals"].notna().any()
        place = (places or {}).get(m.get("place", ""))
        rain_days = (rain_map or {}).get(f"{round(place['lat'], 2)},{round(place['lon'], 2)}", {}) if place else {}

        measured: list[dict[str, Any]] = []
        for fr in valid_frames:
            lp = fr.lp.to_numpy(dtype=np.float64)
            near = fr.near.to_numpy(dtype=np.float64)
            moves = fr.near_move.to_numpy(dtype=np.float64)
            low = fr.low.to_numpy(dtype=np.float64) if "low" in fr.columns else None
            high = fr.high.to_numpy(dtype=np.float64) if "high" in fr.columns else None
            measured.append(
                {
                    "frame": fr,
                    "lp": lp,
                    "near": near,
                    "moves": moves,
                    "low": low,
                    "high": high,
                    "step": legacy_s.price_steps(fr.price.to_numpy(dtype=np.float64)),
                    "dates": fr.date.to_numpy(),
                    "end_iso": str(pd.Timestamp(fr.date.iloc[-1]).date()),
                    "start_iso": str(pd.Timestamp(fr.date.iloc[0]).date()),
                    "raw": measure_window(lp, near, moves, low, high),
                    "arr_med": float(fr.arrivals.median()) if has_arr and fr.arrivals.notna().any() else float("nan"),
                }
            )

        blocks_for_market: list[dict[str, Any]] = []
        for i in range(MIN_PAST_BLOCKS, len(measured)):
            cur = measured[i]
            past_slice = measured[max(0, i - max_past_blocks) : i]  # STRICTLY EARLIER ONLY!
            past_raw = [p["raw"] for p in past_slice]
            past_med = {k: float(np.median([o[k] for o in past_raw])) for k in RAW_FEATURES}
            past_gaps = np.concatenate([p["lp"] - p["near"] for p in past_slice])

            # Causal arrivals z-score (expanding past blocks only).
            past_arr = np.array([p["arr_med"] for p in past_slice if math.isfinite(p["arr_med"])], dtype=np.float64)
            if math.isfinite(cur["arr_med"]) and len(past_arr) >= 3:
                med_a = float(np.median(past_arr))
                mad_a = float(1.4826 * np.median(np.abs(past_arr - med_a))) + 1.0
                arr_z, arr_miss = (cur["arr_med"] - med_a) / mad_a, 0.0
            else:
                arr_z, arr_miss = 0.0, 1.0

            # Causal 14-day rainfall ending on block's last report date.
            # Prefer pre-joined Open-Meteo ERA5 column from DuckDB (98.15% coverage) over legacy rain_map.
            last_dt = pd.Timestamp(cur["end_iso"])
            cur_fr = cur["frame"]
            if "rain_14d_mm" in cur_fr.columns and pd.notna(cur_fr["rain_14d_mm"].iloc[-1]):
                rain_mm, rain_miss = float(cur_fr["rain_14d_mm"].iloc[-1]), 0.0
            else:
                r_vals = [rain_days.get(str((last_dt - pd.Timedelta(days=k)).date())) for k in range(14)]
                if r_vals and None not in r_vals:
                    rain_mm, rain_miss = float(sum(v for v in r_vals if v is not None)), 0.0
                else:
                    rain_mm, rain_miss = 0.0, 1.0
            temp_max_7d = (
                float(cur_fr["temp_max_7d_c"].iloc[-1])
                if "temp_max_7d_c" in cur_fr.columns and pd.notna(cur_fr["temp_max_7d_c"].iloc[-1])
                else None
            )

            blocks_for_market.append(
                {
                    "id": ident,
                    "state": m["state"],
                    "start_iso": cur["start_iso"],
                    "end_iso": cur["end_iso"],
                    "dates": [str(pd.Timestamp(d).date()) for d in cur["dates"]],
                    "lp": cur["lp"],
                    "near": cur["near"],
                    "moves": cur["moves"],
                    "low": cur["low"],
                    "high": cur["high"],
                    "step": cur["step"],
                    "raw": cur["raw"],
                    "past_raw": past_raw,
                    "past_med": past_med,
                    "past_gaps": past_gaps,
                    "arrivals_z": arr_z,
                    "arrivals_missing": arr_miss,
                    "rain_14d_mm": rain_mm,
                    "rain_missing": rain_miss,
                    "temp_max_7d_c": temp_max_7d,
                }
            )
        if blocks_for_market:
            out[ident] = blocks_for_market
    return out


def vector_for_block(
    block: dict[str, Any],
    lp_override: np.ndarray | None = None,
    near_override: np.ndarray | None = None,
    moves_override: np.ndarray | None = None,
) -> dict[str, float]:
    """Compute feature dict for a block (optionally with synthetic injection overrides)."""
    lp = block["lp"] if lp_override is None else lp_override
    near = block["near"] if near_override is None else near_override
    moves = block["moves"] if moves_override is None else moves_override
    raw = block["raw"] if (lp_override is None and near_override is None and moves_override is None) else measure_window(
        lp, near, moves, block["low"], block["high"]
    )
    return build_feature_vector(
        raw=raw,
        past_raw=block["past_raw"],
        gap_series=lp - near,
        past_gaps=block["past_gaps"],
        end_date_iso=block["end_iso"],
        arrivals_z=block["arrivals_z"],
        arrivals_missing=block["arrivals_missing"],
        rain_14d_mm=block["rain_14d_mm"],
        rain_missing=block["rain_missing"],
        past_med=block.get("past_med"),
    )
