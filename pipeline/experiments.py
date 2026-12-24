"""Try ideas on 2014-2024 prices only, before any retraining. The 2025-2026 test prices are never read here.

    python pipeline/experiments.py fit potato out/     # out-of-fold scores of every variant (heavy: run it on GitHub, train.yml)
    python pipeline/experiments.py judge out/          # compare the variants (seconds), writes artifacts/reports/experiments.json

Questions, each answered by the same walk-forward test: limits are set on untouched windows that ended before a year began, then
used on that year (2019 to 2024), as they would have been at the time.
  1. inputs   do storage-season inputs help potatoes, and do the state's arrivals help any crop?
  2. window   how far back should the untouched windows go that set a state's limit?
  3. rule     does a rule beside the AI, "the gap to nearby markets stopped moving", catch shapes the AI never saw, and at what
              cost in untouched prices flagged? Shapes are left out of training one at a time.
  4. share    the 5% of untouched windows that may be flagged is one budget: how much of it should the rule get?

The choice (one setting for all four crops, so it cannot be fitted to one of them): untouched windows flagged under 6% in every
state of every crop, Macro-F1 at most 0.01 below the AI alone, and then the highest catch of shapes left out of training.
Carrot was the pilot: the 0.01 (first 0.005) and the list of shares were fixed after seeing carrot and before the other crops.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import crop_publish as cp
import duckdb
import features as feat
import injections as inj
import numpy as np
import pandas as pd
import runs
import stack as stk
from config import DUCKDB_PATH, MODEL_DIR, REPORTS_DIR, ROOT, SEED, seed_everything
from sklearn.metrics import average_precision_score, f1_score
from sklearn.model_selection import GroupKFold

LAST_DAY = pd.Timestamp("2024-12-31")
CROPS = ("onion", "tomato", "potato", "carrot")
SEEDS = {"onion": SEED, "tomato": SEED + 101, "potato": SEED + 202, "carrot": SEED + 303}  # the planted rings train_*.py uses
YEARS = range(2019, 2025)
WINDOWS = {"6 months": 6, "12 months": 12, "24 months": 24, "36 months": 36, "all": 600}
MOST_REAL = 0.06   # no state may have more than this share of its untouched windows flagged
STATE_WINDOWS = 100  # fewer untouched test windows than this: the state's own rate is too uncertain to judge
RULE_ALPHA = 0.02
SHARES = {"ai 5": (0.05, 0.0), "ai 4.5 + rule 0.5": (0.045, 0.005), "ai 4 + rule 1": (0.04, 0.01), "ai 3.5 + rule 1.5": (0.035, 0.015), "ai 3 + rule 2": (0.03, 0.02), "ai 4.5 + rule 1": (0.045, 0.01), "ai 5 + rule 0.5": (0.05, 0.005), "ai 5 + rule 1": (0.05, 0.01), "ai 5 + rule 2": (0.05, 0.02)}
MOST_F1_LOST = 0.01


def storage(end_iso: pd.Series) -> pd.DataFrame:
    """Potatoes come out of cold storage from about April to November."""
    month = pd.to_datetime(end_iso).dt.month
    inside = month.between(4, 11)
    return pd.DataFrame({"storage_season": inside.astype(float), "storage_months": np.where(inside, month - 3, 0).astype(float)}, index=end_iso.index)


def training_blocks(crop: str) -> dict[str, list[dict[str, Any]]]:
    places = json.loads((ROOT / "data/clean/places.json").read_text(encoding="utf-8"))
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        if crop == "onion":
            df = con.execute("SELECT * FROM onion_history ORDER BY id, date").df()
        else:
            df, supply = cp.load_crop_panel(con, crop), cp.load_state_supply(con, crop)
    finally:
        con.close()
    df = df[df["date"] <= LAST_DAY]
    if crop == "onion":
        markets = json.loads((ROOT / "data/history/onion_training_markets.json").read_text(encoding="utf-8"))
        rain = json.loads((ROOT / "data/clean/rain.json").read_text(encoding="utf-8"))
        blocks = feat.make_causal_blocks(df, markets, rain_map=rain, places=places)
    else:
        ctx = cp.prepare(crop, df, places, supply[supply["date"] <= LAST_DAY])
        blocks = feat.make_causal_blocks(ctx.full, ctx.markets)
    assert max(b["end_iso"] for bs in blocks.values() for b in bs) <= "2024-12-31"
    return blocks


def variants(crop: str, cols: list[str]) -> dict[str, tuple[list[str], str | None]]:
    """name -> (inputs, ring left out of training)"""
    out: dict[str, tuple[list[str], str | None]] = {"base": (cols, None)} | {f"without_{r}": (cols, r) for r in inj.RINGS}
    out["no_arrivals"] = ([c for c in cols if c != "arrivals_z"], None)
    if crop == "potato":
        out["storage"] = ([*cols, "storage_season", "storage_months"], None)
        out["storage_no_arrivals"] = ([c for c in cols if c != "arrivals_z"] + ["storage_season", "storage_months"], None)
    return out


def _one(df: pd.DataFrame, cols: list[str], left_out: str | None, tr: np.ndarray, va: np.ndarray, params: dict[str, Any]) -> dict[str, np.ndarray]:
    part = df.iloc[tr]
    if left_out:
        part = part[part["kind"] != left_out]
    x = part[cols].to_numpy(dtype=np.float64)
    m = stk.fit_members(x, part["y"].to_numpy(dtype=int), part["w"].to_numpy(dtype=np.float64), params, cols)
    return m.predict(df.iloc[va][cols].to_numpy(dtype=np.float64), cols)


def fit(crop: str, out: Path, jobs: int = 4) -> None:
    from joblib import Parallel, delayed

    seed_everything(SEED)
    df = inj.build_dataset(training_blocks(crop), SEEDS[crop])
    df = pd.concat([df, storage(df["end_iso"])], axis=1)
    drop = {"arrivals_missing", "rain_missing"} | ({"policy_regime"} if crop != "onion" else set()) | {c for c in feat.FEATURE_NAMES if df[c].std() < 1e-8}
    cols = [c for c in feat.FEATURE_NAMES if c not in drop]
    params = json.loads((MODEL_DIR / crop / "stack.json").read_text(encoding="utf-8"))["meta"]["lgb_params"]
    folds = list(GroupKFold(n_splits=5).split(df, df["y"], df["id"]))
    todo = [(name, k) for name in variants(crop, cols) for k in range(len(folds))]
    print(f"[{crop}] {len(df):,} rows, {df['id'].nunique()} markets, {len(cols)} inputs, {len(todo)} fits", flush=True)
    done = Parallel(n_jobs=jobs, verbose=5)(delayed(_one)(df, *variants(crop, cols)[name], *folds[k], params) for name, k in todo)
    for (name, k), part in zip(todo, done):
        for member, p in part.items():
            col = f"{name}|{member}"
            if col not in df:
                df[col] = np.nan
            df.iloc[folds[k][1], df.columns.get_loc(col)] = p
    out.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out / f"{crop}.parquet", index=False, compression="zstd")


# -- Judging -----------------------------------------------------------------
def score(df: pd.DataFrame, name: str) -> np.ndarray:
    """The ensemble's blended score. Weights are chosen without the rows of a ring the variant never saw."""
    parts = {m: df[f"{name}|{m}"].to_numpy() for m in ("lgb", "et", "lr", "iso")}
    seen = (df["kind"] != name.removeprefix("without_")).to_numpy()
    return stk.blend(parts, stk.choose_weights({m: p[seen] for m, p in parts.items()}, df["y"].to_numpy()[seen]))


def walk(df: pd.DataFrame, value: np.ndarray, months: int, alpha: float) -> tuple[np.ndarray, np.ndarray]:
    """(over the limit, year tested or 0): each year judged with limits from untouched windows that ended before it."""
    end, real, state = pd.DatetimeIndex(df["end_iso"].astype("datetime64[ns]")), (df["kind"] == "real").to_numpy(), df["state"].astype("category").cat.codes.to_numpy()
    hit, year = np.zeros(len(df), dtype=bool), np.zeros(len(df), dtype=int)
    for y in YEARS:
        start = pd.Timestamp(f"{y}-01-01")
        ref = real & ((end < start) & (end >= start - pd.DateOffset(months=months)))
        now = np.asarray(end.year == y)
        pooled = stk.conformal_limit(value[ref], alpha)
        for st in np.unique(state[now]):
            own = ref & (state == st)
            here = now & (state == st)
            hit[here] = value[here] >= (stk.conformal_limit(value[own], alpha) if own.sum() >= stk.MIN_STATE_BLOCKS else pooled)
        year[now] = y
    return hit, year


def rates(df: pd.DataFrame, hit: np.ndarray, year: np.ndarray, name: str = "") -> dict[str, Any]:
    t = year > 0
    kind, state, y = df["kind"].to_numpy(), df["state"].to_numpy(), df["y"].to_numpy()
    real = t & (kind == "real")
    by_state = {st: round(float(hit[real & (state == st)].mean()), 4) for st in np.unique(state[real]) if (real & (state == st)).sum() >= STATE_WINDOWS}
    miss = [abs(float(hit[real & (state == st) & (year == yr)].mean()) - stk.ALPHA_LOOK) for st in by_state for yr in YEARS if (real & (state == st) & (year == yr)).sum() >= 20]
    return {"macro_f1": round(float(f1_score(y[t], hit[t], average="macro")), 4), "rings_caught": round(float(hit[t & (y == 1)].mean()), 4),
            "real_flagged": round(float(hit[real].mean()), 4), "real_flagged_by_state": by_state, "mean_miss_of_5pct": round(float(np.mean(miss)), 4) if miss else None,
            "caught": {r: round(float(hit[t & (kind == r)].mean()), 4) for r in inj.RINGS}}


def _low(df: pd.DataFrame, cols: list[str]) -> np.ndarray:
    """High when every one of these is low compared with the crop's untouched windows (share of them that are lower)."""
    real = (df["kind"] == "real").to_numpy()
    out = np.ones(len(df))
    for c in cols:
        ref = np.sort(df.loc[real, c].to_numpy())
        out = np.minimum(out, 1.0 - np.searchsorted(ref, df[c].to_numpy(), side="right") / len(ref))
    return out


RULES = {"gap_steady": ["raw_steady"], "gap_steadier_than_before": ["d_steady"], "both": ["raw_steady", "d_steady"]}


def judge(folder: Path) -> dict[str, Any]:
    report: dict[str, Any] = {"trained_and_tested_on": "2014-2024 only", "tested_years": [min(YEARS), max(YEARS)], "most_real_flagged": MOST_REAL, "crops": {}}
    for crop in CROPS:
        path = folder / f"{crop}.parquet"
        if not path.exists():
            continue
        df = pd.read_parquet(path)
        names = sorted({c.split("|")[0] for c in df.columns if "|" in c})
        scores = {n: score(df, n) for n in names}
        y = df["y"].to_numpy()
        r: dict[str, Any] = {"rows": len(df), "markets": int(df["id"].nunique())}
        r["inputs"] = {n: {"auprc": round(float(average_precision_score(y, scores[n])), 4), **rates(df, *walk(df, scores[n], 12, stk.ALPHA_LOOK))} for n in names if not n.startswith("without_")}
        r["window"] = {w: rates(df, *walk(df, scores["base"], m, stk.ALPHA_LOOK)) for w, m in WINDOWS.items()}
        values = {rule: _low(df, cols) for rule, cols in RULES.items()}
        kinds = df["kind"].to_numpy()
        r["rule"] = {}
        for months in (12, 24):
            for share, (ai, rule_alpha) in SHARES.items():
                base, year = walk(df, scores["base"], months, ai)
                without = {ring: walk(df, scores[f"without_{ring}"], months, ai)[0] for ring in inj.RINGS}
                for rule in RULES if rule_alpha else ("none",):
                    fires = walk(df, values[rule], months, rule_alpha)[0] if rule_alpha else np.zeros(len(df), dtype=bool)
                    both = rates(df, base | fires, year)
                    unseen = {ring: round(float((h | fires)[(year > 0) & (kinds == ring)].mean()), 4) for ring, h in without.items()}
                    r["rule"][f"{share}, {rule}, {months} months"] = {"unseen_ring_caught": unseen, "worst_unseen": min(unseen.values()), "mean_unseen": round(float(np.mean(list(unseen.values()))), 4),
                                                                      **{k: both[k] for k in ("macro_f1", "real_flagged", "real_flagged_by_state", "caught")}}
        report["crops"][crop] = r
    return report | choose(report["crops"])


def choose(crops: dict[str, Any]) -> dict[str, Any]:
    table = []
    for name in next(iter(crops.values()))["rule"]:
        rows = {c: r["rule"][name] for c, r in crops.items()}
        months = name.rsplit(", ", 1)[1]
        lost = max(r["rule"][f"ai 5, none, {months}"]["macro_f1"] - rows[c]["macro_f1"] for c, r in crops.items())
        most = max(max(x["real_flagged_by_state"].values()) for x in rows.values())
        table.append({"setting": name, "most_real_flagged_in_a_state": most, "macro_f1_lost": round(lost, 4), "mean_unseen": round(float(np.mean([x["mean_unseen"] for x in rows.values()])), 4),
                      "worst_unseen": min(x["worst_unseen"] for x in rows.values()), "mean_macro_f1": round(float(np.mean([x["macro_f1"] for x in rows.values()])), 4),
                      "allowed": most < MOST_REAL and lost <= MOST_F1_LOST})
    table.sort(key=lambda t: (-t["allowed"], -t["mean_unseen"]))
    return {"settings": table, "chosen": table[0]["setting"] if table[0]["allowed"] else None}


def main() -> None:
    if sys.argv[1] == "fit":
        fit(sys.argv[2], Path(sys.argv[3]))
    else:
        report = judge(Path(sys.argv[2]))
        (REPORTS_DIR / "experiments.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
        runs.add("experiments", {"chosen": report["chosen"], "settings": report["settings"][:3]})
        print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
