"""The dynamic website (server/site.py): today's price, votes, the app and its headers. No network: the feed is replaced."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import live, site, votes
from server.published import SITE

KADUR = "tomato-ka-kadur"


def call(app: Any, method: str, url: str, **kw: Any) -> httpx.Response:
    async def go() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            return await c.request(method, url, **kw)
    return asyncio.run(go())


@pytest.fixture()
def dist(tmp_path: Path) -> Path:
    (tmp_path / "data").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>MandiScreen</title>", encoding="utf-8")
    (tmp_path / "sw.js").write_text("// sw", encoding="utf-8")
    (tmp_path / "data" / "states.json").write_text("{}", encoding="utf-8")
    return tmp_path


def feed_row(price: float, day: str, market: str = "Kadur", commodity: str = "Tomato") -> dict[str, Any]:
    return {"market": market, "commodity": commodity, "variety": "Local", "arrival_date": day, "modal_price": price}


def test_every_published_market_is_known_with_its_feed_state() -> None:
    data = ROOT / "web" / "public" / "data"
    pages = [json.loads(p.read_text(encoding="utf-8")) for p in (data / "index.json", *(data / "crops" / f"{c}.json" for c in ("tomato", "potato", "carrot")))]
    assert len(SITE.markets) == sum(len(p["markets"]) for p in pages) > 1000
    assert set(SITE.crop_of.values()) == {"onion", "tomato", "potato", "carrot"}
    assert SITE.feed_state.keys() == SITE.markets.keys() and all(SITE.feed_state.values())
    assert SITE.feed_state[KADUR] == "Karnataka"
    assert "Keralam" in SITE.feed_state.values()


def test_newest_price_keeps_only_our_market_and_the_newest_day() -> None:
    m = SITE.markets[KADUR]
    base = m["price"]
    rows = [feed_row(base, "18/12/2026"), feed_row(base * 1.1, "20/12/2026"), feed_row(base * 1.3, "20/12/2026"),
            feed_row(base, "20/12/2026", market="Kadiri"), feed_row(base, "20/12/2026", commodity="Potato"),
            feed_row(base * 3, "21/12/2026")]  # three times the price: a typing error, ignored
    got = live.newest_price(rows, m, "Tomato")
    assert got == {"price": round(base * 1.2), "date": "2026-12-20"}
    assert live.newest_price([feed_row(base, "20/12/2026", market="Kadiri")], m, "Tomato") == {"price": None}


def test_live_refuses_unknown_and_malformed_markets(dist: Path) -> None:
    app = site.build_app(dist)
    assert call(app, "GET", "/api/live?market=../etc").status_code == 404
    assert call(app, "GET", "/api/live?market=xx-nowhere").status_code == 404


def test_live_without_a_key_says_unavailable_and_never_uses_a_shared_key(dist: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATA_GOV_KEY", raising=False)
    live.cache.clear()
    r = call(site.build_app(dist), "GET", f"/api/live?market={KADUR}")
    assert r.status_code == 200 and r.json() == {"price": None, "unavailable": True}
    assert not any("579b464db66ec23bdd" in f.read_text(encoding="utf-8") for f in (ROOT / "server").glob("*.py"))


def test_live_with_a_key_asks_the_feed_for_this_market_only(dist: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATA_GOV_KEY", "test-key")
    live.cache.clear()
    asked: list[dict[str, Any]] = []
    price = SITE.markets[KADUR]["price"]

    async def fake_get(self: Any, url: str, params: dict[str, Any]) -> httpx.Response:
        asked.append(params)
        return httpx.Response(200, json={"records": [feed_row(price + 100, "20/12/2026")]})

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    app = site.build_app(dist)
    r = call(app, "GET", f"/api/live?market={KADUR}")
    assert r.json() == {"price": price + 100, "date": "2026-12-20"}
    assert asked[0]["filters[commodity]"] == "Tomato" and asked[0]["filters[state.keyword]"] == "Karnataka"
    call(app, "GET", f"/api/live?market={KADUR}")
    assert len(asked) == 1, "the answer is kept for a while, not fetched again"


def test_votes_are_hidden_without_lasting_storage(dist: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(votes, "STORE", None)
    app = site.build_app(dist)
    for method in ("GET", "POST"):
        r = call(app, method, "/api/feedback", json={"market": KADUR, "useful": True})
        assert r.status_code == 404 and "json" not in r.headers["content-type"]


def test_one_vote_per_person_market_and_day(dist: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(votes, "STORE", votes.Votes(tmp_path / "votes" / "votes.sqlite"))
    monkeypatch.setenv("PROXY_HOPS", "1")
    app = site.build_app(dist)
    me = {"x-forwarded-for": "203.0.113.7"}
    assert call(app, "POST", "/api/feedback", json={"market": KADUR, "useful": True}, headers=me).json() == {"ok": True, "counted": True}
    assert call(app, "POST", "/api/feedback", json={"market": KADUR, "useful": True}, headers=me).json()["counted"] is False
    assert call(app, "POST", "/api/feedback", json={"market": KADUR, "useful": False}, headers={"x-forwarded-for": "198.51.100.2"}).json()["counted"]
    assert call(app, "POST", "/api/feedback", json={"market": "xx-nowhere", "useful": True}).status_code == 404
    assert call(app, "POST", "/api/feedback", json={"market": KADUR, "useful": "yes"}).status_code == 400
    assert call(app, "POST", "/api/feedback", content=b"x" * 5000, headers={"content-type": "application/json"}).status_code == 413
    totals = call(app, "GET", "/api/feedback").json()
    assert totals["yes"] == 1 and totals["no"] == 1 and totals["markets"] == 1 and totals["since"]
    stored = (tmp_path / "votes" / "votes.sqlite").read_bytes()
    assert b"203.0.113.7" not in stored, "the address itself is never stored"


def test_the_app_is_served_with_its_headers(dist: Path) -> None:
    app = site.build_app(dist)
    home = call(app, "GET", "/")
    assert home.status_code == 200 and "MandiScreen" in home.text
    assert home.headers["cache-control"] == "no-cache" and home.headers["x-content-type-options"] == "nosniff"
    assert call(app, "GET", "/data/states.json").headers["cache-control"] == "public, max-age=300"
    assert call(app, "GET", "/sw.js").headers["cache-control"] == "no-cache"
    health = call(app, "GET", "/healthz").json()
    assert health["ok"] and health["app"] and health["markets"] == len(SITE.markets)
    assert json.loads(call(app, "GET", "/healthz").text)["markets"] == len(SITE.markets)


def test_head_is_answered_like_get_without_a_body(dist: Path) -> None:
    """Uptime monitors and link checkers ask with HEAD; Litestar alone would refuse it with 405."""
    app = site.build_app(dist)
    for path in ("/", "/data/states.json", "/api/health"):
        got, head = call(app, "GET", path), call(app, "HEAD", path)
        assert head.status_code == 200 and head.content == b"", path
        assert head.headers["content-type"] == got.headers["content-type"], path
        assert head.headers.get("cache-control") == got.headers.get("cache-control"), path


def test_the_app_learns_what_is_switched_on(dist: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """web/src/data.ts serverFeatures reads livePrices and votes from /api/health, each on its own."""
    app = site.build_app(dist)
    monkeypatch.delenv("DATA_GOV_KEY", raising=False)
    monkeypatch.setattr(votes, "STORE", None)
    off = call(app, "GET", "/api/health")
    assert off.status_code == 200 and "json" in off.headers["content-type"] and off.headers["cache-control"] == "no-store"
    assert off.json()["livePrices"] is False and off.json()["votes"] is False
    monkeypatch.setenv("DATA_GOV_KEY", "test-key-not-real")
    live_only = call(app, "GET", "/api/health").json()
    assert live_only["livePrices"] is True and live_only["votes"] is False, "today's price must not wait for votes"
    assert call(app, "GET", "/healthz").json() == live_only
