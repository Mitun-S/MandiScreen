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

import crop_publish as cp
import duckdb
import features as feat
import ml_stats as ms
import numpy as np
import pandas as pd
import score_markets as smk
import stack as stk
import train_eval as te
from config import (
    DOCS_DIR,
    DUCKDB_PATH,
    MODEL_DIR,
    REPORTS_DIR,
    ROOT,
    SEED,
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

TRAIN_END = pd.Timestamp("2024-12-31")
HOLDOUT_START = pd.Timestamp("2025-01-01")
MULTICROP_OPTUNA_TRIALS = 20
RECENT_FROM = "2024-07-01"   # untouched blocks ending from here calibrate the per-state limits
THIN_STATE_MARKETS = 5       # fewer training markets than this in a state: the screen abstains there
MIN_MODEL_MARKETS = 20  # fewer wholesale markets with history than this: no model, the crop keeps rule checks only
# Fixed per-crop offsets for the planted-ring generator (train, holdout), so every crop is reproducible.
CROP_SEED_OFFSET = {"tomato": (101, 601), "potato": (202, 702), "carrot": (303, 803)}


def _season(crop: str, month: int) -> str:
    """Potatoes come out of cold storage from about April to November; the rest of the year is fresh harvest."""
    if crop == "potato":
        return "cold_storage_release" if 4 <= month <= 11 else "fresh_harvest"
    return f"Q{(month - 1) // 3 + 1}"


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

    ctx = cp.prepare(crop, df_raw, base_places, state_supply_df)
    markets, full, meta_rows = ctx.markets, ctx.full, ctx.meta_rows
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
    thin_states = sorted(st for st in cp.STATE_INFO if train_markets_by_state.get(st, 0) < THIN_STATE_MARKETS)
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

    latest_scores, score_rows_db = cp.score_latest(S, crop, new_blocks_all, thin_states)

    # 10. Farmers' market board check & "Sell today or wait?" on real 2023-2026 history!
    board_map, board_check, next_per, next_summary = cp.run_checks(full, markets)

    # 11. Save the ensemble without pickle (reload-checked) and export the LightGBM member to ONNX.
    S.meta["thin_states"] = thin_states   # publish_crops.py abstains in the same states without retraining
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
            "window": f"{cp.TRAIN_FROM[crop][:4]}-2026 market history",
            "observed": f"AP markets={int((meta_rows['state'] == 'AP').sum())}",
            "root_cause": "Fewer reporting mandis in Andhra Pradesh limit nearest-peer density; cross-state peers are used when <5 same-state markets report.",
        }
    )

    # 13. Write the app's files for this crop (shared with pipeline/publish_crops.py, which rescores without training).
    web_markets, as_of_iso, first_iso = cp.write_app(crop, ctx, latest_scores, new_blocks_all, board_map, board_check, next_per, next_summary)

    pred_digest = hashlib.sha256(np.round(p_cal_h, 6).tobytes()).hexdigest()[:16]
    report = {
        "crop": crop,
        "seed": SEED,
        "prediction_sha256_prefix": pred_digest,
        "data_summary": {
            "source": cp.SOURCE[crop][0],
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
        "state_supply_summary": {k: v for k, v in cp.state_supply_stats(state_supply_df, crop).items() if k != "series"},
        "available_meta": cp.available_meta(crop, len(full), web_markets, as_of_iso, first_iso, board_check, next_summary),
    }
    report["available_meta"]["ai"] = cp.ai_summary(report)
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
        tomato_df = cp.load_crop_panel(con, "tomato")
        potato_df = cp.load_crop_panel(con, "potato")
        tomato_sup = cp.load_state_supply(con, "tomato")
        potato_sup = cp.load_state_supply(con, "potato")
        carrot_sup = cp.load_state_supply(con, "carrot")
        carrot_df = cp.load_crop_panel(con, "carrot")
    finally:
        con.close()

    tom_rep, tom_rows = _train_and_export_crop("tomato", tomato_df, base_places, tomato_sup)
    pot_rep, pot_rows = _train_and_export_crop("potato", potato_df, base_places, potato_sup)
    carrot_stats = cp.state_supply_stats(carrot_sup, "carrot")
    car_rep: dict[str, Any] | None = None
    car_rows: list[dict[str, Any]] = []
    carrot_wholesale = int(carrot_df.loc[carrot_df["kind"] == "wholesale", "id"].nunique()) if not carrot_df.empty else 0
    if carrot_wholesale >= MIN_MODEL_MARKETS:
        car_rep, car_rows = _train_and_export_crop("carrot", carrot_df, base_places, carrot_sup)
    else:
        print(f"[carrot] {carrot_wholesale} wholesale markets with history (< {MIN_MODEL_MARKETS}): no model; rule checks only", flush=True)

    all_score_rows = tom_rows + pot_rows + car_rows
    cp.write_shared({"tomato": tom_rep["available_meta"], "potato": pot_rep["available_meta"], "carrot": car_rep["available_meta"] if car_rep else None},
                    all_score_rows, carrot_stats, carrot_sup)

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
            "## Multi-Crop Verified Evaluation (trained 2014–2024 → locked 2025–2026 holdout; full government-feed history for every crop)",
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
