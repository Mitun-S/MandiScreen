"""The one-page PDF report for a market, in the reader's language.

Every sentence comes from the app's own language files (web/src/i18n), and the rules that pick them are the app's
(web/src/sentences.ts, data.ts verdictOf), so the report says what the screen says. Typst lays it out with the app's
fonts (server/fonts, SIL Open Font License); nothing is fetched and no system font is used.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

import typst

from server.published import ROOT, SITE, read

HERE = Path(__file__).resolve().parent
WORDS = ROOT / "web" / "src" / "i18n"
STATE_LANG = {"TN": "ta", "KL": "ml", "KA": "kn", "AP": "te", "TS": "te", "MH": "mr"}
FLAG = {"look": "quiet.look", "repeat": "quiet.repeat", "stale": "board.old", "normal": "quiet.normal", "weak": "quiet.weak"}
GUARD = {"above_peers": "clue.above", "thin_state": "clue.thin", "variety_mismatch": "clue.variety"}
HELPLINE = "1800-180-1551"  # web/src/help.ts
STALE_REPORTS = 4
FRESH_DAYS = 7
GAP_DAYS = 21  # the chart line breaks where reports stop for longer, so it never invents prices


def half_up(x: float) -> int:
    return math.floor(x + 0.5)  # as Math.round in the app


def grouped(n: int) -> str:
    """Indian digit groups: 1,23,456."""
    s = str(abs(n))
    head, tail = s[:-3], s[-3:]
    while len(head) > 2:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return ("-" if n < 0 else "") + (f"{head},{tail}" if head else tail)


def rupees(per100: float) -> str:
    return f"₹{grouped(half_up(per100))}"


def kilo(per100: float) -> str:
    tenths = half_up(per100 / 10)
    return f"₹{grouped(tenths // 10)}" + (f".{tenths % 10}" if tenths % 10 else "")


def signed(v: float) -> str:
    n = half_up(abs(v))
    return f"{'' if n == 0 else '+' if v > 0 else '−'}{n}%"


def verdict_of(m: dict[str, Any]) -> str:
    """web/src/data.ts verdictOf: low, fair, high or unknown."""
    gap, rank = m.get("gapPct"), m.get("rank")
    if gap is None:
        return "unknown"
    if rank is not None:
        return "low" if rank >= 0.9 and gap <= -3 else "high" if rank <= 0.1 and gap >= 3 else "fair"
    return "low" if gap <= -15 else "high" if gap >= 15 else "fair"


@lru_cache(maxsize=8)
def words(lang: str) -> dict[str, str]:
    return read(WORDS / "en.json") | read(WORDS / f"{lang}.json")


@lru_cache(maxsize=1)
def date_forms() -> dict[str, list[str]]:
    return read(HERE / "dates.json")


class Teller:
    """The app's sentences about one market."""

    def __init__(self, m: dict[str, Any], lang: str, today: str) -> None:
        self.m, self.lang, self.words = m, lang, words(lang)
        self.age = max(0, (dt.date.fromisoformat(today) - dt.date.fromisoformat(m["date"])).days)  # web/src/age.ts
        self.onion = m["onion"] in ("big", "small")

    def t(self, key: str, **blanks: Any) -> str:
        text = self.words[key]
        for name, value in blanks.items():
            text = text.replace("{" + name + "}", str(value))
        return text

    def day(self, iso: str) -> str:
        d = dt.date.fromisoformat(iso)
        return date_forms()[self.lang][d.month - 1].format(d=d.day, y=d.year)

    def where(self) -> str:
        m, home = self.m, STATE_LANG[self.m["state"]]
        local = m.get("districtLocal") if home == self.lang or (self.lang == "hi" and home == "mr") else None
        kind = (self.lang == "en" and m.get("label")) or self.t(f"kind.{m['kind']}")
        return f"{kind} · {local or m['district']}, {self.t('state.' + m['state'])} · {self.t('onion.' + m['onion'])}"

    def gap(self) -> str:
        gap = half_up(self.m.get("gapPct") or 0)
        return self.t("price.below" if gap < 0 else "price.above", n=abs(gap)) if gap else self.t("price.same")

    def flag(self) -> str:
        return self.t("board.ok" if self.m["kind"] == "farmers" and self.m["flag"] == "normal" else FLAG[self.m["flag"]])

    def pattern(self) -> str:
        m = self.m
        if m["kind"] == "farmers":
            if m["flag"] == "weak":
                return ""
            if m.get("drift") is None:
                return self.t("board.fresh" if m.get("sameFor", 0) < 4 else "board.inline")
            return self.t("board.meter", n=half_up(abs(m["drift"])))
        return "" if m.get("quiet") is None else self.t("quiet.meter", n=half_up(m["quiet"]))

    def reasons(self) -> list[str]:
        m, out = self.m, []
        for w in m["why"]:
            blanks = {"repeat": {"n": m.get("repeats", 0)}, "same": {"n": m.get("sameFor", 0)}, "days": {"n": m["days"], "need": m.get("need", 0)}}.get(w, {})
            out.append(self.t(f"why.{w}", **({"n": half_up(abs(m.get("drift") or 0))} if w in ("up", "down") else blanks)))
        return out

    def others(self) -> list[str]:
        """Harmless explanations (web/src/Extra.tsx, OtherReasons)."""
        m, out = self.m, []
        if m.get("rain14") is not None:
            mm = m["rain14"]
            out.append(self.t("check.rain.heavy" if mm >= 100 else "check.rain.some" if mm >= 10 else "check.rain.none", n=half_up(mm)))
        if m["flag"] in ("repeat", "stale"):
            out.append(self.t("check.fresh.bad"))
        elif m["flag"] != "weak" and self.age <= FRESH_DAYS:
            out.append(self.t("check.fresh.ok"))
        if self.age > FRESH_DAYS:
            out.append(self.t("price.old", n=self.age))
        if self.onion:
            a = m.get("arrivals")
            usual = a.get("usual") if a else None
            key = "check.arrivals" if not a else "check.arrivals.only" if not usual else "check.arrivals.high" if a["t"] >= usual * 1.5 else "check.arrivals.low" if a["t"] <= usual * 0.5 else "check.arrivals.same"
            out.append(self.t(key, n=grouped(half_up(a["t"])) if a else 0, m=grouped(half_up(usual or 0))))
        return out

    def clues(self, board_limit: float) -> dict[str, Any] | None:
        """web/src/Why.tsx: the numbers behind the second answer, with its notes."""
        m, c, board = self.m, self.m.get("clues"), self.m["kind"] == "farmers"
        if c:
            of = lambda v: self.t("clue.of", n=half_up(v), m=24)  # noqa: E731
            pct = lambda v: f"{v:g}%"  # noqa: E731
            rows = [["clue.gap", *map(pct, c["gap"])], ["clue.moves", *(str(half_up(v)) for v in c["moves"])], ["clue.same", *map(of, c["same"])], ["clue.level", *map(signed, c["level"])]]
        elif board and m["flag"] != "weak":
            rows = [["clue.run", str(m.get("sameFor", 1)), str(STALE_REPORTS)], ["clue.drift", "–" if m.get("drift") is None else signed(m["drift"]), f"{board_limit:g}%"]]
        else:
            return None
        notes = [self.t("clue.border")] if m.get("borderline") else []
        notes += [self.t(GUARD[g]) for g in m.get("guards", [])] if m["flag"] == "normal" else []
        return {"title": self.t("clue.title"), "head": [self.t("clue.sign"), self.t("clue.now" if board else "chart.judged"), self.t("clue.limit" if board else "clue.usual")],
                "rows": [[self.t(r[0]), *r[1:]] for r in rows], "notes": notes, "foot": self.t("clue.board" if board else "clue.ai")}

    def next(self, role: str) -> dict[str, Any] | None:
        x = self.m.get("next")
        if not x:
            return None
        key = f"next.{x['kind']}" + (".state" if x["from"] == "state" else "")
        change = f"{'+' if x['median'] > 0 else '−' if x['median'] < 0 else ''}{abs(x['median']):g}"
        return {"title": self.t(f"next.title.{role}"), "lines": [self.t(key, n=x["n"], k=x["better"]), self.t("next.median", n=change), self.t("next.note" if self.onion else "next.note.crop")]}


def chart(m: dict[str, Any], series: dict[str, Any], day: Any, width: int = 700, height: int = 230) -> dict[str, Any] | None:
    """The price line and the nearby price as a drawing without words; Typst writes the labels beside it."""
    if len(series["d"]) < 2:
        return None
    t = [dt.date.fromisoformat(d).toordinal() for d in series["d"]]
    top = max([*series["p"], *(v for v in series["n"] if v is not None)]) * 1.05
    step = next((s for s in (200, 500, 1000, 2000, 2500, 5000, 10000) if top / s <= 5), 20000)
    x = lambda v: (v - t[0]) / max(1, t[-1] - t[0]) * width  # noqa: E731
    y = lambda v: height - v / top * height  # noqa: E731

    def line(values: list[float | None]) -> str:
        out, prev = [], None
        for when, v in zip(t, values, strict=True):
            if v is not None:
                out.append(f"{'L' if prev is not None and when - prev < GAP_DAYS else 'M'}{x(when):.1f} {y(v):.1f}")
                prev = when
        return "".join(out)

    def band(span: dict[str, str], color: str) -> str:
        a, b = (min(width, max(0.0, x(dt.date.fromisoformat(span[k]).toordinal()))) for k in ("from", "to"))
        return f'<rect x="{a:.1f}" y="0" width="{max(2, b - a):.1f}" height="{height}" fill="{color}"/>' if b > 0 else ""

    marks = [i * step for i in range(int(top // step) + 1)]
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">']
    svg += [band(s, "#f0dfc4") for s in m.get("past", [])] + ([band(m["block"], "#f3e3ec")] if m.get("block") else [])
    svg += [f'<line x1="0" x2="{width}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#d9cfd5" stroke-width="1"/>' for v in marks]
    svg += [f'<path d="{line(series["n"])}" fill="none" stroke="#7b7480" stroke-width="2" stroke-dasharray="6 4"/>',
            f'<path d="{line(series["p"])}" fill="none" stroke="#a3195b" stroke-width="2.4"/>', "</svg>"]
    return {"svg": "".join(svg), "marks": [{"at": y(v) / height, "text": kilo(v)} for v in marks], "from": day(series["d"][0]), "to": day(series["d"][-1])}


def content(ident: str, lang: str, role: str, today: str) -> dict[str, Any]:
    m = SITE.markets[ident]
    page, say = SITE.pages[SITE.crop_of[ident]], Teller(m, lang, today)
    t = say.t
    rows = [[t("price.date", date=say.day(m["date"])), f"{t('price.kilo', price=kilo(m['price']))} ({t('price.quintal', price=rupees(m['price']))})"]]
    if m.get("near") is not None:
        rows.append([t("price.near", price=kilo(m["near"])), say.gap()])
    near = t("clue.near", n=m["nearCount"], km=half_up(m["nearKm"])) if m.get("nearCount") and m.get("nearKm") is not None else ""
    verdict = verdict_of(m)
    return {
        "lang": lang, "title": t("slip.title") if say.onion else t("slip.title.crop", crop=t(f"crop.{m['onion']}")),
        "date": say.day(page["asOf"]), "name": m["name"] + (f", {m['local']}" if m.get("local") else ""), "where": say.where(), "rows": rows,
        "answers": [
            {"ask": t("q1.sell" if role == "sell" else "q1.buy"), "say": t(f"verdict.{verdict}"), "more": near,
             "tone": "plain" if verdict in ("fair", "unknown") else "good" if (verdict == "low") == (role == "buy") else "bad"},
            {"ask": t("q2.board" if m["kind"] == "farmers" else "q2"), "say": say.flag(), "more": say.pattern(), "tone": "bad" if m["flag"] in ("look", "repeat", "stale") else "plain"},
        ],
        "reasons": " ".join(say.reasons()), "clues": say.clues(page["boardLimit"]), "next": say.next(role),
        "others": {"title": t("check.title"), "lines": say.others()},
        "chart": {"title": t("chart.title"), "drawing": chart(m, SITE.series(ident), say.day), "legend": [t("chart.this"), t("chart.near"), t("chart.judged") if m.get("block") else "", t("chart.past") if m.get("past") else ""]},
        "ask": f"{t('why.notproof')} {t('act.ask.board' if m['kind'] == 'farmers' else 'act.ask')}",
        "foot": [t("foot.source"), t("foot.notgov"), t("act.call", phone=HELPLINE)],
    }


@lru_cache(maxsize=64)
def pdf(ident: str, lang: str, role: str, today: str) -> bytes:
    """The same market, language, role and day always give the same bytes."""
    made = dt.datetime.combine(dt.date.fromisoformat(SITE.pages[SITE.crop_of[ident]]["asOf"]), dt.time(), dt.UTC)
    return typst.compile(HERE / "report.typ", root=HERE, font_paths=[HERE / "fonts"], ignore_system_fonts=True, timestamp=made,
                         sys_inputs={"data": json.dumps(content(ident, lang, role, today), ensure_ascii=False)})
