"""The daily refresh: no gaps in what is fetched, nothing lost between runs, and no bad day published. No network."""
from __future__ import annotations

import datetime as dt
import json
import sys
import tarfile
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import arrivals
import keep
import newest

NOW = dt.date(2026, 12, 23)


class Feed:
    """A feed of n reports a day that, like the real one, returns the rows of one day in a different order on every call."""

    def __init__(self, days: int, per_day: int, page: int, silent: bool = False):
        self.rows = [{"Arrival_Date": (NOW - dt.timedelta(days=d)).strftime("%d/%m/%Y"), "Commodity": "Tomato", "Market": f"M{i}", "Modal_Price": 100 + d} for d in range(days) for i in range(per_day)]
        self.page, self.silent, self.calls = page, silent, 0

    def get(self, offset: int = 0, sort: Any = None, **filters: str) -> tuple[int | None, list[dict[str, Any]] | None]:
        self.calls += 1
        if self.silent:
            return None, None
        rows = [r for r in self.rows if filters.get("Arrival_Date") in (None, r["Arrival_Date"])]
        turned = [r for d in dict.fromkeys(r["Arrival_Date"] for r in rows) for r in self.turn([x for x in rows if x["Arrival_Date"] == d], "Arrival_Date" in filters)]
        return len(turned), turned[offset:offset + self.page]

    def turn(self, day: list[dict[str, Any]], steady: bool) -> list[dict[str, Any]]:
        k = 0 if steady else self.calls % len(day)
        return day[k:] + day[:k]


@pytest.mark.parametrize("page", [7, 10, 25, 1000])
def test_every_report_of_the_period_arrives_once_however_the_pages_fall(page: int) -> None:
    feed = Feed(days=30, per_day=9, page=page)
    start = NOW - dt.timedelta(days=10)
    rows = newest.recent(feed, "Tomato", "Kerala", start, NOW)
    assert rows is not None
    got = sorted((newest.day_of(r), r["Market"]) for r in rows)
    want = sorted((NOW - dt.timedelta(days=d), f"M{i}") for d in range(11) for i in range(9))
    assert got == want


def test_a_silent_feed_is_a_failure_not_an_empty_day() -> None:
    assert newest.recent(Feed(3, 3, 10, silent=True), "Tomato", "Kerala", NOW, NOW) is None


def test_dates_after_today_are_ignored() -> None:
    feed = Feed(days=3, per_day=2, page=50)
    feed.rows.insert(0, {"Arrival_Date": "23/12/2027", "Commodity": "Tomato", "Market": "M0", "Modal_Price": 1})
    rows = newest.recent(feed, "Tomato", "Kerala", NOW - dt.timedelta(days=5), NOW)
    assert rows is not None and max(map(newest.day_of, rows)) == NOW


def test_a_state_left_out_yesterday_is_caught_up() -> None:
    assert newest.since(NOW - dt.timedelta(days=1), NOW) == NOW - dt.timedelta(days=newest.LOOK_BACK)
    assert newest.since(NOW - dt.timedelta(days=40), NOW) == NOW - dt.timedelta(days=40)
    assert newest.since(dt.date(2022, 3, 9), NOW) == NOW - dt.timedelta(days=newest.OLDEST)
    assert newest.since(None, NOW) == NOW - dt.timedelta(days=newest.LOOK_BACK)


def test_months_roll_over_the_new_year() -> None:
    assert arrivals.last_months(dt.date(2027, 1, 5)) == [(2026, 11), (2026, 12), (2027, 1)]


def test_arrivals_the_site_no_longer_shows_are_kept() -> None:
    def table(*rows: tuple[str, int]) -> pd.DataFrame:
        return pd.DataFrame([{"state": "MH", "market": "Pune", "date": pd.Timestamp(d), "tonnes": t} for d, t in rows])
    both = arrivals.keep_old_days(table(("2026-12-01", 5), ("2026-12-10", 6)), table(("2026-12-10", 7), ("2026-12-10", 8), ("2026-12-11", 9)))
    assert sorted(both.tonnes) == [5, 7, 8, 9]


def fill(root: Path, onion_days: dict[str, int], panel_days: dict[str, float], rain: dict[str, float], places: dict[str, Any]) -> None:
    for name in keep.DATA:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([{"Arrival_Date": d, "Market": "Pune", "Modal_Price": p} for d, p in onion_days.items()]).to_csv(root / keep.ONION, index=False)
    for panel in keep.PANELS:
        pd.DataFrame([{"id": "x", "date": pd.Timestamp(d), "price": p} for d, p in panel_days.items()]).to_parquet(root / panel, index=False)
    (root / keep.RAIN).write_text(json.dumps({"1,2": rain}), encoding="utf-8")
    (root / keep.PLACES).write_text(json.dumps(places), encoding="utf-8")
    pd.DataFrame([{"state": "MH", "market": "Pune", "date": "2026-12-01", "tonnes": 1}]).to_csv(root / keep.ARRIVALS, index=False)


def test_kept_days_go_on_top_and_corrections_in_git_stay(tmp_path: Path) -> None:
    git, old, kept = tmp_path / "git", tmp_path / "old", tmp_path / "kept"
    kept.mkdir()
    fill(git, {"01/10/2026": 100, "19/12/2026": 200}, {"2026-10-01": 100.0, "2026-12-19": 200.0}, {"2026-12-19": 3.0}, {"a": 1})
    # The kept copy still has a price that was removed from git (1 November) and the older, wrong value of 1 October.
    fill(old, {"01/10/2026": 999, "01/11/2026": 999, "19/12/2026": 200, "22/12/2026": 220}, {"2026-10-01": 999.0, "2026-11-01": 999.0, "2026-12-19": 210.0, "2026-12-22": 220.0},
         {"2026-12-22": 1.0}, {"a": 2, "b": 3})
    with tarfile.open(kept / "data.tar.gz", "w:gz") as tar:
        for name in keep.DATA:
            tar.add(old / name, arcname=name)
    keep.load(kept, git)
    onion = pd.read_csv(git / keep.ONION)
    assert sorted(onion.Modal_Price) == [100, 200, 220]
    for panel in keep.PANELS:
        p = pd.read_parquet(git / panel)
        assert p.price.tolist() == [100.0, 210.0, 220.0], "the newer download of a recent day wins, older days follow git"
    assert json.loads((git / keep.RAIN).read_text(encoding="utf-8")) == {"1,2": {"2026-12-19": 3.0, "2026-12-22": 1.0}}
    assert json.loads((git / keep.PLACES).read_text(encoding="utf-8")) == {"a": 1, "b": 3}


def test_new_days_replace_only_themselves() -> None:
    from ingest_kaggle_verified import replace_days

    def table(*rows: tuple[str, str, float]) -> pd.DataFrame:
        return pd.DataFrame([{"id": "x", "date": pd.Timestamp(d), "district": w, "price": p} for d, w, p in rows])
    old = table(("2024-05-01", "Kolar", 10), ("2024-05-01", "Chikkaballapur", 20), ("2026-12-19", "Kolar", 30))  # one old day filed under two districts
    both = replace_days(old, table(("2026-12-19", "Kolar", 31), ("2026-12-20", "Kolar", 32)))
    assert both.price.tolist() == [10, 20, 31, 32]


def test_the_whole_refresh_runs_again_when_the_kept_pages_are_old_or_from_other_code(tmp_path: Path) -> None:
    now = dt.datetime(2026, 12, 24, 6, 30, tzinfo=dt.UTC)

    def made(hours: int, trees: dict[str, str]) -> str:
        (tmp_path / "pages.tar.gz").touch()
        (tmp_path / "refresh.json").write_text(json.dumps({"made": (now - dt.timedelta(hours=hours)).isoformat(), "built_from": trees}), encoding="utf-8")
        return keep.mode(tmp_path, now)

    assert made(14, keep.trees()) == "light"
    assert made(38, keep.trees()) == "full"
    assert made(14, {"pipeline": "other", "data": "other"}) == "full"


def test_without_a_kept_copy_the_data_in_git_is_used(tmp_path: Path) -> None:
    assert keep.mode(tmp_path) == "full" and "nothing yet" in keep.load(tmp_path)["kept"]


@pytest.mark.parametrize(("after", "words"), [
    ({"asOf": "2026-12-23", "live": 99, "judged": 89}, None),
    ({"asOf": "2026-12-22", "live": 100, "judged": 90}, None),
    ({"asOf": "2026-12-21", "live": 100, "judged": 90}, "went back"),
    ({"asOf": "2027-12-23", "live": 100, "judged": 90}, "future"),
    ({"asOf": "2026-12-23", "live": 60, "judged": 60}, "live markets fell"),
    ({"asOf": "2026-12-23", "live": 100, "judged": 10}, "judged markets fell"),
])
def test_a_bad_day_is_not_published(after: dict[str, Any], words: str | None) -> None:
    bad = keep.problems({"onion": {"asOf": "2026-12-22", "live": 100, "judged": 90}}, {"onion": after}, "2026-12-23")
    assert (words is None and not bad) or (words is not None and words in " ".join(bad))
