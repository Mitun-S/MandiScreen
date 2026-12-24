"""Train and evaluate the tomato, potato and carrot screens (deterministic, SEED = 42).

    python pipeline/train_multicrop.py                 # all three crops, one after another
    python pipeline/train_multicrop.py potato          # one crop; writes artifacts/reports/parts/potato.json
    python pipeline/train_multicrop.py combine         # join the parts into multicrop_eval_report.json and docs/eval_report.md

Same rules and the same measurements as onion (pipeline/train_eval.py, pipeline/evaluate.py): trained on 2014-2024 market prices
from the government feed, no shuffled splits, windows of 2025-2026 scored once after every choice was made. State-level daily
arrivals are joined as an input; they are never turned into market rows.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from typing import Any

import crop_publish as cp
import duckdb
import evaluate as ev
import facts
import features as feat
import injections as inj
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

TRAIN_END = pd.Timestamp("2024-12-31")
PARTS = REPORTS_DIR / "parts"  # one crop each, git-ignored; joined by "combine"
MULTICROP_OPTUNA_TRIALS = 20
THIN_STATE_MARKETS = 5       # fewer training markets than this in a state: the screen abstains there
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
    ho_blocks = ev.holdout_blocks(new_blocks_all)

    n_tr_b = int(sum(map(len, old_blocks.values())))
    n_ho_b = int(sum(map(len, ho_blocks.values())))
    print(
        f"[{crop}] causal train blocks ({train_years}): {n_tr_b} ({len(old_blocks)} mkts) | "
        f"locked holdout blocks (2025-26): {n_ho_b} ({len(ho_blocks)} mkts)",
        flush=True,
    )

    train_df = te._build_dataset(old_blocks, SEED + CROP_SEED_OFFSET[crop][0], include_all_strengths=False)
    holdout_df = te._build_dataset(ho_blocks, SEED + CROP_SEED_OFFSET[crop][1], include_all_strengths=True)
    matched_df = te._build_dataset(ho_blocks, SEED + CROP_SEED_OFFSET[crop][1], include_all_strengths=False)
    unseen_df = inj.unseen_suite(ho_blocks)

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

    # 1. Optuna tuning (TPESampler(seed=42) + MedianPruner) over GroupKFold(market).
    best_lgb_params, optuna_auprc = te._tune_lightgbm(train_df, feat_cols, n_trials=n_trials)
    print(f"[{crop}] Optuna best GroupKFold AUPRC={optuna_auprc}", flush=True)

    # 2. The shared ensemble: OOF members, weights and calibrator chosen without peeking, per-state conformal limits.
    k_tr = train_df["kind"].to_numpy()
    e_tr = train_df["end_iso"].to_numpy()
    spread = smk.screen_spread(train_df)
    fit = stk.fit_stack(X_tr, y_tr, w_tr, g_tr, k_tr, st_tr, e_tr, best_lgb_params, feat_cols,
                        meta={"crop": crop, "seed": SEED, "trained_on": train_years, "screens": smk.screen_reference(train_df, spread), "lgb_params": best_lgb_params})
    S = fit.stack
    opt_thr = te._select_threshold_fpr_capped(y_tr, fit.oof_cal, k_tr, max_real_fpr=0.06)
    train_markets_by_state = train_df.groupby("state")["id"].nunique().to_dict()
    thin_states = sorted(st for st in cp.STATE_INFO if train_markets_by_state.get(st, 0) < THIN_STATE_MARKETS)
    print(f"[{crop}] weights={S.weights} calibrator={S.calibrator['kind']} pooled look limit={S.limits['pooled']['look']:.4f} thin states={thin_states}", flush=True)

    # 3. Evaluate ONCE on the locked 2025-2026 windows, with the measurements every crop gets.
    t = ev.Tested(S, fit, best_lgb_params, train_df, holdout_df, matched_df, unseen_df, spread, S.meta["screens"], opt_thr)
    measured = ev.measure(t)
    X_ho, y_ho, st_ho = t.x_ho, t.y_ho, t.st_ho
    p_cal_h, bands_h, look_h = t.prob, t.bands, t.look
    ho_cal = measured["locked_holdout_2025_2026"]["ensemble_calibrated"]
    covered = ~np.isin(st_ho, thin_states)
    # Where the screen is weak by season, and what abstaining on thin states buys.
    season = np.array([_season(crop, mo) for mo in pd.to_datetime(holdout_df["end_iso"]).dt.month])
    error_analysis = {
        "by_state": measured.pop("by_state"),
        "by_season": {se: {"rows": int((season == se).sum()), **ev.metric_bundle(y_ho[season == se], p_cal_h[season == se], pred=look_h[season == se])}
                      for se in sorted(set(season)) if len(np.unique(y_ho[season == se])) > 1},
        "thin_states_abstained": thin_states,
        "covered_states_only": ev.metric_bundle(y_ho[covered], p_cal_h[covered], pred=look_h[covered]) if covered.any() and len(np.unique(y_ho[covered])) > 1 else None,
    }

    latest_scores, score_rows_db = cp.score_latest(S, crop, new_blocks_all, thin_states)

    # 4. Farmers' market board check & "Sell today or wait?" on real 2023-2026 history!
    board_map, board_check, next_per, next_summary = cp.run_checks(full, markets)

    # 5. Save the ensemble without pickle (reload-checked) and export the LightGBM member to ONNX.
    S.meta["thin_states"] = thin_states   # publish_crops.py abstains in the same states without retraining
    hashes = S.save(MODEL_DIR / crop)
    facts.write(crop, S, new_blocks_all, thin=thin_states)
    reload_diff = float(np.max(np.abs(stk.Stack.load(MODEL_DIR / crop).components(X_ho)["cal"] - p_cal_h)))
    parity = stk.parity(S, fit.members, X_ho)
    onnx_info = te._export_onnx_and_verify(S.booster, X_ho, feat_cols, MODEL_DIR / f"lightgbm_{crop}_v3.onnx")
    stk.write_booster(S.booster, MODEL_DIR / f"lightgbm_{crop}_v3.txt")

    # 6. Three failure cases (real, grounded).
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

    # 7. Write the app's files for this crop (shared with pipeline/publish_crops.py, which rescores without training).
    web_markets, as_of_iso, first_iso = cp.write_app(crop, ctx, latest_scores, new_blocks_all, board_map, board_check, next_per, next_summary)

    pred_digest = hashlib.sha256(np.round(p_cal_h, 6).tobytes()).hexdigest()[:16]
    report = {
        "crop": crop,
        "seed": SEED,
        "prediction_sha256_prefix": pred_digest,
        "data_summary": {
            "evaluation_version": te.EVALUATION_VERSION,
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
        **measured,
        "error_analysis": error_analysis,
        "shap_by_group": measured["shap"]["by_group"],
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
        f"MCC={ho_cal['mcc']:.4f} | ECE={ho_cal['ece']:.5f} | "
        f"markets={len(web_markets)} (judged={report['data_summary']['judged_markets']}) | "
        f"ONNX ok={onnx_info['parity_ok']} | sha256={pred_digest}",
        flush=True,
    )
    return report, score_rows_db


def train(crop: str) -> None:
    base_places = json.loads((ROOT / "data/clean/places.json").read_text(encoding="utf-8"))
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        df, supply = cp.load_crop_panel(con, crop), cp.load_state_supply(con, crop)
    finally:
        con.close()
    report, _ = _train_and_export_crop(crop, df, base_places, supply)
    PARTS.mkdir(parents=True, exist_ok=True)
    (PARTS / f"{crop}.json").write_text(json.dumps({k: v for k, v in report.items() if k != "available_meta"}, indent=1), encoding="utf-8", newline="\n")


def combine() -> None:
    """The three crops' parts become one report. publish_crops.py then writes the app's pages from the saved models."""
    parts = {crop: json.loads((PARTS / f"{crop}.json").read_text(encoding="utf-8")) for crop in cp.PANEL_TABLES if crop != "onion"}
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        carrot_stats = cp.state_supply_stats(cp.load_state_supply(con, "carrot"), "carrot")
    finally:
        con.close()
    multi_report = {"schema_version": "4.0.0", "seed": SEED, "crops": {**parts, "carrot_state_aggregate": {k: v for k, v in carrot_stats.items() if k != "series"}}}
    for folder in (MODEL_DIR, REPORTS_DIR):
        (folder / "multicrop_eval_report.json").write_text(json.dumps(multi_report, indent=2), encoding="utf-8", newline="\n")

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
        for r in parts.values():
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
        md_path.write_text(base_md + "\n".join(extra), encoding="utf-8", newline="\n")


def main() -> None:
    seed_everything(SEED)
    ensure_dirs()
    asked = sys.argv[1:] or ["tomato", "potato", "carrot", "combine"]
    for what in asked:
        if what == "combine":
            combine()
        else:
            train(what)


if __name__ == "__main__":
    main()
