"""Kurnool, 2021: what does the AI say about a market where an official spoke of collusion?

On 11 August 2021 the secretary of Kurnool's market yard told Deccan Chronicle that traders and agents usually collude
to fix low onion prices under the manual sale system. No court or competition authority has made any finding.

What this shows
  The AI is trained again WITHOUT any Andhra Pradesh market, so Kurnool was never in its lessons, and its limit is set
  from the training markets only (the same way model.main() does it for each held-out state). Every Kurnool block of
  25 reports from 2014 to 2024 is then scored, and the labels are compared with Kurnool's own other years and with the
  other AP wholesale markets, judged by the same model.

What this cannot show
  Whether anyone colluded. A "look" label only means the price moved unlike the market's own habits and its
  neighbours; "repeat" means the price was not being updated. No label proves or rules out a ring. A quiet result does
  not clear the market either: a ring that lowers prices without making them move differently leaves no mark here.
  The newspaper quote describes a habit ("usually"), not a dated event, so there is no exact window to test.

Writes data/model/case_kurnool.json.
"""
import json

import numpy as np
import pandas as pd

import model as m

ME, STATE = "ap-kurnool", "AP"
CLAIM = {"date": "2021-08-11", "source": "Deccan Chronicle",
         "url": "https://www.deccanchronicle.com/nation/in-other-news/100821/onion-traders-make-farmers-cry-in-kurnool.html"}
AROUND = (pd.Timestamp("2021-06-01"), pd.Timestamp("2021-10-31"))
SERIES = (pd.Timestamp("2021-05-01"), pd.Timestamp("2021-11-30"))


def judge(bs, mdl, normal, limit):
    """Dates, score as a percentile of normal real blocks (0-100), and the label, for each block."""
    raw = m.raw_score(mdl, [b.clues() for b in bs])
    out = []
    for b, r in zip(bs, raw):
        label = "repeat" if b.real["repeats"] >= m.REPEATED else "look" if r > limit else "normal"
        out.append({"from": str(pd.Timestamp(b.dates[0]).date()), "to": str(pd.Timestamp(b.dates[-1]).date()),
                    "score": round(100 * float(np.searchsorted(normal, r)) / len(normal), 1), "label": label})
    return out


def shares(rows):
    n = len(rows)
    return {k: round(sum(r["label"] == k for r in rows) / n, 4) if n else None for k in ("look", "repeat")} | {"n": n}


def overlaps(r, lo, hi):
    return pd.Timestamp(r["from"]) <= hi and pd.Timestamp(r["to"]) >= lo


def main():
    old, _, _ = m.load()
    train = {i: bs for i, bs in old.items() if bs[0].state != STATE}
    others = {i: bs for i, bs in old.items() if bs[0].state == STATE and i != ME}
    print(f"trained on {len(train)} markets outside {STATE}; AP wholesale markets with blocks: {sorted([ME, *others])}", flush=True)

    lessons = m.prepare(train)
    mdl = m.fit(lessons, train)
    normal = m.normal_scores(train, lessons, 4)                   # as main() does for a held-out state
    limit = float(np.quantile(normal, m.NORMAL_PASS))

    mine = judge(old[ME], mdl, normal, limit)
    rest = [r for bs in others.values() for r in judge(bs, mdl, normal, limit)]
    around = [r for r in mine if overlaps(r, *AROUND)]
    in2021 = [r for r in mine if overlaps(r, pd.Timestamp("2021-01-01"), pd.Timestamp("2021-12-31"))]

    # Price per report, May to November 2021, rupees per 100 kg. Nearby price only where the block data has one.
    raw = pd.read_csv(m.ROOT / "data/history/onion_2014_2024.csv.gz", parse_dates=["date"])
    raw = raw[(raw.id == ME) & raw.date.between(*SERIES)].sort_values("date")
    near = {pd.Timestamp(d): float(np.exp(n)) for b in old[ME] for d, n in zip(b.dates, b.near)}
    series = {"d": [str(d.date()) for d in raw.date], "p": [round(float(p)) for p in raw.price],
              "n": [round(near[d]) if d in near else None for d in raw.date]}

    result = {"market": "Kurnool", "claim": CLAIM, "trainedWithout": STATE, "limitPercentile": round(100 * m.NORMAL_PASS),
              "blocks": mine, "around": {"from": str(AROUND[0].date()), "to": str(AROUND[1].date()), "blocks": around,
                                         "anyFlag": any(r["label"] != "normal" for r in around)},
              "shares": {"kurnool": shares(mine), "kurnool2021": shares(in2021), "otherAP": shares(rest)}, "series": series}
    (m.MODEL / "case_kurnool.json").write_text(json.dumps(result, indent=1), encoding="utf-8")

    print(pd.DataFrame(mine).to_string(index=False))
    print("\naround Jun-Oct 2021:", around)
    print("shares:", result["shares"])
    print(f"series: {len(series['d'])} reports, {sum(v is None for v in series['n'])} without a nearby price")


if __name__ == "__main__":
    main()
