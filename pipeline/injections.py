"""Synthetic cartel patterns planted into real price blocks, and harmless look-alikes (the labels the screen learns from).

Training rings (ring1-ring4) follow Huber & Imhof (2019): variance compression, price holding, a price ceiling and slow
tracking. Two more families are NEVER used in training and exist only to test unseen shapes:
  ring5_rotating_leader  bid rotation: every few days a different buyer sets the price, so it steps between a
                         discounted level and the peers' level in a regular cycle
  ring6_lagged_share     market sharing: the market copies its peers' price with a delay, minus a discount
Every planted price is rounded like the real price it replaces, so rounding cannot give the label away.
"""
from __future__ import annotations

from typing import Any

import features as feat
import numpy as np
import pandas as pd
from config import REPEAT_RULE_THRESHOLD

DROP_DEFAULT = 0.05
STRENGTH = {"weak": 0.50, "medium": 0.70, "strong": 0.90}


# ── Synthetic Injection Engine (Huber & Imhof 2019 Zero-Error Check) ──────────
def snap(lp: np.ndarray, step: np.ndarray) -> np.ndarray:
    """Round each planted price exactly like the real price it replaces (no rounding leak)."""
    return np.log(np.maximum(np.round(np.exp(lp) / step) * step, step))


def ring1_follow_discount(b: dict[str, Any], k: float, drop: float, start: int = 0) -> np.ndarray:
    gap = b["lp"] - b["near"]
    new = b["near"] + gap.mean() - drop + (gap - gap.mean()) * (1.0 - k)
    return snap(np.where(np.arange(len(new)) >= start, new, b["lp"]), b["step"])


def ring2_hold_price(b: dict[str, Any], k: float, drop: float, start: int = 0) -> np.ndarray:
    new = b["lp"].mean() - drop + (b["lp"] - b["lp"].mean()) * (1.0 - k)
    return snap(np.where(np.arange(len(new)) >= start, new, b["lp"]), b["step"])


def ring3_ceiling(b: dict[str, Any], k: float, drop: float, start: int = 0) -> np.ndarray:
    ceiling = float(np.quantile(b["lp"], max(0.05, 0.75 - 0.7 * k)))
    return snap(np.where(np.arange(len(b["lp"])) >= start, np.minimum(b["lp"], ceiling), b["lp"]), b["step"])


def ring4_slow_track(b: dict[str, Any], k: float, drop: float, start: int = 0) -> np.ndarray:
    slow = np.empty(len(b["near"]), dtype=np.float64)
    slow[0] = b["near"][0]
    alpha = (1.0 - k) * 0.5
    for i in range(1, len(slow)):
        slow[i] = slow[i - 1] + alpha * (b["near"][i] - slow[i - 1])
    gap = b["lp"] - b["near"]
    new = slow + gap.mean() - drop + (gap - gap.mean()) * (1.0 - k)
    return snap(np.where(np.arange(len(new)) >= start, new, b["lp"]), b["step"])


def harmless_resent(b: dict[str, Any], run: int) -> np.ndarray:
    idx = (np.arange(len(b["lp"])) // run) * run
    return b["lp"][idx]


def harmless_level_shift(b: dict[str, Any], d: float) -> np.ndarray:
    return snap(b["lp"] - d, b["step"])


def harmless_shock(b: dict[str, Any], d: float, start: int, length: int) -> np.ndarray:
    dip = np.zeros(len(b["lp"]), dtype=np.float64)
    end = min(len(dip), start + length)
    if end > start:
        dip[start:end] = np.sin(np.linspace(0.3, np.pi - 0.3, end - start))
    return snap(b["lp"] - d * dip, b["step"])


def harmless_calm(b: dict[str, Any], k: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    near = b["near"].mean() + (b["near"] - b["near"].mean()) * (1.0 - k)
    return snap(near + (b["lp"] - b["near"]), b["step"]), near, b["moves"] * (1.0 - k)


RINGS = {
    "ring1": ring1_follow_discount,
    "ring2": ring2_hold_price,
    "ring3": ring3_ceiling,
    "ring4": ring4_slow_track,
}

KIND_WEIGHT = {
    "real": 2.0,
    "harmless": 1.0,
    "ring1": 1.4,
    "ring2": 0.9,
    "ring3": 0.9,
    "ring4": 1.0,
}


def build_dataset(blocks_by_id: dict[str, list[dict[str, Any]]], seed: int, include_all_strengths: bool = False) -> pd.DataFrame:
    """Create labelled dataset (real=0, harmless=0, planted ring=1) deterministically."""
    rows: list[dict[str, Any]] = []
    for m_idx, ident in enumerate(sorted(blocks_by_id)):
        rng = np.random.default_rng(seed + m_idx * 17)
        for b in blocks_by_id[ident]:
            base_meta = {"id": ident, "state": b["state"], "end_iso": b["end_iso"], "start_iso": b["start_iso"]}
            # Untouched real block (y=0)
            v = feat.vector_for_block(b)
            rows.append({**base_meta, "kind": "real", "strength": "", "y": 0, "w": KIND_WEIGHT["real"], "repeated": float(v["raw_repeats"] >= REPEAT_RULE_THRESHOLD), **v})
            # Planted rings (y=1)
            for name, fn in RINGS.items():
                side = int(rng.choice([1, 1, -1]))
                if include_all_strengths and name in ("ring1", "ring2"):
                    for sname, k in STRENGTH.items():
                        lp_r = fn(b, k, side * DROP_DEFAULT, 0)
                        vr = feat.vector_for_block(b, lp_override=lp_r)
                        rows.append({**base_meta, "kind": name, "strength": sname, "y": 1, "w": KIND_WEIGHT[name], "repeated": float(vr["raw_repeats"] >= REPEAT_RULE_THRESHOLD), **vr})
                else:
                    k = float(rng.uniform(0.45, 0.95)) if not include_all_strengths else 0.70
                    drop = side * (float(rng.uniform(0.02, 0.10)) if not include_all_strengths else DROP_DEFAULT)
                    start = 0 if (include_all_strengths or rng.random() < 0.6) else int(rng.integers(1, 12))
                    lp_r = fn(b, k, drop, start)
                    vr = feat.vector_for_block(b, lp_override=lp_r)
                    rows.append({**base_meta, "kind": name, "strength": "medium" if include_all_strengths else "train", "y": 1, "w": KIND_WEIGHT[name], "repeated": float(vr["raw_repeats"] >= REPEAT_RULE_THRESHOLD), **vr})
            # Harmless look-alikes (y=0)
            lp_rs = harmless_resent(b, 3 if include_all_strengths else int(rng.integers(2, 7)))
            v_rs = feat.vector_for_block(b, lp_override=lp_rs)
            rows.append({**base_meta, "kind": "resent", "strength": "", "y": 0, "w": KIND_WEIGHT["harmless"], "repeated": float(v_rs["raw_repeats"] >= REPEAT_RULE_THRESHOLD), **v_rs})

            lp_dr = harmless_level_shift(b, 0.10 if include_all_strengths else float(rng.uniform(-0.15, 0.15)))
            v_dr = feat.vector_for_block(b, lp_override=lp_dr)
            rows.append({**base_meta, "kind": "drop", "strength": "", "y": 0, "w": KIND_WEIGHT["harmless"], "repeated": float(v_dr["raw_repeats"] >= REPEAT_RULE_THRESHOLD), **v_dr})

            lp_sh = harmless_shock(b, 0.20 if include_all_strengths else float(rng.uniform(0.10, 0.35)), int(rng.integers(0, 15)), 8 if include_all_strengths else int(rng.integers(4, 11)))
            v_sh = feat.vector_for_block(b, lp_override=lp_sh)
            rows.append({**base_meta, "kind": "shock", "strength": "", "y": 0, "w": KIND_WEIGHT["harmless"], "repeated": float(v_sh["raw_repeats"] >= REPEAT_RULE_THRESHOLD), **v_sh})

            if not include_all_strengths:
                lp_cm, n_cm, mv_cm = harmless_calm(b, float(rng.uniform(0.30, 0.90)))
                v_cm = feat.vector_for_block(b, lp_override=lp_cm, near_override=n_cm, moves_override=mv_cm)
                rows.append({**base_meta, "kind": "calm", "strength": "", "y": 0, "w": KIND_WEIGHT["harmless"], "repeated": float(v_cm["raw_repeats"] >= REPEAT_RULE_THRESHOLD), **v_cm})
    return pd.DataFrame(rows)


def ring5_rotating_leader(b: dict[str, Any], k: float, drop: float, start: int = 0, period: int = 4) -> np.ndarray:
    """Unseen family: the price alternates between the peers' level and a damped, discounted level in a fixed cycle."""
    gap = b["lp"] - b["near"]
    damped = b["near"] + gap.mean() - drop + (gap - gap.mean()) * (1.0 - k)
    phase = (np.arange(len(gap)) // max(1, period // 2)) % 2 == 0
    new = np.where(phase, damped, b["near"] + gap.mean() - drop * 0.5)
    return snap(np.where(np.arange(len(new)) >= start, new, b["lp"]), b["step"])


def ring6_lagged_share(b: dict[str, Any], k: float, drop: float, start: int = 0, lag: int = 3) -> np.ndarray:
    """Unseen family: the market follows its peers a few reports late, with a damped own component and a discount."""
    near = b["near"]
    lagged = np.concatenate([np.full(lag, near[0]), near[:-lag]]) if len(near) > lag else near
    gap = b["lp"] - near
    new = lagged + gap.mean() - drop + (gap - gap.mean()) * (1.0 - k) * 0.5
    return snap(np.where(np.arange(len(new)) >= start, new, b["lp"]), b["step"])


def ring7_step_ladder(b: dict[str, Any], k: float, drop: float, start: int = 0) -> np.ndarray:
    """Unseen family (defined 2026-12-20, before any model saw it): the price tracks the peers' discounted level
    only in coarse steps, so it sits still until the peers have moved a whole step and then jumps."""
    gap = b["lp"] - b["near"]
    target = b["near"] + gap.mean() - drop
    step = 0.03 + 0.07 * k
    new = np.round(target / step) * step
    return snap(np.where(np.arange(len(new)) >= start, new, b["lp"]), b["step"])


UNSEEN_RINGS = {"ring5": ring5_rotating_leader, "ring6": ring6_lagged_share, "ring7": ring7_step_ladder}
# ring6's miss (11% recall in the first v4 run) led to the lead-lag measurement, so ring6 is no longer a blind test.
# ring5 and ring7 shaped no feature or setting.
DESIGN_INFORMED_RINGS = ("ring6",)


def unseen_suite(blocks_by_id: dict[str, list[dict[str, Any]]], k: float = 0.70, drop: float = DROP_DEFAULT) -> pd.DataFrame:
    """Medium-strength versions of the unseen families on every block (label 1), for recall checks only."""
    rows: list[dict[str, Any]] = []
    for ident in sorted(blocks_by_id):
        for b in blocks_by_id[ident]:
            for name, fn in UNSEEN_RINGS.items():
                v = feat.vector_for_block(b, lp_override=fn(b, k, drop, 0))
                rows.append({"id": ident, "state": b["state"], "end_iso": b["end_iso"], "start_iso": b["start_iso"], "kind": name, "strength": "medium", "y": 1,
                             "w": 1.0, "repeated": float(v["raw_repeats"] >= REPEAT_RULE_THRESHOLD), **v})
    return pd.DataFrame(rows)
