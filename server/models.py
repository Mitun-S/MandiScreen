"""The four saved models. No pickle: LightGBM text, plain arrays and JSON (pipeline/stack.py), each file checked against
the hash written down when it was trained. A changed file stops the server from starting.

Only LightGBM's own text model is used. The ONNX copies agree with it to 2e-7, but the text model gives the published
numbers exactly and saves a second runtime in the image.
"""
from __future__ import annotations

import datetime as dt
import threading
from functools import lru_cache
from typing import Any

import numpy as np

from server.published import ROOT, SITE, Published, read
from server.schema import Clues, Explain, Limits, Screen, ScreenResult, Weight

import features as feat  # isort: skip  (pipeline/, added to the path by server.published)
from config import BLOCK_SIZE, MIN_PAST_BLOCKS, REPEAT_RULE_THRESHOLD  # isort: skip
from facts import top_reasons  # isort: skip
from stack import Stack, sha256  # isort: skip
from verdict import clues, flag_of, quiet_meter, reasons  # isort: skip

MODEL_DIR = ROOT / "data" / "model"
MOST_BLOCKS = 11       # the judged 25 prices and at most 10 blocks before them, as in features.make_causal_blocks
MOST_DAYS = 120        # a block of 25 prices may not span more
NEED = BLOCK_SIZE * (MIN_PAST_BLOCKS + 1)


def trusted_hashes() -> dict[str, dict[str, str]]:
    """The hashes written by training: onion in artifacts/eval_manifest.json, the others in the crop report."""
    onion = {k.removeprefix("onion/"): v for k, v in read(ROOT / "artifacts" / "eval_manifest.json")["models"].items()}
    crops = read(MODEL_DIR / "multicrop_eval_report.json")["crops"]
    return {"onion": onion} | {c: r["saved_model"]["sha256"] for c, r in crops.items() if "saved_model" in r}


class Models:
    def __init__(self, site: Published, trusted: dict[str, dict[str, str]] | None = None) -> None:
        self.site, self.lock = site, threading.Lock()  # one prediction at a time: LightGBM shares buffers between calls
        self.stacks: dict[str, Stack] = {}
        self.hash: dict[str, str] = {}
        for crop, files in (trusted or trusted_hashes()).items():
            for name, want in files.items():
                if sha256(MODEL_DIR / crop / name) != want:
                    raise RuntimeError(f"{crop}/{name} is not the file that was trained and tested; not starting")
            self.stacks[crop], self.hash[crop] = Stack.load(MODEL_DIR / crop), files["stack.json"]
        self.renew(site)

    def renew(self, site: Published) -> None:
        """Take the facts that belong to these pages. The models themselves never change while the server runs."""
        path = lambda crop: site.folder / "facts" / f"{crop}.json"  # noqa: E731
        self.facts: dict[str, dict[str, Any]] = {c: read(path(c)) if path(c).exists() else {"model": None, "features": [], "thin": [], "markets": {}} for c in self.stacks}

    def in_step(self, crop: str) -> bool:
        """Were the published verdicts made by the model this server holds?"""
        return self.facts[crop]["model"] == self.hash[crop] and self.facts[crop]["features"] == self.stacks[crop].feat_cols

    def _judge(self, crop: str, state: str, vec: dict[str, float], variety: bool) -> dict[str, Any]:
        stack = self.stacks[crop]
        x = np.array([[vec[c] for c in stack.feat_cols]], dtype=np.float64)
        with self.lock:
            prob = stack.components(x)["cal"]
            contrib = stack.contributions(x)[0]
        band = str(stack.decide(prob, np.array([state]))[0])
        gap = float(vec["raw_gap_level"])
        other = [*(["thin_state"] if state in self.facts[crop]["thin"] else []), *(["variety_mismatch"] if variety else [])]
        flag, guards = flag_of(band, vec["raw_repeats"] >= REPEAT_RULE_THRESHOLD, gap, other)
        return {
            "score": round(float(prob[0]), 4), "band": band, "flag": flag, "guards": guards,
            "quiet": quiet_meter(int(stack.percentile(prob)[0]), "look" if flag == "look" else "normal"),
            "why": reasons(contrib, stack.feat_cols, gap) if flag == "look" else (["repeat"] if flag == "repeat" else ["normal"]),
            "clues": Clues(**{k: (v[0], v[1]) for k, v in clues(vec).items()}),
            "top": [Weight(name, round(vec[name], 4), w) for name, w in top_reasons(contrib, stack.feat_cols)],
        }

    def explain(self, ident: str) -> Explain | None:
        crop = self.site.crop_of[ident]
        fact = self.facts[crop]["markets"].get(ident)
        if fact is None or self.site.markets[ident]["flag"] == "weak":
            return None
        state = self.site.markets[ident]["state"]
        got = self._judge(crop, state, dict(zip(self.facts[crop]["features"], fact["x"], strict=True)), fact.get("variety", False))
        del got["why"]
        lim = self.stacks[crop].limits["by_state"].get(state, self.stacks[crop].limits["pooled"])
        return Explain(id=ident, crop=crop, to=fact["to"], limits=Limits(border=round(float(lim["border"]), 4), look=round(float(lim["look"]), 4)), model=self.hash[crop], **got)

    def screen(self, ask: Screen) -> ScreenResult:
        """Judge the last 25 prices sent, against the market's own past, with the published rules.

        How much nearby markets moved is taken from their middle price, because that is all a visitor has. On the published
        series this gives the published band for 88 (carrot) to 99 (potato) markets in 100 (tests/test_api.py keeps watch).
        """
        days, own, near = [d.isoformat() for d in ask.dates], list(ask.prices), list(ask.nearby)
        if ask.market:
            s = self.site.series(ask.market)
            before = [(d, p, n) for d, p, n in zip(s["d"], s["p"], s["n"], strict=True) if n is not None and d < days[0]]
            days, own, near = [r[0] for r in before] + days, [r[1] for r in before] + own, [r[2] for r in before] + near
        k = min(len(days) // BLOCK_SIZE, MOST_BLOCKS)
        days = days[-k * BLOCK_SIZE:]
        lp, ln = np.log(np.array(own[-k * BLOCK_SIZE:], dtype=np.float64)), np.log(np.array(near[-k * BLOCK_SIZE:], dtype=np.float64))
        moves = np.abs(np.diff(ln, prepend=ln[0]))
        cut = [slice(i * BLOCK_SIZE, (i + 1) * BLOCK_SIZE) for i in range(k)]
        long = lambda c: (dt.date.fromisoformat(days[c.stop - 1]) - dt.date.fromisoformat(days[c.start])).days > MOST_DAYS  # noqa: E731
        past = [c for c in cut[:-1] if not long(c)]
        now = cut[-1]
        if len(past) < MIN_PAST_BLOCKS or long(now):
            return ScreenResult(crop=ask.crop, state=ask.state, flag="weak", days=(len(past) + 1) * BLOCK_SIZE, need=NEED, why=["days"])
        gap = lp - ln
        vec = feat.build_feature_vector(
            raw=feat.measure_window(lp[now], ln[now], moves[now]), past_raw=[feat.measure_window(lp[c], ln[c], moves[c]) for c in past],
            gap_series=gap[now], past_gaps=np.concatenate([gap[c] for c in past]), end_date_iso=days[-1])
        variety = bool(ask.market and self.facts[ask.crop]["markets"].get(ask.market, {}).get("variety"))
        got = self._judge(ask.crop, ask.state, vec, variety)
        del got["score"]
        return ScreenResult(crop=ask.crop, state=ask.state, days=(len(past) + 1) * BLOCK_SIZE, need=NEED, **got)


@lru_cache(maxsize=1)
def models() -> Models:
    return Models(SITE)
