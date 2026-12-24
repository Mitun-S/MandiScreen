"""From a model score to the words the app shows: one place for the daily refresh, every crop and the server.

Needs only numpy, so the server can judge a price series without the training libraries.
"""
from __future__ import annotations

import datetime as dt
from typing import Any

import features as feat
import numpy as np

BLOCK_REPORTS = 25
REASON_WORD = {"variance_compression": "steady", "shape_rigidity": "still", "comovement": "still"}


OLDEST_BLOCK = 60  # days


def still_current(block_to: str, newest_price: str) -> bool:
    """Do the 25 judged prices reach up to now? A block holds only days with nearby prices to compare with. When those
    ended long before the market's newest price, the verdict is about the past, and the market counts as not judged."""
    return (dt.date.fromisoformat(newest_price) - dt.date.fromisoformat(block_to)).days <= OLDEST_BLOCK


def flag_of(band: str, repeated: bool, gap: float, other_guards: list[str]) -> tuple[str, list[str]]:
    """The label and the guards that turned a "look" into "normal". A buyers' ring pushes prices down, so a quiet
    price above its neighbours is not flagged; other_guards are reasons known about the market or its state."""
    guards = [*(["above_peers"] if gap > 0 else []), *other_guards] if band == "look" else []
    return "repeat" if repeated else ("look" if band == "look" and not guards else "normal"), guards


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
