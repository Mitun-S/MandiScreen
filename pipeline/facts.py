"""The exact numbers each saved model saw for a market's newest 25 prices, published next to the verdicts.

    web/public/data/facts/<crop>.json
      model     sha256 of data/model/<crop>/stack.json, the model these verdicts came from
      features  the model's inputs, in order
      thin      states where this crop's screen abstains
      markets   per wholesale market: to (last day), x (the inputs, unrounded), p (calibrated score) and
                top ([input, weight in log-odds], strongest first); variety: true where its onion type differs

With them the server (server/registry.py), or anyone with the model file, can repeat every published verdict.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import features as feat
import numpy as np
from config import MODEL_DIR, WEB_DIR
from stack import Stack, sha256

FACTS_DIR = WEB_DIR / "public" / "data" / "facts"
TOP = 8


def top_reasons(contrib: np.ndarray, cols: list[str]) -> list[list[Any]]:
    order = np.argsort(-np.abs(contrib), kind="stable")[:TOP]
    return [[cols[i], round(float(contrib[i]), 4)] for i in order]


def write(crop: str, stack: Stack, blocks: dict[str, list[dict[str, Any]]], thin: list[str] | None = None, mismatch: set[str] | None = None,
          model: Path | None = None) -> Path:
    ids, cols = sorted(blocks), stack.feat_cols
    x = np.array([[feat.vector_for_block(blocks[i][-1])[c] for c in cols] for i in ids], dtype=np.float64)
    prob, contrib = stack.components(x)["cal"], stack.contributions(x)
    markets = {}
    for k, ident in enumerate(ids):
        markets[ident] = {"to": blocks[ident][-1]["end_iso"], "p": round(float(prob[k]), 4), "top": top_reasons(contrib[k], cols), "x": x[k].tolist()}
        if ident in (mismatch or set()):
            markets[ident]["variety"] = True
    doc = {"crop": crop, "model": sha256((model or MODEL_DIR / crop) / "stack.json"), "features": cols, "thin": sorted(thin or []), "markets": markets}
    FACTS_DIR.mkdir(parents=True, exist_ok=True)
    out = FACTS_DIR / f"{crop}.json"
    out.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8", newline="\n")
    return out
