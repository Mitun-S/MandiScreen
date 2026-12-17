"""Run with: python -m unittest discover tests"""
import json
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import boards  # noqa: E402
import clean  # noqa: E402
import model  # noqa: E402
import names as N  # noqa: E402
import screen as s  # noqa: E402


def feed(*rows):
    """Made-up feed rows, for testing the rules only. Never used in the app."""
    base = {"State": "Maharashtra", "District": "Nashik", "Market": "A", "Variety": "Red", "Grade": "FAQ", "low": 1000, "high": 2000, "modal": 1600, "date": "2026-02-01"}
    df = pd.DataFrame([{**base, **r} for r in rows])
    df["date"] = pd.to_datetime(df.date)
    df["state"] = df.State.map(N.STATES)
    df["key"] = [N.market_key(m, st) for m, st in zip(df.Market, df.state)]
    return df


def made_up_prices(markets=9, days=200, seed=1, kind="wholesale"):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2025-01-01", periods=days)
    trend = np.cumsum(rng.normal(0, 0.03, days)) + np.log(2000)
    daily = pd.DataFrame([{"id": f"m{i}", "date": d, "price": float(np.round(np.exp(trend[t] + rng.normal(0, 0.06)) / 10) * 10)} for i in range(markets) for t, d in enumerate(dates)])
    info = {f"m{i}": {"place": f"m{i}", "kind": kind, "onion": "big", "state": "MH"} for i in range(markets)}
    places = {f"m{i}": {"lat": 19 + i / 50, "lon": 74.0} for i in range(markets)}
    return daily, info, places


class Names(unittest.TestCase):
    def test_spellings_join(self):
        for state, name, key in json.loads((ROOT / "tests/names.json").read_text(encoding="utf-8")):
            self.assertEqual(N.market_key(name, N.STATES[state]), key, f"{state}: {name}")

    def test_farmers_markets_are_not_auctions(self):
        self.assertEqual(N.kind_label("Vadavalli(Uzhavar Sandhai )", "TN"), ("farmers", "Uzhavar Sandhai"))
        self.assertEqual(N.kind_label("Saroornagar,RBZ", "TS"), ("farmers", "Rythu Bazar"))
        self.assertEqual(N.kind_label("Kurnool APMC", "AP"), ("wholesale", None))


class Cleaning(unittest.TestCase):
    def test_bad_rows_are_removed_and_counted(self):
        rows = [{"Market": f"M{i}"} for i in range(6)]
        rows += [{"Market": "zero", "modal": 0}, {"Market": "flip", "low": 3000}, {"Market": "out", "modal": 2500}, {"Market": "typo", "low": 9000, "high": 20000, "modal": 16000}, {"Market": "M0 APMC"}]
        _, markets, summary = clean.clean(feed(*rows))
        self.assertEqual((summary["duplicateRows"], summary["rejectedRows"], summary["goodRows"]), (1, 4, 6))
        self.assertNotIn("mh-typo", markets)

    def test_keralam_joins_kerala_and_small_onions_stay_apart(self):
        rows = []
        for d in pd.date_range("2026-01-01", periods=5):
            rows += [{"State": "Keralam", "Market": f"B{i} Market", "Variety": "Big", "date": d, "low": 5000, "high": 5400, "modal": 5200} for i in range(6)]
            rows += [{"State": "Kerala", "Market": "B1", "Variety": "Onion", "date": d, "low": 14000, "high": 15000, "modal": 14500}]
        daily, markets, _ = clean.clean(feed(*rows))
        self.assertEqual({markets["kl-b1"]["onion"], markets["kl-b1-small"]["onion"]}, {"big", "small"})
        self.assertEqual(daily[daily.id == "kl-b1-small"].price.median(), 14500)

    def test_middle_of_a_wide_range_is_not_a_real_price(self):
        days = pd.date_range("2026-01-01", periods=10)
        wide = clean.clean(feed(*[{"date": d, "low": 400, "high": 1800, "modal": 1100} for d in days]))[1]["mh-a"]
        narrow = clean.clean(feed(*[{"date": d, "low": 1500, "high": 1700, "modal": 1600} for d in days]))[1]["mh-a"]
        self.assertEqual((wide["weak"], narrow["weak"]), (["middle"], []))


class Nearby(unittest.TestCase):
    def test_only_the_same_kind_and_onion_count_and_never_the_market_itself(self):
        daily, info, places = made_up_prices(8, 3)
        daily.loc[daily.id == "m7", "price"] = 9000
        info["m7"]["kind"] = "farmers"
        daily.loc[daily.id == "m0", "price"] = 100
        full = s.add_nearby(daily, info, places)
        self.assertGreater(np.exp(full[full.id == "m0"].near.iloc[0]), 1000)
        self.assertLess(np.exp(full[full.id == "m1"].near.iloc[0]), 5000)
        self.assertEqual(int(full[full.id == "m1"].near_count.iloc[0]), 6)


class Rings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        daily, info, places = made_up_prices()
        cls.blocks = model.make_blocks(s.add_nearby(daily, info, places), info)
        cls.block = cls.blocks["m0"][-1]

    def test_planted_prices_are_as_round_as_the_real_ones(self):
        self.assertEqual(s.price_steps([2400, 2450, 2151, 2160]).tolist(), [100, 50, 1, 10])
        for ring in model.RINGS.values():
            planted = np.exp(ring(self.block, 0.7, 0.05))
            self.assertTrue(np.allclose(planted / self.block.step, np.round(planted / self.block.step)), ring.__name__)

    def test_rings_make_a_price_quieter(self):
        real = self.block.clues()
        self.assertLess(self.block.clues(model.ring1(self.block, 0.9, 0.05))["steady"], real["steady"])
        self.assertLess(self.block.clues(model.ring2(self.block, 0.9, 0.05))["still"], real["still"])

    def test_old_prices_sent_again_are_recognised(self):
        self.assertGreaterEqual(np.mean(np.abs(np.diff(model.resent(self.block, 3))) < 1e-9), model.REPEATED)

    def test_a_block_is_never_compared_with_itself(self):
        for bs in self.blocks.values():
            for b in bs:
                self.assertFalse(any(o is b.real for o in b.others))


class Boards(unittest.TestCase):
    def board(self, near):
        g = pd.DataFrame({"date": pd.date_range("2026-01-01", periods=8), "lp": np.log([2000, 2100] + [2200] * 6), "near": np.log(near)})
        return boards.runs(g.assign(gap=g.lp - g.near))

    def test_a_frozen_board_is_found_only_when_nearby_prices_moved(self):
        out = self.board([2000, 2100, 2200, 2230, 2300, 2350, 2420, 2500])
        self.assertEqual(out.same.tolist(), [1, 1, 1, 2, 3, 4, 5, 6])
        self.assertEqual(out.old.tolist(), [False] * 6 + [True, True])
        self.assertFalse(self.board([2200] * 8).old.any())

    def test_a_board_that_was_not_left_behind_is_not_blamed(self):
        # Nearby prices fell by 20%, but this board is still the cheaper one.
        self.assertFalse(self.board([3500, 3500, 3500, 3300, 3100, 2900, 2800, 2800]).old.any())



class SellOrWait(unittest.TestCase):
    def test_a_crop_with_too_little_history_has_no_cases_and_no_error(self):
        import next as ahead
        daily, info, places = made_up_prices(days=20)
        per, check = ahead.build(s.add_nearby(daily, info, places), info)
        self.assertEqual(per, {})
        self.assertIsNone(check["low"])

    def test_only_the_past_decides_if_a_day_was_low(self):
        import next as ahead
        daily, info, places = made_up_prices(days=120)
        t = ahead.cases(s.add_nearby(daily, info, places).query("id == 'm0'"))
        self.assertTrue(len(t) > 0 and set(t.kind) <= {"low", "high", "usual"})

if __name__ == "__main__":
    unittest.main()
