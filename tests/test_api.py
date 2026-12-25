"""The typed API (server/): the same answers as the published files for every crop, safe errors, limits, votes and PDFs.

No network: data.gov.in is replaced. The fuzzing at the end is seeded, so a failure repeats.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx
import msgspec
import pytest
import schemathesis
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from schemathesis import checks

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import guard, live, report, schema, site, ts_types, votes
from server.models import NEED, Models, models, trusted_hashes
from server.published import SITE
from tests.test_site_server import call, feed_row

CROPS = ("onion", "tomato", "potato", "carrot")
LANGS = ("en", "ta", "hi", "mr", "te", "kn", "ml")
JUDGED = [i for i, m in SITE.markets.items() if m["kind"] == "wholesale" and m["flag"] != "weak"]
KADUR = "tomato-ka-kadur"
APP = site.inner_app()


@pytest.fixture()
def app() -> Any:
    return site.build_app()  # a fresh request counter for every test


def get(path: str) -> httpx.Response:
    return call(APP, "GET", path)


def is_problem(r: httpx.Response, status: int) -> str:
    assert r.status_code == status and r.headers["content-type"].startswith("application/problem+json"), r.text
    assert r.json()["status"] == status and r.json()["title"]
    return r.json()["detail"]


# ── The same answers as the published files ──────────────────────────────────
def test_every_published_market_fits_its_type_and_comes_back_unchanged() -> None:
    for ident, m in SITE.markets.items():
        assert json.loads(msgspec.json.encode(msgspec.convert(m, schema.Market))) == m, ident


@pytest.mark.parametrize("crop", CROPS)
def test_pages_of_markets_cover_every_market_once(crop: str) -> None:
    seen, cursor = [], None
    while True:
        page = get(f"/api/v1/markets?crop={crop}&limit=150" + (f"&cursor={cursor}" if cursor else "")).json()
        seen += page["markets"]
        if (cursor := page["cursor"]) is None:
            break
    published = SITE.pages[crop]["markets"]
    assert page["total"] == len(seen) == len(published) and page["asOf"] == SITE.pages[crop]["asOf"]
    assert sorted(seen, key=lambda m: m["id"]) == sorted(published, key=lambda m: m["id"])


def test_filters_give_only_what_was_asked() -> None:
    got = get("/api/v1/markets?crop=tomato&state=KA&kind=wholesale&flag=normal&limit=500").json()["markets"]
    want = [m["id"] for m in SITE.pages["tomato"]["markets"] if (m["state"], m["kind"], m["flag"]) == ("KA", "wholesale", "normal")]
    assert want and [m["id"] for m in got] == sorted(want)


@pytest.mark.parametrize("crop", CROPS)
def test_one_market_its_series_and_the_crop_summary(crop: str) -> None:
    page = SITE.pages[crop]
    for m in page["markets"][::60]:
        assert get(f"/api/v1/markets/{m['id']}").json() == m
        assert get(f"/api/v1/markets/{m['id']}/series").json() == json.loads((SITE.folder / "series" / f"{m['id']}.json").read_text(encoding="utf-8"))
    info = next(c for c in get("/api/v1/crops").json()["crops"] if c["id"] == crop)
    assert info["markets"] == len(page["markets"]) and info["judged"] == sum(m["flag"] != "weak" for m in page["markets"])
    test = get(f"/api/v1/evaluation/{crop}").json()
    assert test["macroF1"] == SITE.tests[crop]["ai"]["macroF1"] and test["blocks"] == SITE.tests[crop]["ai"]["blocks"]
    assert 0 < min(r["v"] for r in test["ringsNeverSeen"].values()) < test["ringsFound"]["v"], "the weak spot is told, not hidden"


def test_the_saved_models_repeat_every_published_verdict() -> None:
    held = models()
    assert all(held.in_step(c) for c in CROPS)
    assert len(JUDGED) > 300
    for ident in JUDGED:
        m, crop = SITE.markets[ident], SITE.crop_of[ident]
        fact = held.facts[crop]["markets"][ident]
        if m["why"] == ["middle"]:
            continue
        got = held.explain(ident)
        assert got is not None, ident
        assert (got.flag, got.quiet, got.to) == (m["flag"], m["quiet"], m["block"]["to"]), ident
        assert got.guards == m.get("guards", []) and msgspec.to_builtins(got.clues) == {k: tuple(v) for k, v in m["clues"].items()}, ident
        assert got.score == fact["p"] and [[w.feature, w.weight] for w in got.top] == fact["top"], ident


def test_explain_says_why_a_market_has_no_verdict() -> None:
    board = next(i for i, m in SITE.markets.items() if m["kind"] == "farmers")
    weak = next(i for i, m in SITE.markets.items() if m["kind"] == "wholesale" and m["flag"] == "weak")
    assert "Farmers' markets" in is_problem(get(f"/api/v1/markets/{board}/explain"), 404)
    assert "enough days" in is_problem(get(f"/api/v1/markets/{weak}/explain"), 404)


# ── The model files ──────────────────────────────────────────────────────────
def test_a_changed_model_file_stops_the_start() -> None:
    wrong = {"onion": trusted_hashes()["onion"] | {"lgb.txt": "0" * 64}}
    with pytest.raises(RuntimeError, match="not starting"):
        Models(SITE, wrong)


def test_nothing_the_server_loads_can_unpickle() -> None:
    files = [*(ROOT / "server").glob("*.py"), *(ROOT / f"pipeline/{n}.py" for n in ("stack", "features", "facts", "verdict", "names", "config"))]
    for f in files:
        assert not re.search(r"^\s*(import|from) (pickle|joblib|cloudpickle|dill)\b|allow_pickle=True", f.read_text(encoding="utf-8"), re.M), f.name


# ── Your own prices ──────────────────────────────────────────────────────────
def own_prices(ident: str, days: int) -> dict[str, Any]:
    m, s = SITE.markets[ident], SITE.series(ident)
    rows = [r for r in zip(s["d"], s["p"], s["n"], strict=True) if r[2] is not None and r[0] <= m["block"]["to"]][-days:]
    return {"crop": SITE.crop_of[ident], "state": m["state"], "dates": [r[0] for r in rows], "prices": [r[1] for r in rows], "nearby": [r[2] for r in rows]}


def test_own_prices_get_the_published_answer_nearly_always() -> None:
    same = total = missed = 0
    for ident in dict.fromkeys(JUDGED[::3] + [i for i in JUDGED if SITE.markets[i]["flag"] == "look"]):
        m, ask = SITE.markets[ident], own_prices(ident, 275)
        if len(ask["dates"]) < NEED:
            continue
        got = models().screen(msgspec.convert(ask, schema.Screen))
        if got.flag == "weak":
            continue
        total, same = total + 1, same + (got.flag == m["flag"])
        missed += m["flag"] == "look" and got.flag != "look"
    assert total > 60 and same / total >= 0.9, f"{same} of {total}"
    assert missed <= 1, "a flagged market must not look fine when its own prices are sent"


def test_too_little_history_is_said_not_guessed() -> None:
    """With only 25 prices the model calls almost everything normal, so it must not answer."""
    ident = next(i for i in JUDGED if len(own_prices(i, 275)["dates"]) >= NEED and SITE.markets[i]["flag"] == "normal")
    ask = own_prices(ident, 25)
    short = call(APP, "POST", "/api/v1/screen", json=ask).json()
    assert (short["flag"], short["need"], short["why"], short["quiet"]) == ("weak", NEED, ["days"], None)
    named = call(APP, "POST", "/api/v1/screen", json=ask | {"market": ident}).json()
    assert named["flag"] != "weak" and named["days"] >= NEED, "a named market brings its own history"


def test_screen_refuses_what_cannot_be_right() -> None:
    ident = next(i for i in JUDGED if i.startswith("mh-") and len(own_prices(i, 30)["dates"]) == 30)
    ask = own_prices(ident, 30)
    board = next(i for i, m in SITE.markets.items() if m["kind"] == "farmers" and m["state"] == "TN")
    bad = [{"prices": ask["prices"][:-1]}, {"prices": [0, *ask["prices"][1:]]}, {"nearby": [-5.0, *ask["nearby"][1:]]}, {"dates": ask["dates"][::-1]},
           {"dates": [*ask["dates"][:-1], "2999-01-01"]}, {"crop": "rice"}, {"extra": 1}, {"market": "tomato-ka-kadur"}, {"market": board, "state": "TN", "crop": SITE.crop_of[board]}]
    for change in bad:
        is_problem(call(APP, "POST", "/api/v1/screen", json=ask | change), 422)
    short = {k: v[:10] if isinstance(v, list) else v for k, v in ask.items()}
    is_problem(call(APP, "POST", "/api/v1/screen", json=short), 422)
    is_problem(call(APP, "POST", "/api/v1/screen", content=b"{", headers={"content-type": "application/json"}), 400)


# ── Errors, limits, headers ──────────────────────────────────────────────────
def test_errors_are_told_in_one_form(app: Any) -> None:
    assert is_problem(call(app, "GET", "/api/v1/markets/xx-nowhere"), 404)
    gone, last = next((i, m["date"]) for i, m in SITE.stopped.items())
    assert last in is_problem(call(app, "GET", f"/api/v1/markets/{gone}"), 404)
    r = call(app, "GET", "/api/v1/markets?crop=rice")
    is_problem(r, 422)
    assert "crop" in r.json()["errors"][0]
    is_problem(call(app, "GET", "/api/v1/markets?limit=0"), 422)
    is_problem(call(app, "GET", "/api/v1/nothing"), 404)
    is_problem(call(app, "DELETE", "/api/v1/crops"), 405)
    is_problem(call(app, "POST", "/api/v1/screen", json={"crop": "x" * 20_000}), 413)
    is_problem(call(app, "POST", "/api/v1/feedback", content=b'{"market":"a","useful":true}', headers={"content-type": "text/plain"}), 415)
    for path in ("..%2f..%2f.env", "%2e%2e", "mh-lasalgaon%00"):
        assert call(app, "GET", f"/api/v1/markets/{path}/series").status_code in (404, 422)


def test_a_fault_of_ours_is_logged_but_not_shown(app: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    def boom(self: Any, ident: str) -> None:
        raise RuntimeError("secret detail")

    monkeypatch.setattr(type(SITE), "series", boom)
    monkeypatch.setattr(guard.log, "propagate", True)
    r = call(app, "GET", "/api/v1/markets/mh-lasalgaon/series")
    is_problem(r, 500)
    assert "secret detail" not in r.text and "secret detail" in caplog.text


def test_too_many_requests_are_refused_per_person(app: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROXY_HOPS", "1")
    monkeypatch.setattr(guard.time, "time", lambda: 1_800_000_000.0)
    me, other = {"x-forwarded-for": "203.0.113.7"}, {"x-forwarded-for": "198.51.100.2"}
    for _ in range(guard.PER_MINUTE["read"]):
        assert call(app, "GET", "/api/v1/crops", headers=me).status_code == 200
    r = call(app, "GET", "/api/v1/crops", headers=me)
    is_problem(r, 429)
    assert 0 < int(r.headers["retry-after"]) <= 60
    assert call(app, "GET", "/api/v1/crops", headers=other).status_code == 200, "someone else is not held up"
    assert call(app, "GET", "/api/v1/crops", headers={"x-forwarded-for": "9.9.9.9, 203.0.113.7"}).status_code == 429, "a made-up address does not help"
    assert call(app, "GET", "/api/v1/health", headers=me).status_code == 200, "uptime checks always work"
    assert call(app, "GET", "/data/states.json", headers=me).status_code in (200, 404), "the app itself is never limited"
    monkeypatch.setattr(guard.time, "time", lambda: 1_800_000_060.0)
    assert call(app, "GET", "/api/v1/crops", headers=me).status_code == 200, "a minute later all is well"


def test_screens_have_a_smaller_limit() -> None:
    limiter = guard.Limiter()
    kinds = {guard.kind_of(m, p) for m, p in (("POST", "/api/v1/screen"), ("GET", "/api/v1/markets/a/report.pdf"), ("POST", "/api/feedback"), ("GET", "/api/live"))}
    assert kinds == {"screen", "report", "write", "read"}
    assert [limiter.left("screen", "me", 0.0) >= 0 for _ in range(6)] == [True] * 5 + [False]


def test_the_visitor_cannot_choose_their_address(monkeypatch: pytest.MonkeyPatch) -> None:
    headers = {"x-forwarded-for": "made-up, 203.0.113.7"}
    monkeypatch.delenv("PROXY_HOPS", raising=False)
    assert guard.client_address(headers, "10.0.0.1") == "10.0.0.1", "no proxy of ours: the header is only a claim"
    monkeypatch.setenv("PROXY_HOPS", "1")
    assert guard.client_address(headers, "10.0.0.1") == "203.0.113.7"
    assert guard.client_address({}, "10.0.0.1") == "10.0.0.1"


def test_every_reply_has_an_id_safe_headers_and_a_log_line_without_the_visitor(app: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setenv("PROXY_HOPS", "1")
    monkeypatch.setattr(guard.log, "propagate", True)
    with caplog.at_level(logging.INFO, guard.log.name):
        r = call(app, "GET", "/api/v1/markets?state=KA", headers={"x-forwarded-for": "203.0.113.7"})
    line = json.loads(caplog.records[-1].message)
    assert line["id"] == r.headers["x-request-id"] and line["status"] == 200 and line["path"] == "/api/v1/markets"
    assert "203.0.113.7" not in caplog.text and "state=KA" not in caplog.text
    assert "script-src" not in r.headers["content-security-policy"] and "default-src 'self'" in r.headers["content-security-policy"]
    assert "access-control-allow-origin" not in r.headers, "other websites may not read the API with a visitor's browser"
    assert call(app, "GET", "/api/v1/crops").headers["x-request-id"] != r.headers["x-request-id"]


# ── Today's price and votes ──────────────────────────────────────────────────
@pytest.mark.parametrize("answer", [{"records": "none"}, {"records": [{"market": "Kadur"}]}, {"message": "down"}, []])
def test_live_survives_whatever_the_feed_sends(answer: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_get(self: Any, url: str, params: dict[str, Any]) -> httpx.Response:
        return httpx.Response(200, json=answer)

    monkeypatch.setenv("DATA_GOV_KEY", "test-key")
    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    live.cache.clear()
    r = get(f"/api/v1/live?market={KADUR}")
    assert r.status_code == 200 and r.json()["price"] is None


def test_live_gives_the_newest_price_and_never_logs_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    price = SITE.markets[KADUR]["price"]

    async def fake_get(self: Any, url: str, params: dict[str, Any]) -> httpx.Response:
        return httpx.Response(200, json={"records": [feed_row(price + 100, "20/12/2026")]})

    monkeypatch.setenv("DATA_GOV_KEY", "test-key")
    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    live.cache.clear()
    assert get(f"/api/v1/live?market={KADUR}").json() == {"price": price + 100, "date": "2026-12-20"}
    assert logging.getLogger("httpx").level >= logging.WARNING, "httpx logs whole addresses at INFO, and ours carry the key"
    live.cache.clear()


def test_one_vote_per_person_market_and_day_and_nothing_to_trace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = votes.Votes(tmp_path / "votes.sqlite")
    monkeypatch.setattr(votes, "STORE", store)
    monkeypatch.setenv("PROXY_HOPS", "1")
    app = site.build_app()
    send = lambda path, who, **body: call(app, "POST", path, json={"market": KADUR, "useful": True} | body, headers={"x-forwarded-for": who})  # noqa: E731
    assert send("/api/v1/feedback", "203.0.113.7").json() == {"ok": True, "counted": True}
    assert send("/api/v1/feedback", "203.0.113.7").json() == {"ok": True, "counted": False}
    assert send("/api/feedback", "203.0.113.7").json()["counted"] is False, "the older route counts the same votes"
    assert send("/api/v1/feedback", "198.51.100.2", useful=False).json()["counted"] is True
    is_problem(send("/api/v1/feedback", "203.0.113.7", market="xx-nowhere"), 404)
    is_problem(send("/api/v1/feedback", "203.0.113.7", useful="yes"), 422)
    totals = call(app, "GET", "/api/v1/feedback").json()
    assert (totals["yes"], totals["no"], totals["markets"]) == (1, 1, 1)
    today = dt.date.fromisoformat(votes.today())
    assert store.add(KADUR, True, "203.0.113.7", (today + dt.timedelta(days=3)).isoformat())
    with votes.closing(store._db()) as db:
        assert db.execute("SELECT COUNT(*) FROM seen").fetchone()[0] == db.execute("SELECT COUNT(*) FROM salts").fetchone()[0] == 1, "old hashes and salts are gone"
        assert db.execute("SELECT COUNT(*) FROM votes").fetchone()[0] == 3, "the votes stay"


def test_five_equal_votes_at_once_count_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = votes.Votes(tmp_path / "votes.sqlite")
    with ThreadPoolExecutor(5) as pool:
        counted = list(pool.map(lambda _: store.add(KADUR, True, "203.0.113.7", votes.today()), range(5)))
    assert sorted(counted) == [False] * 4 + [True] and store.totals()["yes"] == 1


def test_votes_say_they_are_off_without_lasting_storage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(votes, "STORE", None)
    assert "keeps no votes" in is_problem(get("/api/v1/feedback"), 404)


# ── The PDF report ───────────────────────────────────────────────────────────
def longest(lang: str) -> str:
    """The market whose report has the most text: the hardest one to keep on a page."""
    return max(list(SITE.markets)[::23] + JUDGED[::11], key=lambda i: len(json.dumps(report.content(i, lang, "sell", "2026-12-24") | {"chart": 0}, ensure_ascii=False)))


@pytest.mark.parametrize("lang", LANGS)
def test_the_report_is_one_page_in_every_language_with_every_letter(lang: str) -> None:
    import typst
    from fontTools.ttLib import TTFont

    ident = longest(lang)
    r = get(f"/api/v1/markets/{ident}/report.pdf?lang={lang}&role=buy")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
    assert f"mandiscreen-{ident}-{lang}.pdf" in r.headers["content-disposition"]
    said = report.content(ident, lang, "buy", "2026-12-24")
    pages = typst.compile(report.HERE / "report.typ", root=report.HERE, font_paths=[report.HERE / "fonts"], ignore_system_fonts=True, format="svg",
                          sys_inputs={"data": json.dumps(said, ensure_ascii=False)})
    assert not isinstance(pages, list) or len(pages) == 1, "more than one page"
    have = {c for f in (report.HERE / "fonts").glob("*-400.ttf") for c in TTFont(f).getBestCmap()}
    assert not {c for c in json.dumps(said | {"chart": said["chart"]["legend"]}, ensure_ascii=False) if ord(c) not in have and c not in "\u200c\u200d"}
    assert "{" not in "".join(v for v in said.values() if isinstance(v, str)), "a blank was not filled in"


def test_the_report_says_what_the_app_says() -> None:
    m = {"gapPct": -10.0, "rank": 0.95}
    assert [report.verdict_of(x) for x in (m, m | {"rank": 0.5}, {"gapPct": 5.0, "rank": 0.05}, {"gapPct": -20.0}, {"gapPct": 15.0}, {"gapPct": -2.0, "rank": 0.99}, {})] == ["low", "fair", "high", "low", "high", "fair", "unknown"]
    assert [report.kilo(v) for v in (2400, 2151, 700, 10000, 1995)] == ["₹24", "₹21.5", "₹7", "₹100", "₹20"]
    assert report.rupees(123456) == "₹1,23,456" and report.signed(-0.3) == "0%" and report.signed(-16.4) == "−16%"
    say = report.content("mh-lasalgaon", "en", "sell", "2027-01-31")
    assert any("days old" in line for line in say["others"]["lines"]), "an old price is called old"
    assert report.pdf("mh-lasalgaon", "ta", "sell", "2026-12-24") == report.pdf.__wrapped__("mh-lasalgaon", "ta", "sell", "2026-12-24"), "the same report is the same file"


# ── The contract ─────────────────────────────────────────────────────────────
def test_every_route_is_described_and_the_app_types_are_up_to_date() -> None:
    doc = get("/schema/openapi.json").json()
    routes = {(method, path) for path, ops in doc["paths"].items() for method in ops}
    assert len(routes) == 18 and all(p.startswith("/api/v1/") for _, p in routes)
    for path, ops in doc["paths"].items():
        for op in ops.values():
            assert "$ref" in json.dumps(op["responses"]["200"]) or path.endswith("report.pdf"), path
    assert ts_types.OUT.read_text(encoding="utf-8") == ts_types.render(), "run  python -m server.ts_types"


def test_training_libraries_are_not_needed_to_serve() -> None:
    code = "import sys\nfor n in ('sklearn','pandas','duckdb','optuna','shap','onnxruntime'): sys.modules[n]=None\nfrom server.models import models\nprint(len(models().stacks))"
    assert subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip() == "4"


fuzz = schemathesis.openapi.from_asgi("/schema/openapi.json", APP)
SCREEN = fuzz["/api/v1/screen"]["POST"]
seeded = settings(max_examples=40, derandomize=True, deadline=None, suppress_health_check=list(HealthCheck))


@fuzz.exclude(path="/api/v1/screen").parametrize()
@seeded
def test_no_request_breaks_the_server_or_its_description(case: Any) -> None:
    """Left out: Litestar answers OPTIONS with only one of a path's two methods."""
    case.call_and_validate(excluded_checks=[checks.allow_header_conformance])


@given(case=SCREEN.as_strategy())
@seeded
def test_no_prices_sent_break_the_server(case: Any) -> None:
    """On its own, because the library would otherwise list every edge of three lists of 275 values, which takes many minutes.
    A request that fits the description may still be refused: it cannot say that dates must run in order."""
    case.call_and_validate(excluded_checks=[checks.positive_data_acceptance, checks.allow_header_conformance])


anything = st.recursive(st.none() | st.booleans() | st.integers() | st.floats() | st.text(max_size=20), lambda inner: st.lists(inner, max_size=30) | st.dictionaries(st.text(max_size=8), inner, max_size=4), max_leaves=30)


@given(field=st.sampled_from(["crop", "state", "dates", "prices", "nearby", "market"]), value=anything)
@settings(seeded, max_examples=300)
def test_nonsense_in_any_field_is_refused_politely(field: str, value: Any) -> None:
    body = json.dumps(own_prices("mh-lasalgaon", 30) | {field: value})  # json.dumps also writes NaN and Infinity, which are not JSON
    r = call(APP, "POST", "/api/v1/screen", content=body.encode(), headers={"content-type": "application/json"})
    if field == "market" and value is None:
        assert r.status_code == 200
    else:
        assert is_problem(r, r.status_code) and r.status_code in (400, 404, 422), r.text
