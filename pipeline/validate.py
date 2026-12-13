"""Planted-ring test: hide fake buyer rings in real prices, then count how many each screen finds.

The screen was designed using only the mandis in DESIGN. The results reported here come only from the other mandis,
which the design never saw. Nothing planted is ever shown as a real result. Run twice and you get the same file.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

import screen as s

ROOT = Path(__file__).resolve().parent.parent
SEED = 20261213
# The first 8 mandis to finish downloading, used while choosing how to combine the three questions.
DESIGN = {"akola", "bhusaval", "kolhapur", "lasalgaon", "pimpalgaon", "pune-manjri", "solapur", "yeola"}
DROP = 0.05
TIGHTNESS = [0.5, 0.7, 0.9]
SCREENS = {"raw_variation": "Raw price variation", "steady_gap": "Steady gap to other mandis",
           "either": "Steady gap or small moves", "full": "MandiScreen (all three)"}
NOTE = ("These rings were planted by us. The test shows what the screen can notice. "
        "It does not show that any real mandi is colluding.")


def round5(log_price):
    return np.log(np.maximum(np.round(np.exp(log_price) / 5) * 5, 5))


def trend_ring(lp, gap, k):
    """Prices follow the market, but inside a tight band 5% lower."""
    new = (lp - gap) + gap.mean() - DROP + (gap - gap.mean()) * (1 - k)
    return round5(new)


def fixed_ring(lp, gap, k):
    """Traders hold the price itself nearly still, 5% lower."""
    return round5(lp.mean() - DROP + (lp - lp.mean()) * (1 - k))


def lazy(lp, gap, k):
    """Harmless: an honest mandi re-sends the same price for 3 reports in a row."""
    return lp[(np.arange(len(lp)) // 3) * 3]


def usable(daily, quality):
    """Real blocks from mandis whose data is good enough to judge."""
    out = {}
    for key, g in daily.groupby("id"):
        if quality[key]["label"] != "ok":
            continue
        bs = s.blocks(g)
        if len(bs) >= s.MIN_BLOCKS:
            out[key] = [(np.log(b.price.values), b.gap.values, b.typical_move.values) for b in bs]
    return out


def run(real):
    """Score every real block and its planted copies. Returns a table and the cut-off each screen uses."""
    measured = {m: [s.measure(*b) for b in bs] for m, bs in real.items()}
    moved = s.shifts(measured)
    spread = s.normal_spread(moved)
    scores = {m: [s.judge(z, spread) for z in zs] for m, zs in moved.items()}
    cuts = {name: s.cut_off(scores, name) for name in SCREENS}
    rows = [{"m": m, "kind": "real", "k": 0, **z} for m, zs in scores.items() for z in zs]
    plans = [("trend", trend_ring, k) for k in TIGHTNESS] + [("fixed", fixed_ring, k) for k in TIGHTNESS] + [("lazy", lazy, 0)]
    for m, bs in real.items():
        for i, (lp, gap, moves) in enumerate(bs):
            others = measured[m][:i] + measured[m][i + 1:]
            for kind, make, k in plans:
                new = make(lp, gap, k)
                planted = s.measure(new, new - (lp - gap), moves)
                rows.append({"m": m, "kind": kind, "k": k, **s.judge(s.shift(planted, others), spread)})
    return pd.DataFrame(rows), cuts


def rates(t, cuts):
    """Share flagged, for each screen and each kind of block."""
    return {(name, kind, k): hit for name in SCREENS
            for (kind, k), hit in (t[name] > cuts[name]).groupby([t.kind, t.k]).mean().items()}


def example(daily, real, cuts, mandi="lasalgaon"):
    """One real block and the same block with each ring planted, scored by the real screen. Used by the "plant a ring" demo."""
    measured = {m: [s.measure(*b) for b in bs] for m, bs in real.items()}
    spread = s.normal_spread(s.shifts(measured))
    dates = s.blocks(daily[daily.id == mandi])[-1].date
    lp, gap, moves = real[mandi][-1]

    def case(new):
        z = s.judge(s.shift(s.measure(new, new - (lp - gap), moves), measured[mandi][:-1]), spread)
        return {"p": [round(float(x)) for x in np.exp(new)], "full": round(z["full"], 2), "raw": round(z["raw_variation"], 2)}

    return {"mandi": mandi, "d": [str(d.date()) for d in dates], "typical": [round(float(x)) for x in np.exp(lp - gap)],
            "limit": {"full": round(cuts["full"], 2), "raw": round(cuts["raw_variation"], 2)},
            "cases": {"real": case(lp), "trend": case(trend_ring(lp, gap, 0.7)), "fixed": case(fixed_ring(lp, gap, 0.7))}}


def main():
    daily = s.add_reference(pd.read_csv(ROOT / "data/clean/daily.csv", parse_dates=["date"]))
    quality = json.loads((ROOT / "data/clean/quality.json").read_text(encoding="utf-8"))["mandis"]
    real = usable(daily, quality)
    everything, cuts = run(real)
    unseen = everything[~everything.m.isin(DESIGN)]
    t = unseen if unseen.m.nunique() >= 10 else everything
    point = rates(t, cuts)

    rng = np.random.default_rng(SEED)
    parts = {m: g for m, g in t.groupby("m")}
    names = sorted(parts)
    boots = [rates(pd.concat([parts[m] for m in rng.choice(names, len(names))]), cuts) for _ in range(300)]

    def cell(name, kind, k):
        lo, hi = np.percentile([b[(name, kind, k)] for b in boots], [2.5, 97.5])
        return {"rate": round(float(point[(name, kind, k)]), 3), "low": round(float(lo), 3), "high": round(float(hi), 3)}

    result = {
        "note": NOTE, "mandis": len(names), "unseen": t is unseen, "designMandis": len(DESIGN), "blocks": int((t.kind == "real").sum()), "reportsPerBlock": s.BLOCK,
        "priceDrop": DROP, "falseFlagTarget": s.FALSE_FLAG, "tightness": TIGHTNESS,
        "screens": [{"id": n, "name": label,
                     "trend": {str(int(k * 100)): cell(n, "trend", k) for k in TIGHTNESS},
                     "fixed": {str(int(k * 100)): cell(n, "fixed", k) for k in TIGHTNESS},
                     "lazy": cell(n, "lazy", 0), "real": cell(n, "real", 0)} for n, label in SCREENS.items()],
    }
    out = ROOT / "web/public/data"
    out.mkdir(parents=True, exist_ok=True)
    (out / "validation.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    (out / "example.json").write_text(json.dumps(example(daily, real, cuts), separators=(",", ":")), encoding="utf-8")
    print(f"{result['mandis']} mandis{' the design never saw' if result['unseen'] else ''}, {result['blocks']} real blocks")
    print(f"{'':30}" + "".join(f"trend{int(k*100):>3} " for k in TIGHTNESS) + "".join(f"fixed{int(k*100):>3} " for k in TIGHTNESS) + " lazy     real")
    for r in result["screens"]:
        print(f"{r['name']:30}" + "".join(f"{v['rate']:>7.0%}  " for v in [*r["trend"].values(), *r["fixed"].values(), r["lazy"], r["real"]]))


if __name__ == "__main__":
    main()
