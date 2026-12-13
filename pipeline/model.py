"""Train the AI that decides whether a wholesale price has gone quiet, and test it honestly.

Nobody publishes a list of markets with proven price rings. So rings are planted in real prices, the way a burglar alarm
is tested with a staged break-in. The AI also studies harmless look-alikes (old prices sent again, a sudden drop, a rain
shock, a calm season) so that it learns the difference.

  trained on   real prices from 2014 to 2024, with rings and look-alikes planted
  tested on    real prices from 2025 and 2026, which it never saw
  and again    leaving one whole state out of training each time

Every number is produced here and written to web/public/data/validation.json. Same seed, same file.
"""
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

import screen as s

ROOT = Path(__file__).resolve().parent.parent
MODEL = ROOT / "data" / "model"
SEED = 20261213
DROP = 0.05
STRENGTH = {"weak": 0.5, "medium": 0.7, "strong": 0.9}   # how much of the normal movement the ring removes
OTHERS = 10          # compare a block with up to 10 blocks nearest in time, about a year
MAX_SPAN = 120       # 25 reports spread over more than 120 days say little about daily behaviour
REPEATED = 0.6       # this share of unchanged prices means the price is not being updated
NORMAL_PASS = 0.95   # the limit: 95 of 100 real periods stay below it
CLUE_GROUPS = {"steady": ["steady", "late", "tails", "skew"], "still": ["still", "swing", "run", "repeats", "levels"],
               "low": ["level", "off_level", "shift"], "follow": ["follow"], "other": ["calm"]}


class Block:
    """25 reports from one market, with the measurements of the real prices."""
    __slots__ = ("id", "state", "lp", "near", "moves", "dates", "step", "real", "others")

    def __init__(self, ident, state, frame):
        self.id, self.state, self.step = ident, state, s.price_steps(frame.price)
        self.lp, self.near, self.moves = frame.lp.to_numpy(), frame.near.to_numpy(), frame.near_move.to_numpy()
        self.dates = frame.date.to_numpy()
        self.real = s.measure(self.lp, self.near, self.moves)
        self.others = []

    def clues(self, lp=None, near=None, moves=None):
        if lp is None:
            return s.clues(self.real, self.others)
        return s.clues(s.measure(lp, self.near if near is None else near, self.moves if moves is None else moves), self.others)


def make_blocks(full, markets):
    """{market: [Block, ...]} for wholesale markets with enough history."""
    out = {}
    for ident, g in full.groupby("id"):
        if markets[ident]["kind"] != "wholesale":
            continue
        bs = [Block(ident, markets[ident]["state"], f) for f in s.blocks(g) if (f.date.iloc[-1] - f.date.iloc[0]).days <= MAX_SPAN]
        if len(bs) < s.MIN_BLOCKS:
            continue
        for i, b in enumerate(bs):
            near = sorted((j for j in range(len(bs)) if j != i), key=lambda j: (abs(j - i), j))[:OTHERS]
            b.others = [bs[j].real for j in near]
        out[ident] = bs
    return out


def snap(lp, step):
    """Round each planted price exactly like the real price it replaces."""
    return np.log(np.maximum(np.round(np.exp(lp) / step) * step, step))


def ring1(b, k, drop, start=0):
    """Copies the nearby price at a fixed discount (drop > 0, buyers) or premium (drop < 0, sellers)."""
    gap = b.lp - b.near
    new = b.near + gap.mean() - drop + (gap - gap.mean()) * (1 - k)
    return snap(np.where(np.arange(len(new)) >= start, new, b.lp), b.step)


def ring2(b, k, drop, start=0):
    """Holds one price while the nearby price moves."""
    new = b.lp.mean() - drop + (b.lp - b.lp.mean()) * (1 - k)
    return snap(np.where(np.arange(len(new)) >= start, new, b.lp), b.step)


def ring3(b, k, drop, start=0):
    """A ceiling: buyers agree never to pay more than a certain price. Good days disappear, bad days stay."""
    ceiling = np.quantile(b.lp, 0.75 - 0.7 * k)
    return snap(np.where(np.arange(len(b.lp)) >= start, np.minimum(b.lp, ceiling), b.lp), b.step)


def ring4(b, k, drop, start=0):
    """Drags its feet: the price follows the nearby price only slowly, at a discount."""
    slow = np.empty(len(b.near))
    slow[0] = b.near[0]
    for i in range(1, len(slow)):
        slow[i] = slow[i - 1] + (1 - k) * 0.5 * (b.near[i] - slow[i - 1])
    gap = b.lp - b.near
    new = slow + gap.mean() - drop + (gap - gap.mean()) * (1 - k)
    return snap(np.where(np.arange(len(new)) >= start, new, b.lp), b.step)


RINGS = {"ring1": ring1, "ring2": ring2, "ring3": ring3, "ring4": ring4}
WEIGHT = {"real": 2.0, "ring1": 1.5, "ring2": 0.75, "ring3": 0.75, "ring4": 0.75, "harmless": 1.0}   # chosen on 2014-2024 prices only


def resent(b, run):
    """Harmless: the same price is sent again for a few reports in a row."""
    return b.lp[(np.arange(len(b.lp)) // run) * run]


def drop_only(b, d):
    """Harmless: the price is lower or higher (quality, distance), but it moves as freely as before."""
    return snap(b.lp - d, b.step)


def shock(b, d, start, length):
    """Harmless: rain or a glut pushes the price down for some days, then it recovers."""
    dip = np.zeros(len(b.lp))
    dip[start:start + length] = np.sin(np.linspace(0.3, np.pi - 0.3, min(length, len(dip) - start)))
    return snap(b.lp - d * dip, b.step)


def calm(b, k):
    """Harmless: the whole area has a quiet season, so nearby prices calm down too."""
    near = b.near.mean() + (b.near - b.near.mean()) * (1 - k)
    return snap(near + (b.lp - b.near), b.step), near, b.moves * (1 - k)


def training_rows(bs, seed):
    """One market's lessons: its real blocks, every kind of planted ring, and four harmless look-alikes each."""
    rng = np.random.default_rng(seed)
    rows, kinds = [], []

    def add(clue_row, kind):
        rows.append([clue_row[c] for c in s.CLUE_NAMES]), kinds.append(kind)

    for b in bs:
        add(b.clues(), "real")
        for name, ring in RINGS.items():
            side = rng.choice([1, 1, -1])
            start = 0 if rng.random() < 0.6 else int(rng.integers(1, 12))
            add(b.clues(ring(b, rng.uniform(0.45, 0.95), side * rng.uniform(0.02, 0.10), start)), name)
        add(b.clues(resent(b, int(rng.integers(2, 7)))), "harmless")
        add(b.clues(drop_only(b, rng.uniform(-0.15, 0.15))), "harmless")
        add(b.clues(shock(b, rng.uniform(0.1, 0.35), int(rng.integers(0, 15)), int(rng.integers(4, 11)))), "harmless")
        add(b.clues(*calm(b, rng.uniform(0.3, 0.9))), "harmless")
    return np.array(rows), np.array(kinds)


def prepare(blocks):
    """Lessons for every market, made once and reused by every model below."""
    return {ident: training_rows(bs, SEED + n) for n, (ident, bs) in enumerate(sorted(blocks.items()))}


def fit(lessons, ids, seed=SEED, untaught=None):
    """Train on these markets. A kind of ring named in `untaught` is left out of the lessons."""
    x, kinds = (np.concatenate([lessons[i][k] for i in sorted(ids)]) for k in range(2))
    keep = kinds != untaught
    x, kinds = x[keep], kinds[keep]
    settings = {"objective": "binary", "learning_rate": 0.04, "num_leaves": 15, "min_child_samples": 60, "bagging_fraction": 0.8, "bagging_freq": 1,
                "feature_fraction": 0.7, "lambda_l2": 5, "seed": seed, "deterministic": True, "force_row_wise": True, "num_threads": 8, "verbose": -1}
    data = lgb.Dataset(pd.DataFrame(x, columns=s.CLUE_NAMES), np.isin(kinds, list(RINGS)).astype(int), weight=np.array([WEIGHT[k] for k in kinds]))
    return lgb.train(settings, data, num_boost_round=350)


def raw_score(model, rows):
    return model.predict(pd.DataFrame(rows)[s.CLUE_NAMES], raw_score=True)


def normal_scores(blocks, lessons, folds=5, untaught=None):
    """AI scores of untouched real blocks, each given by a model that never saw that market."""
    ids = sorted(blocks)
    np.random.default_rng(SEED).shuffle(ids)
    out = []
    for f in range(folds):
        held = set(ids[f::folds])
        model = fit(lessons, [i for i in ids if i not in held], SEED + f + 1, untaught)
        out.append(raw_score(model, [b.clues() for i in sorted(held) for b in blocks[i]]))
    return np.sort(np.concatenate(out))


def yardsticks(blocks):
    """Spread and limits for the two hand-written rules, from real blocks only."""
    rows = [b.clues() for bs in blocks.values() for b in bs]
    spread = s.clue_spread(rows)
    scores = pd.DataFrame([s.rule_scores(r, spread) for r in rows])
    return spread, {k: float(scores[k].quantile(NORMAL_PASS)) for k in ("old", "rule")}, np.sort(scores.old.to_numpy())


def test_cases(blocks, spread, rng):
    """Every test block as it is, with each ring planted, and with each harmless look-alike."""
    rows, meta = [], []
    for bs in blocks.values():
        for b in bs:
            side = int(rng.choice([1, -1]))
            cases = [("real", "", None), ("ring3", "medium", ring3(b, 0.7, DROP)), ("ring4", "medium", ring4(b, 0.7, side * DROP))]
            cases += [("ring1", n, ring1(b, k, side * DROP)) for n, k in STRENGTH.items()] + [("ring2", n, ring2(b, k, side * DROP)) for n, k in STRENGTH.items()]
            cases += [("resent", "", resent(b, 3)), ("drop", "", drop_only(b, 0.10)), ("shock", "", shock(b, 0.2, int(rng.integers(0, 15)), 8))]
            for kind, strength, lp in cases:
                clue_row = b.clues(lp)
                rows.append(clue_row)
                repeats = b.real["repeats"] if lp is None else float(np.mean(np.abs(np.diff(lp)) < 1e-9))
                meta.append({"id": b.id, "state": b.state, "kind": kind, "strength": strength, "repeated": repeats >= REPEATED, **s.rule_scores(clue_row, spread)})
    return pd.DataFrame(meta), pd.DataFrame(rows)[s.CLUE_NAMES]


def verdicts(t, limits):
    """What each method would say. Only our app has the "price not updated" label, which is the right answer for old prices sent again."""
    t = t.copy()
    t["old_hit"], t["rule_hit"] = t.old > limits["old"], t.rule > limits["rule"]
    t["ai_look"] = (t.ai > limits["ai"]) & ~t.repeated
    t["ai_hit"] = t.ai_look | t.repeated
    return t


def rate(t, column, rng, n=300):
    """Share of True, with the 95% range if we had picked a different set of markets."""
    if not len(t):
        return {"v": None, "lo": None, "hi": None}
    g = t.groupby("id")[column].agg(["sum", "size"]).to_numpy(dtype=float)
    pick = rng.integers(0, len(g), (n, len(g)))
    boots = g[pick, 0].sum(1) / g[pick, 1].sum(1)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"v": round(float(t[column].mean()), 4), "lo": round(float(lo), 4), "hi": round(float(hi), 4)}


def summary(t, name, rng):
    hit, wrong = {"old": ("old_hit", "old_hit"), "rule": ("rule_hit", "rule_hit"), "ai": ("ai_hit", "ai_look")}[name]
    medium = t[t.strength == "medium"]
    return {"ring1": rate(medium[medium.kind == "ring1"], hit, rng), "ring2": rate(medium[medium.kind == "ring2"], hit, rng),
            "innocent": rate(t[t.kind.isin(["resent", "drop", "shock"])], wrong, rng), "real": rate(t[t.kind == "real"], wrong, rng)}


def load():
    """(history blocks, live blocks), both measured the same way."""
    places = json.loads((ROOT / "data/clean/places.json").read_text(encoding="utf-8"))
    live_markets = json.loads((ROOT / "data/clean/markets.json").read_text(encoding="utf-8"))["markets"]
    live = s.add_nearby(pd.read_csv(ROOT / "data/clean/daily.csv.gz", parse_dates=["date"]), live_markets, places)
    old_markets = json.loads((ROOT / "data/history/markets.json").read_text(encoding="utf-8"))
    where = {m["place"]: places.get(m["place"]) or {"lat": m["lat"], "lon": m["lon"]} for m in old_markets.values()}
    old = s.add_nearby(pd.read_csv(ROOT / "data/history/onion_2014_2024.csv.gz", parse_dates=["date"]), old_markets, where)
    return make_blocks(old, old_markets), make_blocks(live, live_markets), live


def main():
    old, new, _ = load()
    count = lambda b: sum(map(len, b.values()))
    print(f"history: {len(old)} markets, {count(old)} blocks | 2025-26: {len(new)} markets, {count(new)} blocks", flush=True)
    rng = np.random.default_rng(SEED)

    lessons = prepare(old)
    model = fit(lessons, old)
    normal = normal_scores(old, lessons)
    spread, limits, old_normal = yardsticks(old)
    limits["ai"] = float(np.quantile(normal, NORMAL_PASS))
    cases, rows = test_cases(new, spread, rng)
    t = verdicts(cases.assign(ai=raw_score(model, rows)), limits)
    methods = [{"id": m, **summary(t, m, rng)} for m in ("old", "rule", "ai")]
    strength = {n: {k: rate(t[(t.strength == n) & (t.kind == k)], "ai_hit", rng) for k in ("ring1", "ring2")} for n in STRENGTH}

    # "Caught" means either label. This says which one, and how often each appears on untouched prices.
    medium = t[t.strength.isin(["medium", ""])]
    labels = {k: {"look": round(float(x.ai_look.mean()), 4), "repeat": round(float(x.repeated.mean()), 4)} for k, x in medium.groupby("kind")}

    by_state = []
    for state in sorted({b[0].state for b in [*old.values(), *new.values()]}):
        train = {i: b for i, b in old.items() if b[0].state != state}
        held = {f"{n}:{i}": b for n, part in (("old", old), ("new", new)) for i, b in part.items() if b[0].state == state}
        sp, lim, _ = yardsticks(train)
        lim["ai"] = float(np.quantile(normal_scores(train, lessons, 4), NORMAL_PASS))
        held_cases, held_rows = test_cases(held, sp, rng)
        ts = verdicts(held_cases.assign(ai=raw_score(fit(lessons, train), held_rows)), lim)
        by_state.append({"state": state, "blocks": count(held), "markets": len({b[0].id for b in held.values()}), **summary(ts, "ai", rng)})
        print(state, {k: v["v"] for k, v in by_state[-1].items() if isinstance(v, dict)}, flush=True)

    # The hardest question: would it spot a kind of ring nobody taught it?
    new_ring = {}
    for unseen in RINGS:
        lim = {**limits, "ai": float(np.quantile(normal_scores(old, lessons, 4, unseen), NORMAL_PASS))}
        tn = cases.assign(ai=raw_score(fit(lessons, old, untaught=unseen), rows))
        tn = verdicts(tn[(tn.kind == unseen) & (tn.strength == "medium")], lim)
        new_ring[unseen] = rate(tn, "ai_hit", rng)
    print("never-taught ring:", {k: v["v"] for k, v in new_ring.items()}, flush=True)

    contrib = np.abs(model.predict(pd.DataFrame([b.clues() for bs in new.values() for b in bs])[s.CLUE_NAMES], pred_contrib=True)[:, :-1]).mean(0)
    share = dict(zip(s.CLUE_NAMES, contrib / contrib.sum()))
    clue_share = [{"k": g, "share": round(float(sum(share[c] for c in cs)), 3)} for g, cs in CLUE_GROUPS.items()]

    MODEL.mkdir(parents=True, exist_ok=True)
    model.save_model(MODEL / "quiet.txt")
    (MODEL / "scale.json").write_text(json.dumps({"limits": limits, "spread": spread, "normal": np.quantile(normal, np.linspace(0, 1, 1001)).round(5).tolist(),
                                                  "oldNormal": np.quantile(old_normal, np.linspace(0, 1, 1001)).round(5).tolist()}), encoding="utf-8")
    result = {
        "blocks": count(new), "markets": len(new), "states": len({b[0].state for b in new.values()}), "limit": round(100 * NORMAL_PASS),
        "trained": {"blocks": count(old), "markets": len(old), "from": 2014, "to": 2024}, "drop": DROP,
        "methods": methods, "byState": by_state, "strength": strength, "newRing": new_ring, "labels": labels, "clues": clue_share,
    }
    (MODEL / "validation.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(pd.DataFrame([{"method": m["id"], **{k: m[k]["v"] for k in ("ring1", "ring2", "innocent", "real")}} for m in methods]).to_string(index=False))
    print("ceiling and foot-dragging rings:", {k: {m: f"{t[t.kind == k][c].mean():.0%}" for m, c in (("old", "old_hit"), ("rule", "rule_hit"), ("ai", "ai_hit"))} for k in ("ring3", "ring4")})
    print("strength", {n: (v["ring1"]["v"], v["ring2"]["v"]) for n, v in strength.items()}, "| clues", clue_share)
    # Fingerprint check: how round the prices are must not give a planted ring away.
    every = [b for bs in new.values() for b in bs]
    round50 = lambda lp: np.mean(np.abs(np.exp(lp) / 50 - np.round(np.exp(lp) / 50)) < 1e-6)
    print("prices that are multiples of 50: real", f"{np.mean([round50(b.lp) for b in every]):.0%}", "planted", f"{np.mean([round50(ring1(b, 0.7, DROP)) for b in every]):.0%}", f"{np.mean([round50(ring2(b, 0.7, DROP)) for b in every]):.0%}")
    for k in ("resent", "drop", "shock"):
        x = t[t.kind == k]
        print(f"{k}: wrongly 'look' {x.ai_look.mean():.1%}, 'not updated' {x.repeated.mean():.1%}")
    print("real blocks labelled 'not updated':", f"{t[t.kind == 'real'].repeated.mean():.1%}")


if __name__ == "__main__":
    main()
