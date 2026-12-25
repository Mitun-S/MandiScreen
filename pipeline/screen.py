"""The measurements behind the "has the price gone quiet?" check: nearby-market prices, price steps and block
measures. features.py builds the model inputs from these, so the app and the evaluation can never drift apart.

A ring (buyers or sellers who secretly agree on a price) leaves two marks: the price stops moving freely, and it sits
lower or higher than it should. So each market's history is cut into blocks of 25 price reports, and every block is
compared with two things: the nearest markets on the same days, and the same market's other blocks.
"""
import math

import numpy as np
import pandas as pd

BLOCK = 25         # price reports per block
MIN_BLOCKS = 5     # the block being judged plus at least 4 others
NEAREST = 15       # nearest markets used for the "nearby price"
MIN_NEAR = 5       # fewer than this and the day has no comparison
MAX_KM = 400       # never compare with markets farther than this
OWN_STATE = 8      # usually this many reports a day from the market's own state? Then compare inside the state only


def km(a, b):
    rad = math.pi / 180
    h = math.sin((b[0] - a[0]) * rad / 2) ** 2 + math.cos(a[0] * rad) * math.cos(b[0] * rad) * math.sin((b[1] - a[1]) * rad / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def add_nearby(daily, markets, places):
    """For every market and day, what the nearest markets of the same kind and onion type did:
      near       their middle price             gap = log(price / near)
      near_move  how much their prices changed, on average, since their previous report
      near_count, near_km  how many there were, and how far the farthest is

    Kerala trucks its onions in, so they always cost more there than in Karnataka next door. A market is therefore compared
    inside its own state, unless that state has too few markets. Then the nearest markets of any state are used. On a quiet
    day with fewer than 5 reports from its own state, the nearest others make up the 5.
    """
    daily = daily.sort_values(["id", "date"], ignore_index=True)
    daily["lp"] = np.log(daily.price)
    daily["move"] = daily.groupby("id").lp.diff().abs().clip(upper=0.5)
    price = daily.pivot(index="date", columns="id", values="lp")
    move = daily.pivot(index="date", columns="id", values="move")
    out = []
    ids = list(price.columns)
    for me in ids:
        m = markets[me]
        here = places.get(m["place"])
        peers = [i for i in ids if markets[i]["place"] != m["place"] and markets[i]["kind"] == m["kind"] and markets[i]["onion"] == m["onion"]]
        if here:
            far = {i: km((here["lat"], here["lon"]), (places[markets[i]["place"]]["lat"], places[markets[i]["place"]]["lon"]))
                   for i in peers if places.get(markets[i]["place"])}
            peers = sorted((i for i in far if far[i] <= MAX_KM), key=lambda i: far[i])
        else:
            far, peers = {}, [i for i in peers if markets[i]["state"] == m["state"]]
        days = price.index[price[me].notna()]
        own = [i for i in peers if markets[i]["state"] == m["state"]]
        own_first = bool(own) and price.loc[days, own].notna().sum(1).median() >= OWN_STATE
        if own_first:
            peers = own + [i for i in peers if markets[i]["state"] != m["state"]]
        frame = pd.DataFrame({"id": me, "date": days, "near": np.nan, "near_move": np.nan, "near_count": 0, "near_km": np.nan})
        if len(peers) >= MIN_NEAR:
            p = price.loc[days, peers].to_numpy()
            used = ~np.isnan(p)
            if own_first:
                home = used[:, :len(own)].copy()
                home &= np.cumsum(home, axis=1) <= NEAREST
                rest = used[:, len(own):].copy()
                rest &= np.cumsum(rest, axis=1) <= np.maximum(MIN_NEAR - home.sum(1), 0)[:, None]
                used = np.hstack([home, rest])
            else:
                used &= np.cumsum(used, axis=1) <= NEAREST  # only the 15 nearest that reported that day
            count = used.sum(1)
            enough = count >= MIN_NEAR
            p = np.where(used, p, np.nan)[enough]
            v = np.where(used, move.loc[days, peers].to_numpy(), np.nan)[enough]
            if enough.any():
                moved = (~np.isnan(v)).sum(1)
                frame.loc[enough, "near"] = np.nanmedian(p, axis=1)
                frame.loc[enough, "near_move"] = np.where(moved >= MIN_NEAR, np.nansum(v, axis=1) / np.maximum(moved, 1), np.nan)
                distance = np.array([far.get(i, 0.0) for i in peers])
                frame.loc[enough, "near_km"] = np.where(used[enough], distance, -1.0).max(1)
            frame["near_count"] = count
        out.append(frame)
    full = daily.merge(pd.concat(out, ignore_index=True), on=["id", "date"], how="left")
    full["gap"] = full.lp - full.near
    return full


def price_steps(prices):
    """How round each real price is: 2,400 -> 100, 2,450 -> 50, 2,151 -> 1.

    A planted price is rounded exactly like the real price it replaces. Otherwise the AI could spot our rounding instead of
    the ring, which is the mistake our first version made.
    """
    p = np.round(np.asarray(prices, dtype=float), 2)
    steps = np.ones(len(p))
    for step in (5, 10, 25, 50, 100):
        steps[np.abs(p / step - np.round(p / step)) < 1e-6] = step
    return steps


def blocks(frame):
    """Cut one market's history into blocks, counting back from its newest report."""
    f = frame.dropna(subset=["gap", "near_move"]).sort_values("date")
    n = len(f) // BLOCK
    f = f.iloc[len(f) - n * BLOCK:]
    return [f.iloc[i * BLOCK:(i + 1) * BLOCK] for i in range(n)]


def longest_run(x):
    best = run = 1
    for same in np.diff(x) == 0:
        run = run + 1 if same else 1
        best = max(best, run)
    return best


def measure(lp, near, near_move):
    """The raw numbers for one block of 25 reports. lp and near are log prices."""
    gap, own = lp - near, np.diff(lp)
    moves, others = float(np.mean(np.abs(own))), float(np.mean(near_move))
    centred = gap - gap.mean()
    sd = float(np.std(gap))
    half = len(lp) // 2
    spread = float(np.var(near))
    return {
        "steady": math.log(sd + 1e-3),                                   # how much the gap to nearby markets moves
        "still": math.log(moves + 1e-3) - math.log(others + 1e-3),       # own movement against nearby movement
        "level": float(np.mean(gap)),                                    # how low or high it sits
        "swing": math.log(float(np.std(lp)) + 1e-3),                     # raw price variation: the classic cartel screen
        "follow": float(np.mean((lp - lp.mean()) * (near - near.mean())) / (spread + 1e-4)),  # does it follow the nearby price?
        "repeats": float(np.mean(np.abs(own) < 1e-9)),                   # share of prices identical to the one before
        "levels": len(np.unique(np.round(lp, 6))) / len(lp),             # different prices used
        "run": longest_run(np.round(lp, 6)) / len(lp),                   # longest stretch of one price
        "skew": float(np.mean(centred ** 3) / (sd ** 3 + 1e-6)),
        "tails": float(np.mean(centred ** 4) / (sd ** 4 + 1e-6)),
        "late": math.log(float(np.std(gap[half:])) + 1e-3) - math.log(float(np.std(gap[:half])) + 1e-3),  # did it go quiet part-way?
        "shift": float(np.mean(gap[half:]) - np.mean(gap[:half])),
        "calm": math.log(float(np.std(near)) + 1e-3),                    # is the whole area calm?
    }


# Each clue is "this block against the same market's other blocks", so every market is judged by its own habits.
CLUES = ["steady", "still", "level", "swing", "follow", "repeats", "levels", "run", "skew", "tails", "late", "shift", "calm"]
CLUE_NAMES = CLUES + ["off_level"]


def clues(block, others):
    """One row of input for the AI: how this block differs from the same market's other blocks."""
    row = {c: block[c] - float(np.median([o[c] for o in others])) for c in CLUES}
    row["off_level"] = abs(row["level"])
    return row


def clue_spread(rows):
    """How much real blocks normally differ from the same market's other blocks, pooled over all markets."""
    t = pd.DataFrame(rows)
    return {k: float(1.4826 * np.median(np.abs(t[k] - t[k].median())) + 1e-9) for k in ("steady", "still", "swing", "level")}


def rule_scores(row, spread):
    """The hand-written rules the AI has to beat: the classic cartel screen, and our own first version."""
    z = {k: float(np.clip(-row[k] / spread[k], -4, 6)) for k in ("steady", "still", "swing")}
    away = float(np.clip(row["off_level"] / spread["level"], 0, 6))
    return {"old": z["swing"], "rule": max(z["steady"], z["still"]) + 0.5 * away}
