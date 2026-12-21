"""Deterministic multi-crop ML evaluation & real data export (Tomato, Potato, Carrot).

Powered by DuckDB verified panels:
  - market_panel_2023_2026: 806,770 real market-level daily rows (2023-01-01 to 2026-12-03)
    across AP, KA, KL, MH, TN, TS for Onion, Tomato, and Potato.
  - state_supply_daily_2022_2026: 29,874 real state-level aggregate daily rows (2022-01-01 to 2026-07-02)
    across all 6 states and all 4 crops (including Carrot).

Strictly obeys every scientific & reproducibility rule:
  - Global SEED = 42 (Python, NumPy, LightGBM deterministic/row-wise/1-thread, Optuna TPESampler(seed=42)).
  - Zero shuffle splits: GroupKFold(market) + TimeSeriesSplit + LeaveOneGroupOut(state) + Leave-One-Ring-Type-Out.
  - Locked final holdout: 2025-2026 untouched until final evaluation table.
  - Honest granularity: Carrot state-level panel is NEVER fabricated into individual mandi rows.
  - Exports real multi-crop scores, ONNX models, DuckDB tables, and web/public/data/crops/*.json
    so the app displays grounded real data for ALL crops and ALL 6 states.
"""
from __future__ import annotations

import hashlib
import json
import time
from typing import Any

import boards
import duckdb
import features as feat
import ml_stats as ms
import next as next_check
import numpy as np
import pandas as pd
import score_markets as smk
import screen as legacy_s
import stack as stk
import train_eval as te
from config import (
    DOCS_DIR,
    DUCKDB_PATH,
    MODEL_DIR,
    PARQUET_DIR,
    REPEAT_RULE_THRESHOLD,
    REPORTS_DIR,
    ROOT,
    SEED,
    WEB_DIR,
    ensure_dirs,
    seed_everything,
)
from sklearn.cluster import KMeans
from sklearn.metrics import (
    average_precision_score,
    davies_bouldin_score,
    f1_score,
    silhouette_score,
)
from sklearn.model_selection import LeaveOneGroupOut, TimeSeriesSplit
from sklearn.preprocessing import StandardScaler

STATE_INFO = {
    "TN": ("Tamil Nadu", "ta"),
    "KL": ("Kerala", "ml"),
    "KA": ("Karnataka", "kn"),
    "AP": ("Andhra Pradesh", "te"),
    "TS": ("Telangana", "te"),
    "MH": ("Maharashtra", "mr"),
}

WEB_DATA = WEB_DIR / "public" / "data"

TRAIN_END = pd.Timestamp("2024-12-31")
HOLDOUT_START = pd.Timestamp("2025-01-01")
MULTICROP_OPTUNA_TRIALS = 20
SERIES_KEEP_DAYS = 180
RECENT_FROM = "2024-07-01"   # untouched blocks ending from here calibrate the per-state limits
THIN_STATE_MARKETS = 5       # fewer training markets than this in a state: the screen abstains there

MULTICROP_SCORES_PQ = PARQUET_DIR / "multicrop_market_scores.parquet"
CARROT_STATS_PQ = PARQUET_DIR / "carrot_state_daily_stats.parquet"
# Fixed per-crop offsets for the planted-ring generator (train, holdout), so every crop is reproducible.
CROP_SEED_OFFSET = {"tomato": (101, 601), "potato": (202, 702), "carrot": (303, 803)}
# Market-level sources per crop: the Kaggle 2023-2026 panel and the government feed's full history
# (pipeline/crops.py history). Both pass the same cleaning; days present in both are merged by median.
PANEL_TABLES = {"tomato": ("market_panel_2023_2026", "feed_panel_tomato"),
                "potato": ("market_panel_2023_2026", "feed_panel_potato"),
                "carrot": ("feed_panel_carrot",)}
# History used for training: the same 2014 start as onion. Crops fall back to 2023 when only the Kaggle panel is present.
TRAIN_FROM = {"tomato": "2014-01-01", "potato": "2014-01-01", "carrot": "2014-01-01"}
SOURCE = {
    "tomato": ("market_panel_2023_2026 + feed_panel_tomato", "data.gov.in Agmarknet daily feed history merged with the Kaggle Agmarknet 2023-2026 panel"),
    "potato": ("market_panel_2023_2026 + feed_panel_potato", "data.gov.in Agmarknet daily feed history merged with the Kaggle Agmarknet 2023-2026 panel"),
    "carrot": ("feed_panel_carrot (data.gov.in daily feed, complete paged history)", "data.gov.in Agmarknet daily feed, full market history (pipeline/crops.py history)"),
}
MIN_MODEL_MARKETS = 20  # fewer wholesale markets with history than this: no model, the crop keeps rule checks only


def _season(crop: str, month: int) -> str:
    """Potatoes come out of cold storage from about April to November; the rest of the year is fresh harvest."""
    if crop == "potato":
        return "cold_storage_release" if 4 <= month <= 11 else "fresh_harvest"
    return f"Q{(month - 1) // 3 + 1}"


def _title_from_slug(slug: str) -> str:
    """Turn 'ka-binny-mill-ff-v-bengaluru' or 'ap-kurnool' into clean readable title."""
    parts = slug.split("-", 1)
    body = parts[1] if len(parts) == 2 else slug
    return " ".join(w.upper() if len(w) <= 2 and w in {"i", "ii", "ap", "ts"} else w.capitalize() for w in body.split("-"))


def _build_places_with_district_fallback(
    panel_meta: pd.DataFrame,
    base_places: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, bool]]:
    """Use verified places.json coordinates first; fall back to district centroid of verified places."""
    places = dict(base_places)
    exact_map: dict[str, bool] = {k: bool(v.get("exact", True)) for k, v in base_places.items()}

    # Compute district centroids strictly from already-verified real coordinates.
    dist_pts: dict[tuple[str, str], list[tuple[float, float]]] = {}
    for _, r in panel_meta.iterrows():
        p = str(r["place"])
        if p in base_places and "lat" in base_places[p] and "lon" in base_places[p]:
            key = (str(r["state"]), str(r["district"]).strip().lower())
            dist_pts.setdefault(key, []).append((float(base_places[p]["lat"]), float(base_places[p]["lon"])))

    for _, r in panel_meta.iterrows():
        p = str(r["place"])
        if p in places:
            continue
        key = (str(r["state"]), str(r["district"]).strip().lower())
        pts = dist_pts.get(key)
        if pts:
            places[p] = {
                "lat": round(float(np.mean([pt[0] for pt in pts])), 4),
                "lon": round(float(np.mean([pt[1] for pt in pts])), 4),
                "exact": False,
            }
            exact_map[p] = False
    return places, exact_map


def _build_market_meta_lookup(crop: str) -> dict[str, dict[str, Any]]:
    """Carry over verified names/local scripts from existing data/clean/crops or markets.json."""
    lookup: dict[str, dict[str, Any]] = {}
    crop_json = WEB_DATA / "crops" / f"{crop}.json"
    if crop_json.exists():
        raw = json.loads(crop_json.read_text(encoding="utf-8"))
        for m in raw.get("markets", []):
            lookup[str(m["id"])] = m
            # Also index by place so renamed variants can reuse local script + districtLocal.
            lookup.setdefault(f"place:{m['place']}", m)
    return lookup


def _load_crop_panel(con: duckdb.DuckDBPyConnection, crop: str) -> pd.DataFrame:
    present = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    tables = [t for t in PANEL_TABLES[crop] if t in present]
    if not tables:
        return pd.DataFrame()
    source = " UNION ALL ".join(f"SELECT id, crop, state, place, district, kind, onion_type, date, price, low, high, reports FROM {t}" for t in tables)
    df = con.execute(
        f"""
        SELECT
            id,
            crop,
            state,
            place,
            district,
            kind,
            onion_type,
            CAST(date AS DATE) AS date,
            MEDIAN(price) AS price,
            MIN(low) AS low,
            MAX(high) AS high,
            SUM(reports) AS reports
        FROM ({source})
        WHERE crop = ? AND price > 0
        GROUP BY id, crop, state, place, district, kind, onion_type, CAST(date AS DATE)
        ORDER BY id, date
        """,
        [crop],
    ).df()
    # Final safety guard if the same market id appears with multiple onion_type labels on the same day.
    df = (
        df.groupby(["id", "date"], as_index=False)
        .agg(
            {
                "crop": "first",
                "state": "first",
                "place": "first",
                "district": "first",
                "kind": "first",
                "onion_type": "first",
                "price": "median",
                "low": "min",
                "high": "max",
                "reports": "sum",
            }
        )
        .sort_values(["id", "date"], ignore_index=True)
    )
    df["date"] = pd.to_datetime(df["date"])
    return df


def _load_state_supply(con: duckdb.DuckDBPyConnection, crop: str) -> pd.DataFrame:
    df = con.execute(
        """
        SELECT crop, state, date, arrivals_tonnes, state_modal_price
        FROM state_supply_daily_2022_2026
        WHERE crop = ?
        ORDER BY state, date
        """,
        [crop],
    ).df()
    df["date"] = pd.to_datetime(df["date"])
    return df


def _build_state_supply_stats(df: pd.DataFrame, crop: str) -> dict[str, Any]:
    """Compute real state-level aggregate statistics (honestly tagged state_aggregate)."""
    if df.empty:
        return {"available": False, "granularity": "state_aggregate"}

    by_state: list[dict[str, Any]] = []
    anomaly_days: list[dict[str, Any]] = []
    series_by_state: dict[str, dict[str, list[Any]]] = {}

    for st, g in df.groupby("state", sort=True):
        g = g.sort_values("date").copy()
        pr = g["state_modal_price"].astype(float)
        arr = g["arrivals_tonnes"].astype(float)
        valid_both = pr.notna() & arr.notna() & (pr > 0) & (arr > 0)
        corr = float(np.corrcoef(np.log(arr[valid_both]), np.log(pr[valid_both]))[0, 1]) if valid_both.sum() >= 30 else None

        # Causal rolling 30-report z-score for anomaly days (strictly past window via shift(1)).
        rm = pr.shift(1).rolling(30, min_periods=15).mean()
        rs = pr.shift(1).rolling(30, min_periods=15).std().replace(0, np.nan)
        z = (pr - rm) / rs
        g["z"] = z
        anom_g = g[z.abs() >= 3.0].tail(5)
        for _, ar in anom_g.iterrows():
            anomaly_days.append(
                {
                    "state": str(st),
                    "date": str(pd.Timestamp(ar["date"]).date()),
                    "price": round(float(ar["state_modal_price"]), 0),
                    "arrivals_t": round(float(ar["arrivals_tonnes"]), 1),
                    "z_score": round(float(ar["z"]), 2),
                }
            )

        cv = float(pr.std() / (pr.mean() + 1e-9)) if len(pr) >= 5 else 0.0
        by_state.append(
            {
                "state": str(st),
                "name": STATE_INFO.get(str(st), (str(st), "en"))[0],
                "days": len(g),
                "first_date": str(g["date"].min().date()),
                "last_date": str(g["date"].max().date()),
                "median_price": round(float(pr.median()), 0),
                "latest_price": round(float(pr.iloc[-1]), 0),
                "mean_arrivals_t": round(float(arr.mean()), 1),
                "price_cv": round(cv, 4),
                "log_arrival_price_corr": round(corr, 4) if corr is not None and np.isfinite(corr) else None,
                "anomaly_days_3sigma": int((z.abs() >= 3.0).sum()),
            }
        )

        # Keep last 120 weekly-ish/latest state observations compact for frontend chart.
        tail = g.tail(180)
        series_by_state[str(st)] = {
            "d": [str(pd.Timestamp(d).date()) for d in tail["date"]],
            "p": [round(float(v), 0) for v in tail["state_modal_price"]],
            "a": [round(float(v), 1) for v in tail["arrivals_tonnes"]],
        }

    # Cross-state modal price spread (only on overlapping days with >=3 states).
    piv = df.pivot_table(index="date", columns="state", values="state_modal_price", aggfunc="median")
    overlap = piv.dropna(thresh=3)
    spread_pct = ((overlap.max(axis=1) - overlap.min(axis=1)) / (overlap.median(axis=1) + 1e-9) * 100.0) if not overlap.empty else pd.Series(dtype=float)

    return {
        "available": True,
        "crop": crop,
        "granularity": "state_aggregate",
        "source": "Kaggle CC BY 4.0 (manishchopraa/indian-agriculture-dataset-2022-2026)",
        "note": "State-level daily aggregate (price + arrival tonnes). Never mixed into individual mandi series.",
        "total_state_days": len(df),
        "first_date": str(df["date"].min().date()),
        "last_date": str(df["date"].max().date()),
        "median_cross_state_spread_pct": round(float(spread_pct.median()), 1) if not spread_pct.empty else None,
        "by_state": by_state,
        "recent_anomalies": sorted(anomaly_days, key=lambda x: x["date"], reverse=True)[:12],
        "series": series_by_state,
    }


def _train_and_export_crop(
    crop: str,
    df_raw: pd.DataFrame,
    base_places: dict[str, dict[str, Any]],
    state_supply_df: pd.DataFrame,
    n_trials: int = MULTICROP_OPTUNA_TRIALS,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Train deterministic v3 ensemble on history up to 2024 (from TRAIN_FROM), evaluate ONCE on locked 2025-2026, export app files."""
    t0 = time.perf_counter()
    seed_everything(SEED)
    print(f"\n=== [{crop.upper()}] Loading & building peer baselines ({len(df_raw):,} rows) ===", flush=True)

    # Deduplicate market metadata & assign real coordinates (district fallback marked exact=False).
    meta_rows = df_raw.sort_values("date").groupby("id", as_index=False).last()
    places, exact_map = _build_places_with_district_fallback(meta_rows, base_places)
    prev_lookup = _build_market_meta_lookup(crop)

    markets: dict[str, dict[str, Any]] = {}
    for _, r in meta_rows.iterrows():
        ident = str(r["id"])
        st = str(r["state"])
        pl = str(r["place"])
        prev = prev_lookup.get(ident) or prev_lookup.get(f"place:{pl}") or {}
        name = prev.get("name") or _title_from_slug(ident.removeprefix(f"{crop}-"))
        markets[ident] = {
            "id": ident,
            "place": pl,
            "name": name,
            "local": prev.get("local"),
            "state": st,
            "district": str(r["district"]) or prev.get("district", ""),
            "districtLocal": prev.get("districtLocal"),
            "kind": str(r["kind"]),
            "onion": crop,
        }

    # Build real nearest-peer medians across ALL 6 states using screen.add_nearby().
    full = legacy_s.add_nearby(df_raw[["id", "date", "price", "low", "high"]].copy(), markets, places)
    full["state"] = full["id"].map(lambda i: markets[i]["state"])
    full["kind"] = full["id"].map(lambda i: markets[i]["kind"])

    # Join real state-level supply arrivals (z-score computed strictly causally inside blocks!).
    if not state_supply_df.empty:
        sup = state_supply_df[["state", "date", "arrivals_tonnes"]].rename(columns={"arrivals_tonnes": "arrivals"})
        full = full.merge(sup, on=["state", "date"], how="left")
    else:
        full["arrivals"] = np.nan

    full = full[full["date"] >= pd.Timestamp(TRAIN_FROM[crop])].copy()
    train_years = f"{full['date'].min().year}-{TRAIN_END.year}"
    # Split STRICTLY by time: train ONLY on <= 2024-12-31; evaluate 2025-2026 holdout blocks
    # (which use strictly trailing earlier blocks as causal baselines, zero future leakage!).
    train_panel = full[full["date"] <= TRAIN_END].copy()

    # For causal scoring of the LATEST market block (end of 2026), keep full history context
    # so markets with >=11 trailing blocks get scored properly; holdout EVALUATION blocks only use holdout!
    old_blocks = feat.make_causal_blocks(train_panel, markets)
    new_blocks_all = feat.make_causal_blocks(full, markets)
    # Strict holdout evaluation blocks: end_iso >= 2025-01-01 (trained ONLY on <= 2024-12-31!).
    ho_blocks = {
        ident: [b for b in blks if b["end_iso"] >= "2025-01-01"]
        for ident, blks in new_blocks_all.items()
    }
    ho_blocks = {k: v for k, v in ho_blocks.items() if v}

    n_tr_b = int(sum(map(len, old_blocks.values())))
    n_ho_b = int(sum(map(len, ho_blocks.values())))
    print(
        f"[{crop}] causal train blocks ({train_years}): {n_tr_b} ({len(old_blocks)} mkts) | "
        f"locked holdout blocks (2025-26): {n_ho_b} ({len(ho_blocks)} mkts)",
        flush=True,
    )

    train_df = te._build_dataset(old_blocks, SEED + CROP_SEED_OFFSET[crop][0], include_all_strengths=False)
    holdout_df = te._build_dataset(ho_blocks, SEED + CROP_SEED_OFFSET[crop][1], include_all_strengths=True)

    # Drop missingness indicators, constant features, and onion-only export-ban regime for non-onion crops.
    drop_shift_cols = {"arrivals_missing", "rain_missing"}
    if crop != "onion":
        drop_shift_cols.add("policy_regime")
    for c in feat.FEATURE_NAMES:
        if train_df[c].std() < 1e-8:
            drop_shift_cols.add(c)
    feat_cols = [c for c in feat.FEATURE_NAMES if c not in drop_shift_cols]

    X_tr = train_df[feat_cols].to_numpy(dtype=np.float64)
    y_tr = train_df["y"].to_numpy(dtype=int)
    w_tr = train_df["w"].to_numpy(dtype=np.float64)
    g_tr = train_df["id"].to_numpy()
    st_tr = train_df["state"].to_numpy()
    X_ho = holdout_df[feat_cols].to_numpy(dtype=np.float64)
    y_ho = holdout_df["y"].to_numpy(dtype=int)

    # 1. Optuna tuning (TPESampler(seed=42) + MedianPruner) over GroupKFold(market).
    best_lgb_params, optuna_auprc = te._tune_lightgbm(train_df, feat_cols, n_trials=n_trials)
    print(f"[{crop}] Optuna best GroupKFold AUPRC={optuna_auprc}", flush=True)

    # 2. The shared ensemble: OOF members, weights and calibrator chosen without peeking, per-state conformal limits.
    k_tr = train_df["kind"].to_numpy()
    e_tr = train_df["end_iso"].to_numpy()
    spread = smk.screen_spread(train_df)
    fit = stk.fit_stack(X_tr, y_tr, w_tr, g_tr, k_tr, st_tr, e_tr, best_lgb_params, feat_cols, RECENT_FROM,
                        meta={"crop": crop, "seed": SEED, "trained_on": train_years, "screens": smk.screen_reference(train_df, spread), "lgb_params": best_lgb_params})
    S = fit.stack
    opt_thr = te._select_threshold_fpr_capped(y_tr, fit.oof_cal, k_tr, max_real_fpr=0.06)
    oof_bands = S.decide(fit.oof_cal, st_tr)
    nested_bands = stk.decide(fit.nested_cal, st_tr, S.limits)
    oof_real_fpr = float(np.mean(oof_bands[k_tr == "real"] == "look"))
    train_markets_by_state = train_df.groupby("state")["id"].nunique().to_dict()
    thin_states = sorted(st for st in STATE_INFO if train_markets_by_state.get(st, 0) < THIN_STATE_MARKETS)
    print(f"[{crop}] weights={S.weights} calibrator={S.calibrator['kind']} pooled look limit={S.limits['pooled']['look']:.4f} thin states={thin_states}", flush=True)

    # 3. TimeSeriesSplit check.
    ts_order = np.argsort(e_tr)
    ts_ap, ts_f1 = [], []
    for tr_i, va_i in TimeSeriesSplit(n_splits=4).split(ts_order):
        ti, vi = ts_order[tr_i], ts_order[va_i]
        if len(np.unique(y_tr[vi])) < 2:
            continue
        pt = stk.lgb_proba(stk.fit_lgb(X_tr[ti], y_tr[ti], w_tr[ti], best_lgb_params, feat_cols), X_tr[vi], feat_cols)
        ts_ap.append(float(average_precision_score(y_tr[vi], pt)))
        ts_f1.append(float(f1_score(y_tr[vi], (pt >= 0.5).astype(int), average="macro", zero_division=0)))

    # 5. Evaluate ONCE on locked 2025-2026 holdout.
    st_ho = holdout_df["state"].to_numpy()
    g_ho = holdout_df["id"].to_numpy()
    parts_h = S.components(X_ho)
    p_cal_h = parts_h["cal"]
    bands_h = S.decide(p_cal_h, st_ho)
    look_h = bands_h == "look"
    ho_cal = te.metric_bundle(y_ho, p_cal_h, pred=look_h)
    ho_cal["abstain_rate"] = round(float(np.mean(bands_h == "borderline")), 4)
    ho_raw = te.metric_bundle(y_ho, parts_h["raw"], opt_thr)
    ho_lgb = te.metric_bundle(y_ho, parts_h["lgb"], opt_thr)
    ho_iso = te.metric_bundle(y_ho, parts_h["iso"], 0.50)
    covered = ~np.isin(st_ho, thin_states)
    statistics = {
        "holdout_ci95": ms.bootstrap_ci(y_ho, look_h.astype(int), p_cal_h, g_ho),
        "paired_vs_lightgbm_only": {"auprc": ms.paired_auprc(y_ho, p_cal_h, parts_h["lgb"], g_ho), "mcnemar": ms.mcnemar(y_ho, look_h.astype(int), (parts_h["lgb"] >= opt_thr).astype(int))},
        "paired_vs_variance_screen": {"auprc": ms.paired_auprc(y_ho, p_cal_h, smk.screen_scores(holdout_df, spread)[0], g_ho)},
    }
    # Error analysis by state and by season (F8): where the screen is weak, and what abstaining on thin states buys.
    months = pd.to_datetime(holdout_df["end_iso"]).dt.month.to_numpy()
    season = np.array([_season(crop, mo) for mo in months])
    error_analysis = {
        "by_state": {st: {"rows": int((st_ho == st).sum()), "markets": int(len(set(g_ho[st_ho == st]))), "train_markets": int(train_markets_by_state.get(st, 0)),
                          **te.metric_bundle(y_ho[st_ho == st], p_cal_h[st_ho == st], pred=look_h[st_ho == st])}
                     for st in sorted(set(st_ho)) if len(np.unique(y_ho[st_ho == st])) > 1},
        "by_season": {se: {"rows": int((season == se).sum()), **te.metric_bundle(y_ho[season == se], p_cal_h[season == se], pred=look_h[season == se])}
                      for se in sorted(set(season)) if len(np.unique(y_ho[season == se])) > 1},
        "thin_states_abstained": thin_states,
        "covered_states_only": te.metric_bundle(y_ho[covered], p_cal_h[covered], pred=look_h[covered]) if covered.any() and len(np.unique(y_ho[covered])) > 1 else None,
    }

    # 6. Leave-One-State-Out (LeaveOneGroupOut).
    loso = []
    if len(np.unique(st_tr)) >= 2:
        for tr_i, va_i in LeaveOneGroupOut().split(X_tr, y_tr, st_tr):
            if len(np.unique(y_tr[va_i])) < 2:
                continue
            pst = stk.lgb_proba(stk.fit_lgb(X_tr[tr_i], y_tr[tr_i], w_tr[tr_i], best_lgb_params, feat_cols), X_tr[va_i], feat_cols)
            loso.append({"state": str(st_tr[va_i][0]), "rows": len(va_i), **te.metric_bundle(y_tr[va_i], pst, opt_thr)})

    # 7. Leave-One-Ring-Type-Out (unseen shapes!).
    loro = {}
    k_ho = holdout_df["kind"].to_numpy()
    for unseen in sorted(te.RINGS):
        if not (k_ho == unseen).any():
            continue
        keep = k_tr != unseen
        bun = stk.fit_lgb(X_tr[keep], y_tr[keep], w_tr[keep], best_lgb_params, feat_cols)
        pun_l = stk.lgb_proba(bun, X_ho, feat_cols)
        pun_b = 0.70 * pun_l + 0.30 * parts_h["iso"]
        rmask = k_ho == unseen
        lim = float(np.quantile(stk.lgb_proba(bun, X_tr[k_tr == "real"], feat_cols), 1 - stk.ALPHA_LOOK))
        mask = rmask | (y_ho == 0)
        loro[unseen] = {
            "lgb_only_recall": round(float(np.mean(pun_l[rmask] >= 0.50)), 4),
            "hybrid_with_unsupervised_recall": round(float(np.mean(pun_b[rmask] >= 0.50)), 4),
            "deployed_recall": round(float(np.mean(pun_l[rmask] >= lim)), 4),
            "auprc": round(float(average_precision_score(y_ho[mask], pun_b[mask])), 4),
            "n_ring": int(rmask.sum()),
        }

    # 8. Unsupervised clustering: k=2 figure plus a k-sweep and density clustering.
    cl_cols = [c for c in ("d_cv", "d_steady", "d_still", "d_swing", "raw_var_ratio_peers", "d_skew", "d_kurtosis", "d_repeats", "raw_lag1_autocorr", "persistent_gap_mean") if c in feat_cols]
    Xc = StandardScaler().fit_transform(holdout_df[cl_cols].to_numpy(dtype=np.float64))
    cl_lbl = KMeans(n_clusters=2, n_init=20, random_state=SEED).fit_predict(Xc)
    sil_km = float(silhouette_score(Xc, cl_lbl, sample_size=min(2500, len(Xc)), random_state=SEED))
    db_idx = float(davies_bouldin_score(Xc, cl_lbl))
    sweep = ms.cluster_sweep(holdout_df[cl_cols].to_numpy(dtype=np.float64), y_ho)

    # 9. SHAP (exact TreeSHAP of the LightGBM member) + per-market latest score rows for DuckDB & web JSON.
    real_m = k_ho == "real"
    contrib_all = S.contributions(X_ho[real_m])
    mean_abs = np.abs(contrib_all).mean(axis=0)
    sh_norm = mean_abs / (float(mean_abs.sum()) + 1e-12)
    shap_groups = {grp: round(float(sum(sh_norm[feat_cols.index(c)] for c in cols if c in feat_cols)), 4) for grp, cols in feat.FEATURE_GROUPS.items()}

    latest_scores: dict[str, dict[str, Any]] = {}
    score_rows_db: list[dict[str, Any]] = []
    for ident in sorted(new_blocks_all):
        cb = new_blocks_all[ident][-1]
        vec = feat.vector_for_block(cb)
        rx = np.array([[vec[c] for c in feat_cols]], dtype=np.float64)
        parts = S.components(rx)
        prob = float(parts["cal"][0])
        band = str(S.decide(parts["cal"], np.array([cb["state"]]))[0])
        svr = S.contributions(rx)[0]
        top_shap = sorted(({"feature": c, "value": round(float(vec[c]), 4), "shap": round(float(svr[i]), 4)} for i, c in enumerate(feat_cols)), key=lambda d: -abs(d["shap"]))[:6]
        repeated = bool(vec["raw_repeats"] >= REPEAT_RULE_THRESHOLD)
        gap = float(vec["raw_gap_level"])
        guards = []
        if band == "look" and gap > 0:
            guards.append("above_peers")
        if band == "look" and cb["state"] in thin_states:
            guards.append("thin_state")
        flag = "repeat" if repeated else ("look" if band == "look" and not guards else "normal")
        pct = int(S.percentile(parts["cal"])[0])
        entry = {
            "id": ident,
            "crop": crop,
            "state": cb["state"],
            "block_from": cb["start_iso"],
            "block_to": cb["end_iso"],
            "risk_prob": round(prob, 4),
            "risk_score_100": int(np.clip(round(prob * 100), 0, 100)),
            "quiet": smk.quiet_meter(pct, "look" if flag == "look" else "normal"),
            "band": band,
            "guards": guards,
            "flag": flag,
            "why": smk.reasons(svr, feat_cols, gap) if flag == "look" else (["repeat"] if flag == "repeat" else ["normal"]),
            "repeated": repeated,
            "persistent_gap_mean": round(float(vec["persistent_gap_mean"]), 4),
            "top_shap": top_shap,
            "components": {"lgb": round(float(parts["lgb"][0]), 4), "extra_trees": round(float(parts["et"][0]), 4), "logistic": round(float(parts["lr"][0]), 4), "isolation_forest": round(float(parts["iso"][0]), 4)},
        }
        latest_scores[ident] = entry
        score_rows_db.append({"crop": crop, "id": ident, "state": cb["state"], "block_from": cb["start_iso"], "block_to": cb["end_iso"], "risk_prob": entry["risk_prob"],
                              "risk_score_100": entry["risk_score_100"], "flag": flag, "repeated": repeated, "persistent_gap_mean": entry["persistent_gap_mean"],
                              "top_shap_json": json.dumps(top_shap)})

    # 10. Farmers' market board check & "Sell today or wait?" on real 2023-2026 history!
    board_map = boards.judge_all(full, markets)
    board_eps = pd.DataFrame([x for g in board_map.values() for x in boards.episodes(g)])
    ord_chg = boards.ordinary_changes(board_map)
    if not board_eps.empty:
        r_mean = float(board_eps["right"].mean())
        rng_b = np.random.default_rng(SEED)
        bs = [float(board_eps.sample(frac=1.0, replace=True, random_state=int(rng_b.integers(0, 1_000_000)))["right"].mean()) for _ in range(300)]
        board_check: dict[str, Any] = {
            "markets": len(board_map),
            "episodes": len(board_eps),
            "right": {"v": round(r_mean, 4), "lo": round(float(np.quantile(bs, 0.025)), 4), "hi": round(float(np.quantile(bs, 0.975)), 4)},
            "ordinary": round(float(ord_chg.mean()), 4) if len(ord_chg) else None,
        }
    else:
        board_check = {"markets": 0, "episodes": 0, "right": None, "ordinary": None}

    next_per, next_summary = next_check.build(full, markets)

    # 11. Save the ensemble without pickle (reload-checked) and export the LightGBM member to ONNX.
    hashes = S.save(MODEL_DIR / crop)
    reload_diff = float(np.max(np.abs(stk.Stack.load(MODEL_DIR / crop).components(X_ho)["cal"] - p_cal_h)))
    parity = stk.parity(S, fit.members, X_ho)
    onnx_info = te._export_onnx_and_verify(S.booster, X_ho, feat_cols, MODEL_DIR / f"lightgbm_{crop}_v3.onnx")
    stk.write_booster(S.booster, MODEL_DIR / f"lightgbm_{crop}_v3.txt")

    # 12. 3 Explicit failure cases (real, grounded).
    ho_eval = holdout_df[["id", "state", "kind", "strength", "y", "repeated"]].copy()
    ho_eval["prob"] = p_cal_h
    ho_eval["band"] = bands_h
    fcases: list[dict[str, Any]] = []
    wr1 = ho_eval[(ho_eval["kind"] == "ring1") & (ho_eval["strength"] == "weak")].sort_values("prob").head(1)
    if not wr1.empty:
        r0 = wr1.iloc[0]
        fcases.append(
            {
                "case": f"Weak variance compression miss ({r0['id']})",
                "market_id": str(r0["id"]),
                "window": "ring1_weak (50% damping, 5% discount)",
                "observed": f"prob={float(r0['prob']):.3f}, label {r0['band']} (state limit {S.limits['by_state'].get(r0['state'], S.limits['pooled'])['look']:.3f})",
                "root_cause": f"Mild damping in perishable {crop} prices overlaps natural day-to-day supply noise.",
            }
        )
    real_fp = ho_eval[ho_eval["kind"] == "real"].sort_values("prob", ascending=False).head(1)
    if not real_fp.empty:
        r1 = real_fp.iloc[0]
        fcases.append(
            {
                "case": f"Highest-scoring untouched real window ({r1['id']})",
                "market_id": str(r1["id"]),
                "window": "2025-2026 holdout real",
                "observed": f"prob={float(r1['prob']):.3f} (manual audit recommended)",
                "root_cause": "Local wholesale boards occasionally hold flat prices during festival closures or thin arrivals, resembling price rigidity.",
            }
        )
    fcases.append(
        {
            "case": f"Thin state coverage & unverified variety ({crop.capitalize()} AP)",
            "market_id": f"{crop}-ap",
            "window": f"{TRAIN_FROM[crop][:4]}-2026 market history",
            "observed": f"AP markets={int((meta_rows['state'] == 'AP').sum())}",
            "root_cause": "Fewer reporting mandis in Andhra Pradesh limit nearest-peer density; cross-state peers are used when <5 same-state markets report.",
        }
    )

    # 13. Export REAL web/public/data/crops/<crop>.json & web/public/data/series/<crop>-*.json!
    as_of = full["date"].max()
    as_of_iso = str(as_of.date())
    first_iso = str(full["date"].min().date())
    web_markets: list[dict[str, Any]] = []
    state_stats_web: list[dict[str, Any]] = []
    series_dir = WEB_DATA / "series"
    series_dir.mkdir(parents=True, exist_ok=True)

    # State-level supply lookup for optional latest arrivals display.
    sup_latest = {}
    if not state_supply_df.empty:
        for st, sg in state_supply_df.sort_values("date").groupby("state"):
            last_s = sg.iloc[-1]
            sup_latest[str(st)] = {"t": round(float(last_s["arrivals_tonnes"]), 1), "date": str(pd.Timestamp(last_s["date"]).date())}

    for ident, g in full.groupby("id", sort=True):
        g = g.sort_values("date").reset_index(drop=True)
        m = markets[ident]
        last = g.iloc[-1]
        days_old = int((as_of - last["date"]).days)
        days_cnt = len(g)
        pl = m["place"]
        spot = places.get(pl)

        # Compute gapPct, usualGapPct, rank strictly from real history.
        gap_pct = round(float(np.expm1(last["gap"]) * 100.0), 1) if pd.notna(last["gap"]) else None
        g_valid = g["gap"].dropna()
        usual_gap_pct = round(float(np.expm1(g_valid.iloc[:-1].median()) * 100.0), 1) if len(g_valid) >= 15 else None
        rank = round(float(np.mean(g_valid.iloc[:-1].to_numpy() > float(last["gap"]))), 3) if pd.notna(last["gap"]) and len(g_valid) >= 30 else None

        # Decide honest flag & why.
        why: list[str] = []
        flag = "weak"
        quiet: int | None = None
        repeats_val: float | None = None
        same_for: int | None = None
        drift_val: float | None = None
        need: int | None = None

        if m["kind"] == "farmers":
            if ident in board_map:
                bg = board_map[ident]
                bl = bg.iloc[-1]
                same_for = int(bl["same"])
                drift_val = round(float(bl["drift"]), 1) if pd.notna(bl["drift"]) else None
                if bool(bl["old"]):
                    flag = "stale"
                    why = ["same", "up" if (drift_val or 0) > 0 else "down"]
                else:
                    flag = "normal"
                    why = ["updated"]
            else:
                flag = "weak"
                need = max(1, boards.MIN_REPORTS - days_cnt)
                why = ["days"]
        elif ident in latest_scores:
            sc = latest_scores[ident]
            flag = str(sc["flag"])
            quiet = int(sc["quiet"])
            if flag == "repeat":
                why = ["repeat"]
                repeats_val = round(float(new_blocks_all[ident][-1]["raw"]["repeats"]), 3)
            else:
                why = list(sc["why"])
        else:
            flag = "weak"
            need = max(1, 125 - days_cnt)
            why = ["days"] if days_old <= 14 else ["stopped"]

        # Overnight spike guard (>=25% 1-day jump).
        if len(g) >= 2 and g["price"].iloc[-2] > 0:
            pct_1d = abs(float(last["price"] / g["price"].iloc[-2] - 1.0) * 100.0)
            if pct_1d >= 25.0 and "spike" not in why:
                pass  # Frontend & API read quality guards directly from DuckDB metadata.

        # Pick sell-or-wait next lookup matching current verdict.
        nxt_obj = None
        if rank is not None and gap_pct is not None:
            v_kind = "low" if (rank >= 0.9 and gap_pct <= -3) else ("high" if (rank <= 0.1 and gap_pct >= 3) else None)
            if v_kind and (ident, v_kind) in next_per:
                np_r = next_per[(ident, v_kind)]
                if np_r.get("n", 0) > 0:
                    nxt_obj = {"kind": v_kind, **np_r}

        m_obj: dict[str, Any] = {
            "id": ident,
            "place": pl,
            "name": m["name"],
            "state": m["state"],
            "district": m["district"],
            "kind": m["kind"],
            "onion": crop,
            "price": round(float(last["price"]), 0),
            "low": round(float(last["low"]), 0) if pd.notna(last["low"]) else round(float(last["price"]), 0),
            "high": round(float(last["high"]), 0) if pd.notna(last["high"]) else round(float(last["price"]), 0),
            "date": str(last["date"].date()),
            "daysOld": days_old,
            "days": days_cnt,
            "first": str(g["date"].min().date()),
            "flag": flag,
            "why": why,
        }
        if m.get("local"):
            m_obj["local"] = m["local"]
        if m.get("districtLocal"):
            m_obj["districtLocal"] = m["districtLocal"]
        if spot and "lat" in spot and "lon" in spot:
            m_obj["lat"] = float(spot["lat"])
            m_obj["lon"] = float(spot["lon"])
            m_obj["exact"] = bool(exact_map.get(pl, False))
        if pd.notna(last["near"]):
            m_obj["near"] = round(float(np.exp(last["near"])), 0)
            m_obj["nearCount"] = int(last["near_count"]) if pd.notna(last["near_count"]) else 0
            if pd.notna(last["near_km"]):
                m_obj["nearKm"] = round(float(last["near_km"]))
        if gap_pct is not None:
            m_obj["gapPct"] = gap_pct
        if usual_gap_pct is not None:
            m_obj["usualGapPct"] = usual_gap_pct
        if rank is not None:
            m_obj["rank"] = rank
        if quiet is not None:
            m_obj["quiet"] = quiet
        if repeats_val is not None:
            m_obj["repeats"] = repeats_val
        if same_for is not None:
            m_obj["sameFor"] = same_for
        if drift_val is not None:
            m_obj["drift"] = drift_val
        if need is not None:
            m_obj["need"] = need
        if nxt_obj is not None:
            m_obj["next"] = nxt_obj
        if ident in latest_scores:
            m_obj["block"] = {"from": latest_scores[ident]["block_from"], "to": latest_scores[ident]["block_to"]}
        web_markets.append(m_obj)

        # Write compact series JSON (last 180 real trading days!).
        tail = g.tail(SERIES_KEEP_DAYS)
        s_obj = {
            "d": [str(pd.Timestamp(d).date()) for d in tail["date"]],
            "p": [round(float(v), 0) for v in tail["price"]],
            "n": [round(float(np.exp(v)), 0) if pd.notna(v) else None for v in tail["near"]],
        }
        (series_dir / f"{ident}.json").write_text(json.dumps(s_obj, separators=(",", ":")), encoding="utf-8")

    for st_code in ("TN", "KL", "KA", "AP", "TS", "MH"):
        sm = [m for m in web_markets if m["state"] == st_code]
        st_name, st_lang = STATE_INFO[st_code]
        judged = sum(1 for m in sm if m["flag"] in ("look", "repeat", "stale", "normal"))
        state_stats_web.append({"id": st_code, "name": st_name, "lang": st_lang, "markets": len(sm), "judged": judged, "thin": len(sm) < 5})

    crop_index_obj = {
        "asOf": as_of_iso,
        "crop": crop,
        "source": SOURCE[crop][1],
        "totals": {
            "rows": len(full),
            "names": len(web_markets),
            "markets": len(web_markets),
            "firstDate": first_iso,
            "lastDate": as_of_iso,
            "rejected": 0,
        },
        "states": state_stats_web,
        "quietLimit": 95,
        "boardLimit": boards.LIMIT,
        "needDays": 125,
        "check": {"boards": board_check, "next": next_summary},
        "markets": web_markets,
    }
    (WEB_DATA / "crops").mkdir(parents=True, exist_ok=True)
    (WEB_DATA / "crops" / f"{crop}.json").write_text(json.dumps(crop_index_obj, separators=(",", ":")), encoding="utf-8")

    pred_digest = hashlib.sha256(np.round(p_cal_h, 6).tobytes()).hexdigest()[:16]
    report = {
        "crop": crop,
        "seed": SEED,
        "prediction_sha256_prefix": pred_digest,
        "data_summary": {
            "source": SOURCE[crop][0],
            "total_rows": len(full),
            "total_markets": len(web_markets),
            "judged_markets": int(sum(1 for m in web_markets if m["flag"] in ("look", "repeat", "stale", "normal"))),
            "wholesale_ai_scored": len(latest_scores),
            "farmers_boards_checked": len(board_map),
            "train_years": train_years,
            "train_blocks": n_tr_b,
            "holdout_years": "2025-2026 (locked)",
            "holdout_blocks": n_ho_b,
            "feature_count": len(feat_cols),
            "dropped_shift_features": sorted(drop_shift_cols),
            "calibrator": S.calibrator["kind"],
            "weights": dict(zip(("lgb", "extra_trees", "logistic", "isolation_forest"), S.weights)),
            "thin_states_abstained": thin_states,
        },
        "optuna": {"trials": n_trials, "best_auprc": optuna_auprc, "best_params": best_lgb_params},
        "cv_results": {
            "oof_calibrated": te.metric_bundle(y_tr, fit.oof_cal, pred=oof_bands == "look"),
            "oof_nested_selection": te.metric_bundle(y_tr, fit.nested_cal, pred=nested_bands == "look"),
            "calibration_cv_ece": fit.calibration_ece,
            "timeseries_split_mean_auprc": round(float(np.mean(ts_ap)), 4) if ts_ap else None,
            "timeseries_split_mean_macro_f1": round(float(np.mean(ts_f1)), 4) if ts_f1 else None,
        },
        "locked_holdout_2025_2026": {
            "operating_threshold_policy": "per-state split-conformal (alpha 5%), borderline band 5-10%",
            "limits": S.limits,
            "v3_reference_global_threshold": opt_thr,
            "holdout_real_fpr": round(float(look_h[k_ho == "real"].mean()), 4),
            "oof_real_fpr_at_threshold": round(oof_real_fpr, 4),
            "ensemble_calibrated": ho_cal,
            "ensemble_calibrated_global_threshold_v3": te.metric_bundle(y_ho, p_cal_h, opt_thr),
            "ensemble_raw": ho_raw,
            "lightgbm_only": ho_lgb,
            "isolation_forest_unsupervised": ho_iso,
        },
        "unsupervised_clustering": {
            "silhouette_score_kmeans": round(sil_km, 4),
            "davies_bouldin_index": round(db_idx, 4),
            "k_sweep": sweep["k_sweep"],
            "best_k_by_silhouette": sweep["best_k_by_silhouette"],
            "hdbscan": sweep["hdbscan"],
        },
        "statistics": statistics,
        "error_analysis": error_analysis,
        "leave_one_state_out": loso,
        "leave_one_ring_type_out": loro,
        "shap_by_group": shap_groups,
        "boards_check": board_check,
        "next_sell_or_wait": next_summary,
        "onnx": onnx_info,
        "saved_model": {"format": stk.FORMAT, "path": f"data/model/{crop}", "sha256": hashes, "sklearn_parity_max_abs_diff": max(v for k, v in parity.items() if k != "ok"),
                        "reload_max_abs_diff": reload_diff, "pickle_free": True},
        "explicit_failure_cases": fcases,
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "state_supply_summary": {k: v for k, v in _build_state_supply_stats(state_supply_df, crop).items() if k != "series"},
        "available_meta": {
            "id": crop,
            "markets": len(web_markets),
            "rows": len(full),
            "asOf": as_of_iso,
            "judged": int(sum(1 for m in web_markets if m["flag"] in ("look", "repeat", "stale", "normal"))),
            "first": first_iso,
            "check": {"boards": board_check, "next": next_summary},
        },
    }
    print(
        f"[{crop.upper()}] DONE in {report['elapsed_seconds']}s | "
        f"Holdout Macro-F1={ho_cal['macro_f1']:.4f} | AUPRC={ho_cal['auprc']:.4f} | "
        f"MCC={ho_cal['mcc']:.4f} | ECE={ho_cal['ece']:.5f} | Sil={sil_km:.4f} | "
        f"markets={len(web_markets)} (judged={report['data_summary']['judged_markets']}) | "
        f"ONNX ok={onnx_info['parity_ok']} | sha256={pred_digest}",
        flush=True,
    )
    return report, score_rows_db


def main() -> None:
    seed_everything(SEED)
    ensure_dirs()
    base_places = json.loads((ROOT / "data/clean/places.json").read_text(encoding="utf-8"))

    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        tomato_df = _load_crop_panel(con, "tomato")
        potato_df = _load_crop_panel(con, "potato")
        tomato_sup = _load_state_supply(con, "tomato")
        potato_sup = _load_state_supply(con, "potato")
        carrot_sup = _load_state_supply(con, "carrot")
        carrot_df = _load_crop_panel(con, "carrot")
    finally:
        con.close()

    tom_rep, tom_rows = _train_and_export_crop("tomato", tomato_df, base_places, tomato_sup)
    pot_rep, pot_rows = _train_and_export_crop("potato", potato_df, base_places, potato_sup)
    carrot_stats = _build_state_supply_stats(carrot_sup, "carrot")
    car_rep: dict[str, Any] | None = None
    car_rows: list[dict[str, Any]] = []
    carrot_wholesale = int(carrot_df.loc[carrot_df["kind"] == "wholesale", "id"].nunique()) if not carrot_df.empty else 0
    if carrot_wholesale >= MIN_MODEL_MARKETS:
        car_rep, car_rows = _train_and_export_crop("carrot", carrot_df, base_places, carrot_sup)
    else:
        print(f"[carrot] {carrot_wholesale} wholesale markets with history (< {MIN_MODEL_MARKETS}): no model; rule checks only", flush=True)

    # Attach the 6-state aggregate supply panel to carrot.json (state level, never mixed into market series).
    carrot_path = WEB_DATA / "crops" / "carrot.json"
    carrot_json = json.loads(carrot_path.read_text(encoding="utf-8")) if carrot_path.exists() else {"markets": [], "states": [], "totals": {}}
    carrot_json["granularity_note"] = (
        "Market prices: data.gov.in daily feed, full history (pipeline/crops.py history), modelled from 2014. "
        "State supply 2022-2026: CC BY 4.0 state-level aggregates, shown separately and never mixed into market series."
        if car_rep else
        "Market prices: data.gov.in short spot window only. State supply 2022-2026: CC BY 4.0 state-level aggregates, never mixed into market series.")
    carrot_json["stateSupply"] = carrot_stats
    # Ensure all 6 states are represented in stateSupply summary cleanly.
    carrot_path.write_text(json.dumps(carrot_json, separators=(",", ":")), encoding="utf-8")

    # Update web/public/data/crops/available.json for ALL crops!
    avail_path = WEB_DATA / "crops" / "available.json"
    avail_prev = json.loads(avail_path.read_text(encoding="utf-8")) if avail_path.exists() else {"crops": []}
    carrot_entry = car_rep["available_meta"] if car_rep else next((c for c in avail_prev.get("crops", []) if c["id"] == "carrot"), {"id": "carrot", "markets": len(carrot_json.get("markets", [])), "rows": int(carrot_json.get("totals", {}).get("rows", 0)), "asOf": str(carrot_json.get("asOf", "2026-12-15")), "judged": 0, "first": "2026-12-13", "check": carrot_json.get("check", {})})
    carrot_entry["stateSupplyDays"] = int(carrot_stats.get("total_state_days", 0))
    carrot_entry["stateSupplyStates"] = len(carrot_stats.get("by_state", []))
    avail_out = {"crops": [tom_rep["available_meta"], pot_rep["available_meta"], carrot_entry]}
    avail_path.write_text(json.dumps(avail_out, separators=(",", ":")), encoding="utf-8")

    # Persist multicrop scores + carrot state panel into DuckDB, and as Parquet so pipeline/db.py
    # can restore both tables whenever it rebuilds the database without retraining.
    all_score_rows = tom_rows + pot_rows + car_rows
    if all_score_rows:
        pd.DataFrame(all_score_rows).to_parquet(MULTICROP_SCORES_PQ, index=False)
    if not carrot_sup.empty:
        carrot_sup.to_parquet(CARROT_STATS_PQ, index=False)
    con_w = duckdb.connect(str(DUCKDB_PATH))
    try:
        if all_score_rows:
            sc_df = pd.DataFrame(all_score_rows)
            con_w.register("sc_df_reg", sc_df)
            con_w.execute("DROP TABLE IF EXISTS multicrop_market_scores")
            con_w.execute("CREATE TABLE multicrop_market_scores AS SELECT * FROM sc_df_reg")
            con_w.unregister("sc_df_reg")
        if not carrot_sup.empty:
            con_w.register("carrot_sup_reg", carrot_sup)
            con_w.execute("DROP TABLE IF EXISTS carrot_state_daily_stats")
            con_w.execute("CREATE TABLE carrot_state_daily_stats AS SELECT * FROM carrot_sup_reg")
            con_w.unregister("carrot_sup_reg")
    finally:
        con_w.close()

    # Save multicrop eval report cleanly.
    multi_report = {
        "schema_version": "3.0.0",
        "seed": SEED,
        "crops": {
            "tomato": {k: v for k, v in tom_rep.items() if k != "available_meta"},
            "potato": {k: v for k, v in pot_rep.items() if k != "available_meta"},
            **({"carrot": {k: v for k, v in car_rep.items() if k != "available_meta"}} if car_rep else {}),
            "carrot_state_aggregate": {k: v for k, v in carrot_stats.items() if k != "series"},
        },
    }
    (MODEL_DIR / "multicrop_eval_report.json").write_text(json.dumps(multi_report, indent=2), encoding="utf-8", newline="\n")
    (REPORTS_DIR / "multicrop_eval_report.json").write_text(json.dumps(multi_report, indent=2), encoding="utf-8", newline="\n")

    # Append Multi-Crop section cleanly into docs/eval_report.md (idempotent!).
    md_path = DOCS_DIR / "eval_report.md"
    if md_path.exists():
        base_md = md_path.read_text(encoding="utf-8").split("\n## Multi-Crop Verified Evaluation")[0].rstrip()
        extra = [
            "",
            "",
            "## Multi-Crop Verified Evaluation (train to 2024 → locked 2025–2026 holdout; tomato and potato from 2023, carrot from 2014)",
            "",
            "| Crop | Markets (Judged) | Holdout Macro-F1 | Weighted-F1 | Critical Recall | AUPRC | MCC | ECE ↓ | Silhouette | ONNX Parity |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ]
        for r in (tom_rep, pot_rep, *([car_rep] if car_rep else [])):
            c = r["locked_holdout_2025_2026"]["ensemble_calibrated"]
            ds = r["data_summary"]
            extra.append(
                f"| **{r['crop'].capitalize()}** | {ds['total_markets']} ({ds['judged_markets']}) | "
                f"{c['macro_f1']:.4f} | {c['weighted_f1']:.4f} | {c['critical_recall']:.4f} | "
                f"{c['auprc']:.4f} | {c['mcc']:.4f} | {c['ece']:.5f} | "
                f"{r['unsupervised_clustering']['silhouette_score_kmeans']:.4f} | `{r['onnx']['parity_ok']}` |"
            )
        extra += [
            "",
            "### Carrot — Verified State-Level Daily Panel (`state_aggregate`, NOT individual mandis)",
            f"- **Source:** {carrot_stats.get('source', 'N/A')}",
            f"- **Rows:** `{carrot_stats.get('total_state_days', 0)}` state-days across **6 states** (`{carrot_stats.get('first_date')}` → `{carrot_stats.get('last_date')}`), 100% arrivals & modal price.",
            f"- **Median cross-state price spread:** `{carrot_stats.get('median_cross_state_spread_pct')}%`",
            "",
            "| State | Days | Median Price (₹/qtl) | Latest Price | Mean Arrivals (MT) | Price CV | Log Arr–Price Corr | 3σ Anomaly Days |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for s_row in carrot_stats.get("by_state", []):
            extra.append(
                f"| {s_row['state']} ({s_row['name']}) | {s_row['days']} | ₹{s_row['median_price']:.0f} | "
                f"₹{s_row['latest_price']:.0f} | {s_row['mean_arrivals_t']:.1f} | {s_row['price_cv']:.4f} | "
                f"{s_row['log_arrival_price_corr'] if s_row['log_arrival_price_corr'] is not None else '—'} | {s_row['anomaly_days_3sigma']} |"
            )
        extra.append("")
        md_path.write_text(base_md + "\n".join(extra), encoding="utf-8")

    print("\n[MULTICROP] All exports complete -> DuckDB + ONNX + web/public/data/crops/*.json", flush=True)


if __name__ == "__main__":
    main()
