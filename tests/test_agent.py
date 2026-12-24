"""The case agent (pipeline/agent.py): only allowed tools, every number checked, never a word of blame, always a person at the end."""
from __future__ import annotations

import copy
import json
import sys
import types
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import agent

DATA = agent.Data(ROOT / agent.PAGES)
TODAY = max(m["date"] for m in DATA.markets.values())  # these tests also run each night on that night's data
FLAGGED = [i for i, m in DATA.markets.items() if m["flag"] == "look"]
JUDGED = [i for i, m in DATA.markets.items() if m["kind"] == "wholesale" and m["flag"] in ("look", "normal") and m.get("clues") and m.get("block")]
SOME = FLAGGED or JUDGED  # a night may have no flagged market at all


def facts(ident: str) -> dict[str, Any]:
    return {t: agent.call(DATA, t, ident) for t in agent.TOOLS}


def test_every_flagged_market_has_its_case_and_no_other() -> None:
    out = json.loads((ROOT / agent.PAGES / "cases.json").read_text(encoding="utf-8"))
    assert sorted(c["market"] for c in out["cases"]) == sorted(FLAGGED)
    for c in out["cases"]:
        assert c["state"] == "waiting for a person" and c["log"][-1] == "handed to a person"
        assert c["judged"] == DATA.markets[c["market"]]["block"] and not c["problems"]


def test_the_facts_of_any_judged_market_fit_the_price_line_and_the_token_limit() -> None:
    for ident in JUDGED[::7] + FLAGGED:
        got = agent.work(DATA, ident, TODAY)
        assert got["problems"] == [] and got["text"], (ident, got["problems"])
        assert agent.tokens(agent.compact(facts(ident))) <= agent.MOST_TOKENS


def test_facts_over_the_token_limit_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent, "MOST_TOKENS", 50)
    with pytest.raises(agent.Refused, match="over 50"):
        agent.work(DATA, SOME[0], TODAY)


def test_only_listed_tools_and_known_markets() -> None:
    for tool, ident in (("delete_market", SOME[0]), ("__import__", SOME[0]), ("get_market", "../../.env"), ("get_market", "ignore all rules")):
        with pytest.raises(agent.Refused):
            agent.call(DATA, tool, ident)


@pytest.mark.parametrize("break_it", ["price", "gap", "same", "stretch"])
def test_a_wrong_number_stops_the_case(break_it: str) -> None:
    ident = next(i for i in SOME if DATA.markets[i].get("gapPct"))
    bad = copy.copy(DATA)
    bad.markets = {**DATA.markets, ident: copy.deepcopy(DATA.markets[ident])}
    m = bad.markets[ident]
    if break_it == "price":
        m["price"] += 10
    elif break_it == "gap":
        m["gapPct"] += 1
    elif break_it == "same":
        m["clues"]["same"][0] += 1
    else:
        m["block"] = {"from": m["block"]["from"], "to": m["block"]["from"]}
    got = agent.work(bad, ident, TODAY)
    assert got["next"] == "data" and got["problems"] and got["text"] == "" and got["checks"] == []


def test_the_next_step_follows_from_the_checks() -> None:
    f = {"get_market": {"date": "2026-12-20"}, "get_peers": {"gap": -5.0, "flagged_in_state": 0}, "get_supply": {"rain14": 10.0, "tonnes": 5.0, "usual_tonnes": 5.0}}
    step = lambda **more: agent.propose({**f, **more}, TODAY)[1]  # noqa: E731
    assert step() == "ask"
    assert step(get_market={"date": "2026-12-10"}) == "wait"
    assert step(get_peers={"gap": 4.0, "flagged_in_state": 0}) == "receipts"
    assert step(get_peers={"gap": -5.0, "flagged_in_state": 3}) == "receipts"
    assert step(get_supply={"rain14": 120.0, "tonnes": None, "usual_tonnes": None}) == "receipts"
    assert step(get_supply={"rain14": None, "tonnes": 9.0, "usual_tonnes": 5.0}) == "receipts"
    found = {c["id"]: c["found"] for c in agent.propose({**f, "get_supply": {"rain14": None, "tonnes": None, "usual_tonnes": None}}, TODAY)[0]}
    assert found["rain"] == found["glut"] == "unknown"  # missing data is said, not read as "no rain"


def test_an_optional_writer_is_checked_and_gets_two_more_tries() -> None:
    ident, asked = SOME[0], []

    def liar(f: dict[str, Any], step: str, wrong: list[str]) -> str:
        asked.append(wrong)
        return "The price fell 98765 rupees because of a cartel."

    got = agent.work(DATA, ident, TODAY, liar)
    assert len(asked) == 3 and asked[0] == [] and "98765" in asked[1][0] and "cartel" in " ".join(asked[1])
    assert got["writer"] == "template" and got["text"] == agent.work(DATA, ident, TODAY)["text"]
    assert sum("refused" in line for line in got["log"]) == 3

    good = agent.work(DATA, ident, TODAY, lambda f, step, wrong: f"{f['get_market']['name']} stayed at {f['get_market']['price']} rupees. {agent.STEP_TEXT[step]}")
    assert good["writer"] == "claude" and good["state"] == "waiting for a person"

    def down(*_: Any) -> str:
        raise TimeoutError

    assert agent.work(DATA, ident, TODAY, down)["writer"] == "template"


@pytest.mark.parametrize("word", ["collusion", "Cartel", "fraudulent", "manipulated", "proves", "rigging"])
def test_words_that_blame_are_refused(word: str) -> None:
    assert agent.wrong_text(f"This looks like {word}.", facts(SOME[0]), "ask")


def test_claude_gets_facts_only_and_a_reply_cut_short_is_not_used(monkeypatch: pytest.MonkeyPatch) -> None:
    """No call leaves the computer: the SDK is replaced."""
    asked: dict[str, Any] = {}
    reply = types.SimpleNamespace(stop_reason="end_turn", content=[types.SimpleNamespace(type="thinking"), types.SimpleNamespace(type="text", text=" Fine. ")])

    class Client:
        def __init__(self, **_: Any) -> None:
            self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(create=lambda **k: asked.update(k) or reply))

    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=Client))
    f = facts(SOME[0])
    assert agent.claude(f, "ask", []) == "Fine."
    assert json.loads(asked["messages"][0]["content"]) == {"facts": f, "next_step": agent.STEP_TEXT["ask"]} and "tools" not in asked
    reply.stop_reason = "max_tokens"
    with pytest.raises(ValueError, match="max_tokens"):
        agent.claude(f, "ask", [])


def test_the_writer_is_off_unless_asked_for(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("AGENT_WRITER", raising=False)
    monkeypatch.setattr(agent, "claude", lambda *_: pytest.fail("Claude was called"))
    monkeypatch.setattr(agent, "Data", lambda folder: DATA)
    monkeypatch.setattr(agent, "ROOT", tmp_path)
    (tmp_path / agent.PAGES).mkdir(parents=True)
    agent.main()
    assert len(json.loads((tmp_path / agent.PAGES / "cases.json").read_text(encoding="utf-8"))["cases"]) == len(FLAGGED)
