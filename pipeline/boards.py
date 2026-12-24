"""Is the price board at a farmers' market up to date?

At an Uzhavar Sandhai or Rythu Bazar nobody bids. Officials and farmers' representatives post a price each morning, worked
out from the wholesale rate. So looking for a buyers' ring there would be wrong. What can go wrong is simpler: the board is
not changed while the market moves, and the farmer sells at an old price.

The rule is simple on purpose: the same price for 4 reports or more, while the 15 nearest boards moved by 8% or more and left
this board behind. If they went down, it must now be dearer than they are; if they went up, cheaper.

The test uses real history only. Each time a board fell out of date by this rule, we look at what it did when it was finally
changed. If the rule is right, the board should move the way the nearby boards had gone.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import screen as s

ROOT = Path(__file__).resolve().parent.parent
SAME = 4          # reports in a row with the same price
LIMIT = 8.0       # percent the nearby boards must have moved since this one last changed
MIN_REPORTS = 40


def runs(g):
    """For one board: how long the price has been the same, and how far nearby prices have moved since it last changed."""
    g = g.sort_values("date").reset_index(drop=True)
    changed = g.lp.diff().abs().fillna(1) > 1e-9
    run = changed.cumsum()
    g["same"] = g.groupby(run).cumcount() + 1
    start = g.groupby(run).near.transform("first")
    g["drift"] = np.expm1(g.near - start) * 100
    g["old"] = (g.same >= SAME) & (g.drift.abs() >= LIMIT) & (np.sign(g.gap) == -np.sign(g.drift))
    g["run"] = run
    return g


def episodes(g):
    """Every time this board fell out of date and was later changed: which way it moved, against which way nearby had gone."""
    out = []
    for run, r in g.groupby("run"):
        if not r.old.any() or run == g.run.iloc[-1]:
            continue
        nxt = r.index[-1] + 1
        before, after = g.loc[nxt - 1], g.loc[nxt]
        drift = before.drift      # what was known the day before the change
        if np.isnan(drift) or abs(drift) < 1:
            continue
        first = r[r.old].iloc[0]
        out.append({"id": g.id.iloc[0], "right": np.sign(after.lp - before.lp) == np.sign(drift), "drift": drift, "jump": np.expm1(after.lp - before.lp) * 100,
                    "reports": int(r.same.iloc[-1]), "date": first.date})
    return out


def ordinary_changes(boards):
    """The same question for changes that followed no warning: how often does a board move the way nearby boards went?"""
    out = []
    for g in boards.values():
        c = g[(g.same == 1) & (g.index > 0)]
        prev = g.loc[c.index - 1]
        counts = prev.near.notna().to_numpy() & c.near.notna().to_numpy() & ~prev.old.to_numpy() & (prev.drift.abs() > 1).to_numpy()
        out.append((np.sign(c.lp.to_numpy() - prev.lp.to_numpy()) == np.sign(prev.drift.to_numpy()))[counts])
    return np.concatenate(out) if out else np.array([])


def near_share(g):
    """How often this market had neighbours to compare with in the year up to its newest price. Older years say nothing about today."""
    return float(g.near[g.date > g.date.max() - pd.Timedelta(days=365)].notna().mean())


def judge_all(full, markets):
    full = full[full.id.map(lambda i: markets[i]["kind"] == "farmers")]
    return {i: runs(g) for i, g in full.groupby("id") if len(g) >= MIN_REPORTS and near_share(g) > 0.5}


def main():
    from ml_stats import market_rate
    places = json.loads((ROOT / "data/clean/places.json").read_text(encoding="utf-8"))
    markets = json.loads((ROOT / "data/clean/markets.json").read_text(encoding="utf-8"))["markets"]
    full = s.add_nearby(pd.read_csv(ROOT / "data/clean/daily.csv.gz", parse_dates=["date"]), markets, places)
    boards = judge_all(full, markets)
    newest = full.date.max()
    e = pd.DataFrame([x for g in boards.values() for x in episodes(g)])
    now = {i: g.iloc[-1] for i, g in boards.items() if (newest - g.date.iloc[-1]).days <= 7}
    old_days = np.concatenate([g.old.to_numpy() for g in boards.values()])
    result = {"markets": len(boards), "reports": int(sum(map(len, boards.values()))), "episodes": len(e), "right": market_rate(e["right"].to_numpy(), e["id"].to_numpy()),
              "shareOfReports": round(float(old_days.mean()), 4), "now": int(sum(r.old for r in now.values())), "checkedNow": len(now)}
    ordinary = ordinary_changes(boards)
    result["ordinary"], result["ordinaryChanges"] = round(float(ordinary.mean()), 4), len(ordinary)
    (ROOT / "data/model").mkdir(parents=True, exist_ok=True)
    (ROOT / "data/model/boards.json").write_text(json.dumps(result, indent=1), encoding="utf-8", newline="\n")
    print(result)
    if len(e):
        big = e[e.drift.abs() >= LIMIT]
        print("all next changes right:", f"{e.right.mean():.0%}", "| while still 8%+ out:", f"{big.right.mean():.0%} of {len(big)}", "| nearby up:", f"{e[e.drift > 0].right.mean():.0%} of {(e.drift > 0).sum()}",
              "| nearby down:", f"{e[e.drift < 0].right.mean():.0%} of {(e.drift < 0).sum()}", "| median jump", round(float(e.jump.abs().median()), 1), "%")
    for i, r in sorted(now.items(), key=lambda kv: -abs(kv[1].drift) if kv[1].old else 0)[:8]:
        if r.old:
            print("  now:", markets[i]["name"], markets[i]["district"], "Rs", r.price, f"same for {r.same} reports, nearby moved {r.drift:+.0f}%")


if __name__ == "__main__":
    main()
