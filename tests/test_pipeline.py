"""Run with: python -m unittest discover tests"""
import json
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import clean  # noqa: E402
import screen as s  # noqa: E402
import validate  # noqa: E402


def made_up_market(mandis=8, days=200, seed=1):
    """Made-up prices for testing the maths only. Never used in the app."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2025-01-01", periods=days)
    trend = np.cumsum(rng.normal(0, 0.03, days)) + np.log(2000)
    rows = [{"id": f"m{i}", "date": d, "price": float(np.exp(trend[t] + rng.normal(0, 0.06)))}
            for i in range(mandis) for t, d in enumerate(dates)]
    return s.add_reference(pd.DataFrame(rows))


def row(**change):
    base = {"Arrival_Date": "01/02/2026", "Market": "A", "District": "D", "State": "Maharashtra", "Commodity_Code": 23,
            "Variety": "Red", "Grade": "FAQ", "Min_Price": 1000, "Max_Price": 2000, "Modal_Price": 1600}
    return {**base, **change}


class Names(unittest.TestCase):
    def test_spellings_join(self):
        for name, key in json.loads((ROOT / "tests/names.json").read_text(encoding="utf-8")):
            self.assertEqual(clean.mandi_id(name), key, name)


class Cleaning(unittest.TestCase):
    def test_bad_rows_are_rejected_and_counted(self):
        rows = [row(Market=f"M{i}") for i in range(6)]
        rows += [row(Market="zero", Modal_Price=0), row(Market="flip", Min_Price=3000), row(Market="out", Modal_Price=2500),
                 row(Market="typo", Min_Price=9000, Max_Price=20000, Modal_Price=16000), rows[0].copy()]
        daily, quality, summary = clean.clean(pd.DataFrame(rows))
        self.assertEqual(summary["duplicateRows"], 1)
        self.assertEqual(summary["rejectedRows"], 4)
        self.assertEqual(summary["goodRows"], 6)
        self.assertNotIn("typo", quality)

    def test_halfway_prices_make_a_mandi_weak(self):
        rows = [row(Arrival_Date=d.strftime("%d/%m/%Y"), Modal_Price=1500) for d in pd.date_range("2025-01-01", periods=120)]
        _, quality, _ = clean.clean(pd.DataFrame(rows))
        self.assertEqual(quality["a"]["label"], "weak")
        self.assertIn("halfway", quality["a"]["why"][0])


class Screen(unittest.TestCase):
    def test_typical_price_leaves_out_the_mandi_itself(self):
        day = pd.DataFrame([{"id": f"m{i}", "date": pd.Timestamp("2026-01-01"), "price": p} for i, p in enumerate([100, 100, 100, 100, 100, 900])])
        out = s.add_reference(day).set_index("id")
        self.assertAlmostEqual(float(np.exp(out.loc["m5", "log_typical"])), 100)

    def test_planted_rings_score_higher_than_real_blocks(self):
        daily = made_up_market()
        real = {k: [(np.log(b.price.values), b.gap.values, b.typical_move.values) for b in s.blocks(g)] for k, g in daily.groupby("id")}
        table, _ = validate.run(real)
        typical = table[table.kind == "real"].full.median()
        for kind in ("trend", "fixed"):
            self.assertGreater(table[(table.kind == kind) & (table.k == 0.9)].full.median(), typical + 1)

    def test_a_higher_price_lowers_the_score(self):
        spread = {m: 1.0 for m in s.MEASURES}
        base = {m: 0.0 for m in s.MEASURES}
        self.assertLess(s.judge({**base, "low_level": -1}, spread)["full"], s.judge({**base, "low_level": 1}, spread)["full"])


if __name__ == "__main__":
    unittest.main()
