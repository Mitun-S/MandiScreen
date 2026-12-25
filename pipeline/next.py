"""Sell today or wait? What really happened next, the last times a market's price was this unusual.

Not a forecast. For every day we only use what was known that day: the price counts as unusually low when the gap to
nearby markets is lower than on 90% of the market's EARLIER days (and at least 3% below nearby). Then we look at the
first price reported 3 to 10 days later. A run of low days counts once, from its first day.

The same is measured for all markets together, next to ordinary days, so anyone can see whether "low" really tends to
be followed by a rise. Unusually high prices are measured the same way, for buyers.
"""
from typing import Any

import numpy as np
import pandas as pd

MIN_PAST = 30      # earlier days needed before a day can be called unusual
AHEAD = (3, 10)    # look at the first price reported this many days later
MIN_CASES = 5      # fewer past cases than this, and we use the market's state instead


def cases(g):
    """Every day of one market with: was it unusually low or high, and the price change a few days later."""
    g = g.dropna(subset=["gap"]).sort_values("date").reset_index(drop=True)
    gap, price, days = g.gap.to_numpy(), g.price.to_numpy(), g.date.to_numpy().astype("datetime64[D]").astype(int)
    out = []
    for t in range(MIN_PAST, len(g)):
        rank = float(np.mean(gap[:t] > gap[t]))                 # share of earlier days with a higher gap
        later = np.nonzero((days > days[t] + AHEAD[0] - 1) & (days <= days[t] + AHEAD[1]))[0]
        change = float(price[later[0]] / price[t] - 1) * 100 if len(later) else np.nan
        kind = "low" if rank >= 0.9 and gap[t] <= np.log(0.97) else "high" if rank <= 0.1 and gap[t] >= np.log(1.03) else "usual"
        out.append({"id": g.id.iloc[0], "date": g.date.iloc[t], "kind": kind, "change": change})
    found = pd.DataFrame(out)
    if len(found):
        found["first"] = found.kind != found.kind.shift()                    # a run of unusual days counts once
    return found


def summary(t, kind):
    """{n, better, median}: how many past cases, how many moved in the seller's or buyer's favour, and the middle change."""
    x = t[(t.kind == kind) & t["first"] & t.change.notna()]
    better = (x.change > 0) if kind == "low" else (x.change < 0)
    return {"n": int(len(x)), "better": int(better.sum()), "median": round(float(x.change.median()), 1) if len(x) else None}


def build(full, markets):
    """Per-market answers for today's unusual prices, and the overall check for validation.json."""
    every = pd.concat([cases(g) for _, g in full.groupby("id")], ignore_index=True)
    if every.empty:                                   # no market has 30 earlier days yet
        return {}, {"low": None, "high": None, "ahead": list(AHEAD)}
    every["state"] = every.id.map(lambda i: markets[i]["state"])
    every["kindOfMarket"] = every.id.map(lambda i: markets[i]["kind"])
    ordinary = every[every.change.notna()]
    check: dict[str, Any] = {k: {**summary(every, k), "ordinary": round(float(((ordinary.change > 0) if k == "low" else (ordinary.change < 0)).mean()), 3)} for k in ("low", "high")}
    check["ahead"] = list(AHEAD)
    per = {}
    for ident, t in every.groupby("id"):
        m = markets[ident]
        for kind in ("low", "high"):
            own = summary(t, kind)
            if own["n"] >= MIN_CASES:
                per[(ident, kind)] = {**own, "from": "market"}
            else:
                pool = every[(every.state == m["state"]) & (every.kindOfMarket == m["kind"])]
                per[(ident, kind)] = {**summary(pool, kind), "from": "state"}
    return per, check


if __name__ == "__main__":
    import json
    from pathlib import Path

    import screen as s
    ROOT = Path(__file__).resolve().parent.parent
    markets = json.loads((ROOT / "data/clean/markets.json").read_text(encoding="utf-8"))["markets"]
    places = json.loads((ROOT / "data/clean/places.json").read_text(encoding="utf-8"))
    full = s.add_nearby(pd.read_csv(ROOT / "data/clean/daily.csv.gz", parse_dates=["date"]), markets, places)
    per, check = build(full, markets)
    print(json.dumps(check))
    for k in ("tn-needamangalam", "tn-vadalur", "mh-lasalgaon", "ka-bengaluru"):
        print(k, per.get((k, "low")), per.get((k, "high")))
