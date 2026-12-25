"""A SIMULATION of federated learning: could states train one screen together without sharing their prices?

    python pipeline/fl_sim.py rows tomato     # the training and test rows of one crop (artifacts/reports/parts/, not in git)
    python pipeline/fl_sim.py run             # train three ways on the rows of all four crops, write artifacts/fl_report.json

Everything runs on one computer. No state department took part, and nothing here is used by the site. The dossier planned
this on prices sent in by users; there are none yet, so it uses the real market prices, split by state, with the same
planted rings and the same test years as the main models. Tamil Nadu has no windows to train on before 2025, so there are
five states, and four for carrot.

  alone      each state trains on its own rows only
  federated  each state trains for a few steps and shares only its weights; the average goes back out (FedAvg)
  together   all rows in one place, which is what federated learning tries to match

All three use the same simple model (logistic regression), the same number of steps, and settings fixed beforehand, never
tuned on the test years. Every state sets its own limit on its own untouched rows, 5% flagged at most, as the site does.
"""
from __future__ import annotations

import json
import sys
from typing import Any

import numpy as np
import pandas as pd
import runs
from config import DUCKDB_PATH, REPORTS_DIR, ROOT, SEED, seed_everything

CROPS = ("onion", "tomato", "potato", "carrot")
STATES = ("AP", "KA", "KL", "MH", "TN", "TS")
ROUNDS, LOCAL_STEPS, RATE, L2 = 60, 5, 0.5, 1e-3
ALPHA = 0.05
OUT = ROOT / "artifacts" / "fl_report.json"
NOTE = ("A simulation on one computer: real market prices split by state, with planted rings. No state took part and the site does not use this model. "
        "Plain logistic regression, so the numbers are lower than the main models'. Mean of the four crops; five states, four for carrot (Tamil Nadu has no training windows).")


def verdict(macro: dict[str, float]) -> str:
    """What the numbers say, written from them so it cannot disagree with them."""
    near = "as well as" if abs(macro["federated"] - macro["together"]) <= 0.01 else "differently from"
    return (f"Sharing only weights did {near} putting all data in one place. " +
            ("Neither beat each state training alone, so there is no reason here to train together." if macro["alone"] >= max(macro["federated"], macro["together"]) else "Training together beat each state alone."))


# ── Rows ─────────────────────────────────────────────────────────────────────
def rows(crop: str) -> pd.DataFrame:
    import crop_publish as cp
    import duckdb
    import evaluate as ev
    import experiments as ex
    import features as feat
    import injections as inj

    read = lambda p: json.loads((ROOT / p).read_text(encoding="utf-8"))  # noqa: E731
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        if crop == "onion":
            live = con.execute("SELECT * FROM onion_daily ORDER BY id, date").df()
        else:
            panel, supply = cp.load_crop_panel(con, crop), cp.load_state_supply(con, crop)
    finally:
        con.close()
    if crop == "onion":
        blocks = feat.make_causal_blocks(live, read("data/clean/markets.json")["markets"], rain_map=read("data/clean/rain.json"), places=read("data/clean/places.json"))
    else:
        ctx = cp.prepare(crop, panel, read("data/clean/places.json"), supply)
        blocks = feat.make_causal_blocks(ctx.full, ctx.markets)
    train = inj.build_dataset(ex.training_blocks(crop), ex.SEEDS[crop])
    test = inj.build_dataset(ev.holdout_blocks(blocks), ex.SEEDS[crop] + 500, include_all_strengths=True)
    df = pd.concat([train.assign(part="train"), test.assign(part="test")], ignore_index=True)
    return df[["part", "id", "state", "kind", "y", "w", "end_iso", *feat.FEATURE_NAMES]]


# ── Three ways to train ──────────────────────────────────────────────────────
def steps(theta: np.ndarray, x: np.ndarray, y: np.ndarray, w: np.ndarray, n: int) -> np.ndarray:
    """n steps of gradient descent on the weighted log loss. The first column of x is 1 (the intercept, not shrunk)."""
    keep = np.r_[0.0, np.full(x.shape[1] - 1, L2)]
    for _ in range(n):
        p = 1 / (1 + np.exp(-np.clip(x @ theta, -30, 30)))
        theta = theta - RATE * (x.T @ (w * (p - y)) / w.sum() + keep * theta)
    return theta


def shared_scale(nodes: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    """Mean and spread of every input, from each state's count, sums and squared sums. No row leaves its state."""
    n = sum(len(d["x"]) for d in nodes.values())
    mean = np.asarray(sum(d["x"].sum(axis=0) for d in nodes.values())) / n
    var = np.asarray(sum((d["x"] ** 2).sum(axis=0) for d in nodes.values())) / n - mean ** 2
    return mean, np.sqrt(np.maximum(var, 1e-12))


def design(x: np.ndarray, scale: tuple[np.ndarray, np.ndarray]) -> np.ndarray:
    return np.column_stack([np.ones(len(x)), np.clip((x - scale[0]) / scale[1], -8, 8)])


def train(nodes: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """setting -> state -> (scale, weights)"""
    scale = shared_scale(nodes)
    ready = {s: (design(d["x"], scale), d["y"], d["w"]) for s, d in nodes.items()}
    zero = np.zeros(next(iter(ready.values()))[0].shape[1])
    size = {s: d["w"].sum() for s, d in nodes.items()}

    shared = zero
    for _ in range(ROUNDS):
        sent = {s: steps(shared, *ready[s], LOCAL_STEPS) for s in ready}
        shared = np.asarray(sum(size[s] * sent[s] for s in sent)) / sum(size.values())
    x, y, w = (np.concatenate([ready[s][i] for s in ready]) for i in range(3))
    whole = steps(zero, x, y, w, ROUNDS * LOCAL_STEPS)
    alone = {}
    for s, d in nodes.items():
        own = shared_scale({s: d})
        alone[s] = (own, steps(zero, design(d["x"], own), d["y"], d["w"], ROUNDS * LOCAL_STEPS))
    return {"alone": alone, "federated": {s: (scale, shared) for s in nodes}, "together": {s: (scale, whole) for s in nodes}}


def conformal_limit(scores: np.ndarray) -> float:
    s = np.sort(scores)
    return float(s[min(int(np.ceil((len(s) + 1) * (1 - ALPHA))), len(s)) - 1]) + 1e-9


def macro_f1(y: np.ndarray, hit: np.ndarray) -> float:
    f = [2 * np.sum((y == c) & (hit == c)) / max(np.sum(y == c) + np.sum(hit == c), 1) for c in (0, 1)]
    return float(np.mean(f))


def judge(df: pd.DataFrame, cols: list[str]) -> dict[str, Any]:
    part = {p: {s: d for s in STATES if len(d := df[(df["part"] == p) & (df["state"] == s)])} for p in ("train", "test")}
    states = [s for s in part["train"] if s in part["test"]]
    nodes = {s: {"x": part["train"][s][cols].to_numpy(float), "y": part["train"][s]["y"].to_numpy(float), "w": part["train"][s]["w"].to_numpy(float)} for s in states}
    out: dict[str, Any] = {"states": {s: {"train_windows": int((part["train"][s]["kind"] == "real").sum()), "test_windows": int((part["test"][s]["kind"] == "real").sum())} for s in states}, "settings": {}}
    for setting, models in train(nodes).items():
        ys, hits, reals, recall = [], [], [], {}
        for s in states:
            scale, theta = models[s]
            real = (part["train"][s]["kind"] == "real").to_numpy()
            limit = conformal_limit(design(nodes[s]["x"][real], scale) @ theta)
            test = part["test"][s]
            hit, y = design(test[cols].to_numpy(float), scale) @ theta >= limit, test["y"].to_numpy(int)
            recall[s] = round(float(hit[y == 1].mean()), 4)
            ys.append(y)
            hits.append(hit.astype(int))
            reals.append(hit[(test["kind"] == "real").to_numpy()])
        out["settings"][setting] = {"macro_f1": round(macro_f1(np.concatenate(ys), np.concatenate(hits)), 4), "recall_by_state": recall,
                                    "worst_state_recall": min(recall.values()), "real_flagged": round(float(np.concatenate(reals).mean()), 4)}
    out["shared_per_round_bytes"] = 2 * 8 * (len(cols) + 1) * len(states)
    return out


NAMES = {"alone": "Each state alone", "federated": "Federated averaging", "together": "All data in one place"}


def run() -> dict[str, Any]:
    seed_everything(SEED)
    crops = {}
    for crop in CROPS:
        df = pd.read_parquet(REPORTS_DIR / "parts" / f"fl_{crop}.parquet")
        inputs = [c for c in df.columns if c not in ("part", "id", "state", "kind", "y", "w", "end_iso", "arrivals_missing", "rain_missing", *(() if crop == "onion" else ("policy_regime",)))]
        first = df[df["part"] == "train"]
        crops[crop] = judge(df, [c for c in inputs if first[c].std() > 1e-8])
    mean = lambda k, f, how=np.mean: round(float(how([c["settings"][k][f] for c in crops.values()])), 4)  # noqa: E731
    report: dict[str, Any] = {"simulation": True, "note": f"{NOTE} {verdict({k: mean(k, 'macro_f1') for k in NAMES})}", "trained_on": "2014-2024", "tested_on": "2025-2026", "rounds": ROUNDS, "local_steps": LOCAL_STEPS, "seed": SEED,
              "results": [{"setting": name, "macro_f1": mean(k, "macro_f1"), "worst_state_recall": mean(k, "worst_state_recall", np.min), "real_flagged": mean(k, "real_flagged")} for k, name in NAMES.items()],
              "crops": crops}
    OUT.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    runs.add("fl_simulation", {r["setting"]: {k: v for k, v in r.items() if k != "setting"} for r in report["results"]}, {"rounds": ROUNDS, "local_steps": LOCAL_STEPS, "rate": RATE, "l2": L2, "alpha": ALPHA})
    return report


def main() -> None:
    if sys.argv[1] == "rows":
        (REPORTS_DIR / "parts").mkdir(parents=True, exist_ok=True)
        df = rows(sys.argv[2])
        df.to_parquet(REPORTS_DIR / "parts" / f"fl_{sys.argv[2]}.parquet", index=False, compression="zstd")
        print(sys.argv[2], df.groupby("part").size().to_dict())
    else:
        print(json.dumps(run()["results"], indent=1))


if __name__ == "__main__":
    main()
