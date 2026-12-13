"""The price screen itself. score.py and validate.py both use this file, so the app and the test can never drift apart.

A ring of buyers holds prices down and keeps them steady. So we look at blocks of 25 price reports and ask three things:
  steady_gap   does the gap to other mandis barely move?      (low = unusual)
  small_moves  does the price change less than usual, next to changes elsewhere on the same days?   (low = unusual)
  low_level    is the price low next to other mandis?          (low = unusual)
Each block is judged only against the same mandi's other blocks.
"""
import numpy as np
import pandas as pd

BLOCK = 25        # price reports per block
MIN_BLOCKS = 5    # the block being judged plus at least 4 others
MIN_PEERS = 5     # other mandis needed for a fair "typical price" that day
FALSE_FLAG = 0.05
MEASURES = ["steady_gap", "small_moves", "low_level", "raw_variation"]


def add_reference(daily):
    """Adds, for each mandi and day, what the OTHER mandis did:
      log_typical   their median price that day          gap = log(price / typical)
      typical_move  how much their prices changed, on average, since their last report
    Comparing moves with other mandis matters: in a calm season every price is quiet, and that is not suspicious.
    """
    wide = np.log(daily.pivot(index="date", columns="id", values="price"))
    typical = pd.DataFrame({m: wide.drop(columns=m).median(axis=1) for m in wide})
    peers = pd.DataFrame({m: wide.drop(columns=m).notna().sum(axis=1) for m in wide})
    typical = typical.where(peers >= MIN_PEERS)
    long = typical.stack().rename("log_typical").reset_index()
    long.columns = ["date", "id", "log_typical"]
    out = daily.merge(long, on=["date", "id"], how="left").sort_values(["id", "date"])
    out["gap"] = np.log(out.price) - out.log_typical

    out["move"] = np.log(out.price).groupby(out.id).diff().abs().clip(upper=0.5)
    by_day = out.groupby("date").move
    total, count, own = by_day.transform("sum"), by_day.transform("count"), out.move.fillna(0)
    out["typical_move"] = (total - own) / (count - out.move.notna()).where(lambda n: n >= MIN_PEERS)
    return out


def measure(log_price, gap, typical_move):
    """The raw numbers for one block."""
    price = np.exp(log_price)
    own, others = float(np.mean(np.abs(np.diff(log_price)))), float(np.mean(typical_move))
    return {"steady_gap": float(np.std(gap)), "small_moves": own / others, "own_move": own, "typical_move": others,
            "low_level": float(np.mean(gap)), "raw_variation": float(np.std(price) / np.mean(price))}


def blocks(frame):
    """Cut one mandi's history into blocks, counting back from its newest report."""
    f = frame.dropna(subset=["gap", "typical_move"]).sort_values("date")
    n = len(f) // BLOCK
    f = f.iloc[len(f) - n * BLOCK:]
    return [f.iloc[i * BLOCK:(i + 1) * BLOCK] for i in range(n)]


def shift(block, others):
    """How far a block sits below the same mandi's other blocks, for each measure. Positive = lower = more unusual.

    Measures that cannot be negative are compared as ratios (logs), so "half the usual" means the same for every mandi.
    """
    def scale(m, value):
        return value if m == "low_level" else np.log(max(value, 1e-3))

    return {m: float(np.median([scale(m, o[m]) for o in others]) - scale(m, block[m])) for m in MEASURES}


def shifts(measured):
    """Every real block against its own mandi's other blocks. measured: {mandi: [measure() dict, ...]}"""
    return {m: [shift(b, bs[:i] + bs[i + 1:]) for i, b in enumerate(bs)] for m, bs in measured.items()}


def normal_spread(all_shifts):
    """How much real blocks normally vary, pooled over all mandis. One mandi alone has too few blocks to tell."""
    out = {}
    for m in MEASURES:
        x = np.array([z[m] for zs in all_shifts.values() for z in zs])
        out[m] = float(1.4826 * np.median(np.abs(x - np.median(x))))
    return out


def judge(moved, spread):
    """Turn shifts into comparable scores and combine them. Higher = more unusual."""
    z = {m: float(np.clip(moved[m] / spread[m], -4, 6)) for m in MEASURES}
    z["either"] = max(z["steady_gap"], z["small_moves"])
    z["full"] = z["either"] + 0.5 * z["low_level"]
    return z


def cut_off(scores, screen="full"):
    """The score that only 5% of real blocks pass. scores: {mandi: [judge() dict, ...]}"""
    return float(np.quantile([z[screen] for zs in scores.values() for z in zs], 1 - FALSE_FLAG))
