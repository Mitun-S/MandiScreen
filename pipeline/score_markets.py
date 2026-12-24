"""Score every onion wholesale market's price blocks with the saved ensemble and write the files the app reads.

    python pipeline/score_markets.py

Reads data/model/onion/ (written by train_eval.py) and the latest prices in DuckDB, and writes
  data/model/market_scores.json  every market: newest block's score, label, reasons, guards, earlier flagged blocks
  data/model/example.json        the "plant a ring" demo: one real block, and the same block with rings planted
No training happens here, so the daily refresh can rescore new prices in seconds.

Labels
  repeat      the price was copied forward (not updated) for most of the block: a data problem, not a ring signal
  look        the score is above this state's limit (at most ~5% of untouched recent blocks go over it)
  borderline  between the 10% and 5% limits: the screen abstains, shown as normal with a note
  normal      everything else
Guards turn a "look" into "normal" with a reason: the market sells above its peers (a buyers' ring pushes prices
down, not up), or its onion variety does not match its neighbours (Kerala small/big onion labels).
"""
from __future__ import annotations

import json
from typing import Any

import duckdb
import features as feat
import injections as inj
import numpy as np
import pandas as pd
from config import DUCKDB_PATH, MODEL_DIR, REPEAT_RULE_THRESHOLD, ROOT, SEED
from stack import Stack

BLOCK_REPORTS = 25
EXAMPLE_MARKET = "mh-lasalgaon"
REASON_WORD = {"variance_compression": "steady", "shape_rigidity": "still", "comovement": "still"}


# ── Hand-written screens the ensemble is compared with ────────────────────────────
def screen_spread(train: pd.DataFrame) -> dict[str, float]:
    real = train[train["kind"] == "real"]
    return {c: float(real[c].std() + 1e-9) for c in ("d_cv", "d_steady", "d_still", "abs_d_level")}


def screen_scores(rows: pd.DataFrame, spread: dict[str, float]) -> tuple[np.ndarray, np.ndarray]:
    """old = the classic variance screen (price swings shrink against the market's own past);
    rule = steadiness or stillness, plus distance from the market's usual level (the app's first version)."""
    old = np.clip(-rows["d_cv"].to_numpy() / spread["d_cv"], -4, 6)
    steady = np.clip(-rows["d_steady"].to_numpy() / spread["d_steady"], -4, 6)
    still = np.clip(-rows["d_still"].to_numpy() / spread["d_still"], -4, 6)
    away = np.clip(rows["abs_d_level"].to_numpy() / spread["abs_d_level"], 0, 6)
    return old, np.maximum(steady, still) + 0.5 * away


def screen_reference(train: pd.DataFrame, spread: dict[str, float]) -> dict[str, Any]:
    old, rule = screen_scores(train[train["kind"] == "real"], spread)
    q = np.linspace(0, 1, 201)
    return {"spread": spread, "old_q": np.quantile(old, q).round(6).tolist(), "rule_q": np.quantile(rule, q).round(6).tolist(),
            "old_limit": float(np.quantile(old, 0.95)), "rule_limit": float(np.quantile(rule, 0.95))}


def _pct(value: float, quantiles: list[float]) -> int:
    return int(np.clip(round(100 * np.searchsorted(quantiles, value, side="right") / len(quantiles)), 0, 100))


# ── Scoring ─────────────────────────────────────────────────────────────────────
def load_live() -> tuple[pd.DataFrame, dict[str, Any], pd.DataFrame]:
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        live = con.execute("SELECT * FROM onion_daily ORDER BY id, date").df()
        meta = con.execute("SELECT * FROM markets_meta WHERE crop = 'onion'").df()
    finally:
        con.close()
    markets = json.loads((ROOT / "data/clean/markets.json").read_text(encoding="utf-8"))["markets"]
    return live, markets, meta


def live_blocks(live: pd.DataFrame, markets: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    places = json.loads((ROOT / "data/clean/places.json").read_text(encoding="utf-8"))
    rain = json.loads((ROOT / "data/clean/rain.json").read_text(encoding="utf-8"))
    return feat.make_causal_blocks(live, markets, rain_map=rain, places=places)


def quiet_meter(percentile: int, band: str) -> int:
    """0-100 meter shown in the app; it must agree with the label (95 and up only when flagged)."""
    return max(percentile, 95) if band == "look" else min(percentile, 94)


def reasons(contrib: np.ndarray, feat_cols: list[str], gap: float) -> list[str]:
    weight: dict[str, float] = {}
    for grp, cols in feat.FEATURE_GROUPS.items():
        word = REASON_WORD.get(grp)
        if word:
            weight[word] = weight.get(word, 0.0) + float(sum(contrib[feat_cols.index(c)] for c in cols if c in feat_cols))
    words = [w for w, v in sorted(weight.items(), key=lambda kv: -kv[1]) if v > 0][:2] or ["still"]
    level = float(sum(contrib[feat_cols.index(c)] for c in feat.FEATURE_GROUPS["persistent_level"] if c in feat_cols))
    if level > 0 and abs(gap) >= 0.03:
        words.append("low" if gap < 0 else "high")
    return words


def clues(vec: dict[str, float]) -> dict[str, list[float]]:
    """The numbers behind a verdict, each as [last 25 prices, this market's usual], for the app's "Why this answer".

    gap    how much the gap to nearby prices moved around, in percent
    moves  how much this price moved for every 100 that nearby prices moved
    same   prices equal to the report before, out of 24
    level  distance from nearby prices, in percent (minus: below)
    They are model inputs turned back into plain units; "usual" is the median of the market's earlier blocks.
    """
    def pair(raw: str, change: str, plain: Any) -> list[float]:
        now = float(vec[raw])
        return [round(float(plain(v)), 1) for v in (now, now - float(vec[change]))]

    return {
        "gap": pair("raw_steady", "d_steady", lambda v: max(0.0, np.exp(v) - 1e-3) * 100),
        "moves": pair("raw_still", "d_still", lambda v: np.exp(v) * 100),
        "same": pair("raw_repeats", "d_repeats", lambda v: v * (BLOCK_REPORTS - 1)),
        "level": pair("raw_gap_level", "d_level", lambda v: np.expm1(v) * 100),
    }


def score_blocks(stack: Stack, blocks: dict[str, list[dict[str, Any]]], meta: pd.DataFrame) -> dict[str, dict[str, Any]]:
    mismatch = set(meta.loc[meta["variety_mismatch"].fillna(False).astype(bool), "id"]) if "variety_mismatch" in meta else set()
    cols = stack.feat_cols
    out: dict[str, dict[str, Any]] = {}
    for ident in sorted(blocks):
        bs = blocks[ident]
        vecs = [feat.vector_for_block(b) for b in bs]
        x = np.array([[v[c] for c in cols] for v in vecs], dtype=np.float64)
        parts = stack.components(x)
        states = np.array([b["state"] for b in bs])
        bands = stack.decide(parts["cal"], states)
        pcts = stack.percentile(parts["cal"])
        repeated = np.array([v["raw_repeats"] >= REPEAT_RULE_THRESHOLD for v in vecs])
        cur, vec, band = bs[-1], vecs[-1], str(bands[-1])
        contrib = stack.contributions(x[-1:])[0]
        gap = float(vec["raw_gap_level"])
        guards = []
        if band == "look" and gap > 0:
            guards.append("above_peers")
        if band == "look" and ident in mismatch:
            guards.append("variety_mismatch")
        flag = "repeat" if repeated[-1] else ("look" if band == "look" and not guards else "normal")
        limits = stack.limits["by_state"].get(cur["state"], stack.limits["pooled"])
        top = sorted(({"feature": c, "value": round(float(vec[c]), 4), "shap": round(float(contrib[i]), 4)} for i, c in enumerate(cols)), key=lambda d: -abs(d["shap"]))[:8]
        out[ident] = {
            "id": ident, "state": cur["state"], "block_from": cur["start_iso"], "block_to": cur["end_iso"],
            "risk_prob": round(float(parts["cal"][-1]), 4), "risk_score_100": int(np.clip(round(float(parts["cal"][-1]) * 100), 0, 100)),
            "percentile": int(pcts[-1]), "quiet": quiet_meter(int(pcts[-1]), band if flag == "look" else "normal"),
            "band": band, "flag": flag, "guards": guards, "limit_look": round(float(limits["look"]), 4), "limit_border": round(float(limits["border"]), 4),
            "repeated": bool(repeated[-1]), "repeats_count": int(round(float(vec["raw_repeats"]) * (BLOCK_REPORTS - 1))),
            "persistent_gap_mean": round(float(vec["persistent_gap_mean"]), 4), "persistent_below_share": round(float(vec["persistent_below_share"]), 4),
            "gap_level": round(gap, 4), "why": reasons(contrib, cols, gap) if flag == "look" else (["repeat"] if flag == "repeat" else ["normal"]),
            "clues": clues(vec),
            "components": {k: round(float(parts[k][-1]), 4) for k in ("lgb", "et", "lr", "iso")},
            "top_shap": top, "features": {c: round(float(vec[c]), 5) for c in cols},
            "past": [{"from": b["start_iso"], "to": b["end_iso"], "prob": round(float(p), 4)} for b, p, bd, r in zip(bs[:-1], parts["cal"][:-1], bands[:-1], repeated[:-1]) if bd == "look" and not r],
            "baseline_stats": {"past_count": len(cur["past_raw"]), "arrivals_z": round(float(cur["arrivals_z"]), 3), "arrivals_missing": bool(cur["arrivals_missing"] > 0.5),
                               "rain_14d_mm": round(float(cur["rain_14d_mm"]), 1),
                               "temp_max_7d_c": round(float(cur["temp_max_7d_c"]), 1) if cur.get("temp_max_7d_c") is not None else None},
        }
    return out


def plant_example(stack: Stack, blocks: dict[str, list[dict[str, Any]]], market: str = EXAMPLE_MARKET) -> dict[str, Any]:
    """The newest block of one big market, and the same block after planting ring1, ring2 and a harmless re-send."""
    if market not in blocks:
        market = max(blocks, key=lambda k: len(blocks[k]))
    b = blocks[market][-1]
    screens = stack.meta["screens"]
    changes = {"real": None, "ring1": inj.ring1_follow_discount(b, 0.7, inj.DROP_DEFAULT), "ring2": inj.ring2_hold_price(b, 0.7, inj.DROP_DEFAULT), "resent": inj.harmless_resent(b, 3)}
    rows = []
    for lp in changes.values():
        rows.append(feat.vector_for_block(b) if lp is None else feat.vector_for_block(b, lp_override=lp))
    frame = pd.DataFrame(rows)
    x = frame[stack.feat_cols].to_numpy(dtype=np.float64)
    parts = stack.components(x)
    bands = stack.decide(parts["cal"], np.array([b["state"]] * len(rows)))
    pcts = stack.percentile(parts["cal"])
    old, _ = screen_scores(frame, screens["spread"])
    cases = {}
    for i, (name, lp) in enumerate(changes.items()):
        now = b["lp"] if lp is None else lp
        repeated = rows[i]["raw_repeats"] >= REPEAT_RULE_THRESHOLD
        band = str(bands[i])
        old_pct = _pct(float(old[i]), screens["old_q"])
        cases[name] = {"p": [round(float(v)) for v in np.exp(now)], "quiet": quiet_meter(int(pcts[i]), band), "old": max(old_pct, 95) if old[i] > screens["old_limit"] else min(old_pct, 94),
                       "flag": "repeat" if repeated else ("look" if band == "look" else "normal")}
    dates = list(b["dates"])
    name = market.split("-", 1)[1].replace("-", " ").title()
    return {"market": name, "state": b["state"], "d": dates, "near": [round(float(v)) for v in np.exp(b["near"])], "oldLimit": 95, "cases": cases}


def write_scores(stack: Stack, blocks: dict[str, list[dict[str, Any]]], live: pd.DataFrame, meta: pd.DataFrame) -> dict[str, dict[str, Any]]:
    scores = score_blocks(stack, blocks, meta)
    doc = {"seed": SEED, "model": "data/model/onion", "limits": stack.limits, "as_of": str(pd.to_datetime(live["date"]).max().date()), "markets": scores}
    (MODEL_DIR / "market_scores.json").write_text(json.dumps(doc, indent=1), encoding="utf-8", newline="\n")
    (MODEL_DIR / "example.json").write_text(json.dumps(plant_example(stack, blocks), separators=(",", ":")), encoding="utf-8", newline="\n")
    return scores


def main() -> None:
    stack = Stack.load(MODEL_DIR / "onion")
    live, markets, meta = load_live()
    scores = write_scores(stack, live_blocks(live, markets), live, meta)
    counts = pd.Series([s["flag"] for s in scores.values()]).value_counts().to_dict()
    print(f"scored {len(scores)} onion markets: {counts}", flush=True)


if __name__ == "__main__":
    main()
