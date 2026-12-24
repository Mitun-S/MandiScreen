"""The daily alerts (pipeline/alerts.py): what counts as news, for how long, and that the published file is right."""
from __future__ import annotations

import json
import sys
import tarfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import alerts
import keep

DATA = ROOT / keep.PAGES


def m(ident: str, flag: str = "normal", price: int = 1000, date: str = "2026-12-20") -> dict[str, Any]:
    return {"id": ident, "flag": flag, "price": price, "date": date}


def find(now: list[dict[str, Any]], old: list[dict[str, Any]] | None = None, lines: dict[str, Any] | None = None, stopped: list[dict[str, Any]] | None = None) -> list[tuple[str, str]]:
    line = lambda i: (lines or {}).get(i, {"d": ["2026-12-20"], "p": [1000]})  # noqa: E731
    got = alerts.find("onion", {"asOf": "2026-12-20", "markets": now}, {"markets": old} if old is not None else None, line, stopped or [])
    return [(a["market"], a["kind"]) for a in got]


def test_a_verdict_is_news_only_when_it_changes() -> None:
    assert find([m("a", "look")], [m("a")]) == [("a", "look")]
    assert find([m("a", "look")], [m("a", "look")]) == []
    assert find([m("a")], [m("a", "look")]) == [("a", "cleared")]
    assert find([m("a", "weak")], [m("a", "look")]) == []  # not enough days any more: that clears nobody
    assert find([m("a", "look")], []) == [] and find([m("a", "look")]) == []  # a new market, or no earlier pages to compare with


def test_a_jump_needs_30_percent_within_a_week() -> None:
    line = lambda before, day="2026-12-18": {"a": {"d": [day, "2026-12-20"], "p": [before, 1300]}}  # noqa: E731
    assert find([m("a", price=1300)], lines=line(1000)) == [("a", "jump")]
    assert find([m("a", price=1300)], lines=line(1001)) == []
    assert find([m("a", price=1300)], lines=line(2000)) == [("a", "jump")]
    assert find([m("a", price=1300)], lines=line(1000, "2026-12-12")) == []


def test_an_old_price_is_no_jump_today() -> None:
    line = {"a": {"d": ["2026-12-09", "2026-12-10"], "p": [1000, 2000]}}
    assert find([m("a", price=2000, date="2026-12-10")], lines=line) == []


def test_a_market_that_left_the_list_is_told_once() -> None:
    assert find([], [m("a")], stopped=[m("a")]) == [("a", "stopped")]
    assert find([], [], stopped=[m("a")]) == []


def test_alerts_stay_a_week_and_the_newest_word_counts() -> None:
    a = lambda kind, found, ident="a": {"market": ident, "crop": "onion", "kind": kind, "date": "2026-12-10", "price": 1, "found": found}  # noqa: E731
    new = [{k: v for k, v in a("cleared", "").items() if k != "found"}]
    out = alerts.merge(new, [a("look", "2026-12-18"), a("jump", "2026-12-18"), a("jump", "2026-12-13", "b"), a("jump", "2026-12-18", "gone")], "2026-12-20", {"a", "b"})
    assert [(x["market"], x["kind"], x["found"]) for x in out] == [("a", "cleared", "2026-12-20"), ("a", "jump", "2026-12-18")]
    again = alerts.merge(new, out, "2026-12-21", {"a", "b"})
    assert again[0]["found"] == "2026-12-20"  # seen again a day later: still the day it was first noticed


def test_an_earlier_alert_goes_when_it_is_no_longer_true() -> None:
    line = lambda _: {"d": ["2026-12-17", "2026-12-18"], "p": [1000, 1400]}  # noqa: E731
    jump = {"market": "a", "kind": "jump", "date": "2026-12-18", "price": 1400, "was": 1000}
    assert alerts.still_true(jump, m("a"), line)
    assert not alerts.still_true(jump | {"price": 1500}, m("a"), line)  # the feed corrected the price
    assert not alerts.still_true(jump | {"date": "2026-12-01"}, m("a"), line)  # that day is no longer in the line
    assert not alerts.still_true(jump, None, line)
    said = lambda kind: {"market": "a", "kind": kind}  # noqa: E731
    assert alerts.still_true(said("look"), m("a", "look"), line) and not alerts.still_true(said("look"), m("a", "weak"), line)
    assert alerts.still_true(said("cleared"), m("a"), line) and not alerts.still_true(said("cleared"), m("a", "look"), line)
    assert alerts.still_true(said("stopped"), None, line) and not alerts.still_true(said("stopped"), m("a"), line)


def test_the_last_pages_are_read_from_the_kept_file(tmp_path: Path) -> None:
    assert alerts.before(tmp_path) == {}
    with tarfile.open(tmp_path / "pages.tar.gz", "w:gz") as tar:
        tar.add(DATA / "index.json", arcname=f"{keep.PAGES}/index.json")
    assert list(alerts.before(tmp_path)) == ["onion"]


def test_every_published_alert_is_true() -> None:
    out = json.loads((DATA / "alerts.json").read_text(encoding="utf-8"))
    pages = {c: {x["id"]: x for x in json.loads((DATA / n).read_text(encoding="utf-8"))["markets"]} for c, n in keep.CROPS.items()}
    assert out["jump"] == 30 and out["days"] == 7
    for a in out["alerts"]:
        assert (a["kind"] == "stopped") != (a["market"] in pages[a["crop"]]), a
        if a["kind"] == "jump":
            line = json.loads((DATA / "series" / f"{a['market']}.json").read_text(encoding="utf-8"))
            i = line["d"].index(a["date"])
            assert (line["p"][i], line["p"][i - 1]) == (a["price"], a["was"]) and abs(a["change"]) >= 30
            assert round((a["price"] / a["was"] - 1) * 100, 1) == a["change"]
