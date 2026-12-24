"""Every crop in every state: only markets that still report are listed, each is on the map in its own state, and each has a verdict or a reason."""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import coverage
import names as N
import rename_audit
from clean import STOPPED_DAYS
from verdict import OLDEST_BLOCK

WEB = ROOT / "web" / "public" / "data"
CASES = [(c, s) for c in coverage.CROPS for s in coverage.STATES]
PAGES = {c: coverage.load_page(c) for c in coverage.CROPS}
OUTLINE = {s["id"]: s["rings"] for s in json.loads((WEB / "states.json").read_text(encoding="utf-8"))["states"]}
NEED = {"wholesale": 125, "farmers": 40}
EDGE = 0.12  # degrees, about 13 km: the drawn outlines are simplified


def live(crop: str, state: str) -> list[dict]:
    return [m for m in PAGES[crop][0]["markets"] if m["state"] == state]


def inside(lon: float, lat: float, ring: list[list[float]]) -> bool:
    odd = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            odd = not odd
    return odd


def in_state(m: dict) -> bool:
    spots = [(m["lon"] + dx, m["lat"] + dy) for dx in (0, -EDGE, EDGE) for dy in (0, -EDGE, EDGE)]
    return any(inside(x, y, ring) for x, y in spots for ring in OUTLINE[m["state"]])


@pytest.mark.parametrize(("crop", "state"), CASES)
def test_every_listed_market_is_live_and_judged_or_explained(crop: str, state: str) -> None:
    for m in live(crop, state):
        assert m["daysOld"] <= STOPPED_DAYS, f"{m['id']} last reported {m['daysOld']} days ago"
        assert m["name"] and m["district"] and m["price"] > 0, m["id"]
        if m["flag"] != "weak":
            assert m["why"] is not None and "need" not in m, m["id"]
            continue
        why = m["why"][0]
        assert why in ("days", "alone", "rare", "middle"), f"{m['id']}: {m['why']}"
        assert (m["days"] < NEED[m["kind"]]) == (why == "days") or why == "middle", f"{m['id']}: says {why} with {m['days']} days"


@pytest.mark.parametrize(("crop", "state"), CASES)
def test_no_verdict_rests_on_old_prices(crop: str, state: str) -> None:
    """A market that reports a few times a year must not show what the AI thought of its prices years ago."""
    old = [m["id"] for m in live(crop, state) if "block" in m and (dt.date.fromisoformat(m["date"]) - dt.date.fromisoformat(m["block"]["to"])).days > OLDEST_BLOCK]
    assert not old


@pytest.mark.person
@pytest.mark.parametrize(("crop", "state"), CASES)
def test_every_listed_market_is_on_the_map_inside_its_state(crop: str, state: str) -> None:
    lost = [m["id"] for m in live(crop, state) if "lat" not in m or not in_state(m)]
    assert not lost, f"give these a position in data/names/{state.lower()}.json: {lost}"


@pytest.mark.parametrize("crop", coverage.CROPS)
def test_stopped_markets_are_kept_apart_but_not_lost(crop: str) -> None:
    page, stopped = PAGES[crop]
    listed = {m["id"] for m in page["markets"]}
    assert stopped and not listed & {m["id"] for m in stopped}
    assert page["totals"]["markets"] == len({m["place"] for m in page["markets"]})
    for m in stopped:
        assert m["date"] < page["asOf"] and "flag" not in m, m["id"]
        assert not (WEB / "series" / f"{m['id']}.json").exists(), "no chart is published for a market that stopped"


@pytest.mark.parametrize("crop", coverage.CROPS)
def test_no_market_is_listed_under_a_name_it_no_longer_uses(crop: str) -> None:
    old = {f"{st.lower()}-{k}" for st, pairs in N.SAME_PLACE.items() for k in pairs}
    page, stopped = PAGES[crop]
    assert not old & {m["place"] for m in page["markets"] + stopped}


def test_joins_go_straight_to_the_current_name() -> None:
    for st, pairs in N.SAME_PLACE.items():
        assert not set(pairs) & set(pairs.values()), st


@pytest.mark.person
def test_no_renamed_market_is_left_undecided() -> None:
    left = rename_audit.undecided(rename_audit.candidates(rename_audit.load()))
    assert not left, [(c["old"], c["new"]) for c in left]


def test_coverage_table_is_a_count_of_the_published_pages() -> None:
    table = json.loads((WEB / "coverage.json").read_text(encoding="utf-8"))
    assert table["cells"] == coverage.cells() and len(table["cells"]) == 24
    for c in table["cells"]:
        assert c["live"] == c["judged"] + sum(c["notYet"].values()) == len(live(c["crop"], c["state"]))
        assert c["live"] + c["stopped"] > 0 and c["newest"], f"no {c['crop']} price from {c['state']} at all"
