"""Every request and reply of /api/v1 as a type. Litestar checks requests against them and writes /schema/openapi.json
from them; server/ts_types.py turns that into web/src/api-types.ts, so the app and the server cannot drift apart.

The published types refuse fields they do not know: a new field in the data files fails a test until it is described here.
Prices are rupees per 100 kg, dates are YYYY-MM-DD. docs/data-format.md explains each published field.
"""
from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from msgspec import UNSET, Meta, Struct, UnsetType, field

Crop = Literal["onion", "tomato", "potato", "carrot"]
State = Literal["TN", "KL", "KA", "AP", "TS", "MH"]
Kind = Literal["wholesale", "farmers"]
Flag = Literal["look", "repeat", "stale", "normal", "weak"]
Band = Literal["look", "borderline", "normal"]
Guard = Literal["above_peers", "thin_state", "variety_mismatch"]
Lang = Literal["en", "ta", "hi", "mr", "te", "kn", "ml"]
Role = Literal["sell", "buy"]
MarketId = Annotated[str, Meta(pattern=r"^[a-z0-9-]{2,120}$", examples=["mh-lasalgaon", "tomato-ka-kadur"])]
Day = Annotated[str, Meta(pattern=r"^\d{4}-\d{2}-\d{2}$", examples=["2026-12-20"])]


class Problem(Struct, omit_defaults=True):
    """Every error, in the RFC 9457 form (application/problem+json)."""
    title: str
    status: int
    detail: str
    type: str = "about:blank"
    errors: list[str] = field(default_factory=list)


# ── Published data ───────────────────────────────────────────────────────────
class Strict(Struct, forbid_unknown_fields=True, omit_defaults=True):
    pass


class Span(Strict):
    start: Day = field(name="from")
    to: Day


class Arrivals(Strict):
    t: float
    date: Day
    usual: float | UnsetType = UNSET


class Next(Strict):
    """What happened the last times a price here was this unusual."""
    kind: Literal["low", "high"]
    n: int
    better: int
    median: float
    source: Literal["market", "state"] = field(name="from")


class Clues(Strict):
    """The numbers behind a wholesale verdict, each as [last 25 prices, usual here]."""
    gap: tuple[float, float]
    moves: tuple[float, float]
    same: tuple[float, float]
    level: tuple[float, float]


class Market(Strict):
    id: str
    place: str
    name: str
    state: State
    district: str
    kind: Kind
    onion: Literal["big", "small", "tomato", "potato", "carrot"]
    price: float
    low: float
    high: float
    date: Day
    daysOld: int
    flag: Flag
    why: list[str]
    days: int
    first: Day
    local: str | UnsetType = UNSET
    districtLocal: str | UnsetType = UNSET
    label: str | UnsetType = UNSET
    lat: float | UnsetType = UNSET
    lon: float | UnsetType = UNSET
    exact: bool | UnsetType = UNSET
    near: float | UnsetType = UNSET
    nearCount: int | UnsetType = UNSET
    nearKm: float | UnsetType = UNSET
    gapPct: float | UnsetType = UNSET
    usualGapPct: float | UnsetType = UNSET
    rank: float | UnsetType = UNSET
    quiet: float | UnsetType = UNSET
    repeats: int | UnsetType = UNSET
    sameFor: int | UnsetType = UNSET
    drift: float | UnsetType = UNSET
    rain14: float | UnsetType = UNSET
    arrivals: Arrivals | UnsetType = UNSET
    next: Next | UnsetType = UNSET
    need: int | UnsetType = UNSET
    clues: Clues | UnsetType = UNSET
    guards: list[Guard] | UnsetType = UNSET
    borderline: bool | UnsetType = UNSET
    block: Span | UnsetType = UNSET
    past: list[Span] | UnsetType = UNSET


class Series(Strict):
    """A market's recent prices (p) by day (d), and the middle price of its nearby markets (n)."""
    d: list[Day]
    p: list[float]
    n: list[float | None]


class MarketPage(Struct):
    crop: Crop
    asOf: Day
    total: int
    cursor: str | None
    markets: list[Market]


# ── Crops and their tests ────────────────────────────────────────────────────
class CropInfo(Struct):
    id: Crop
    asOf: Day
    markets: int
    judged: int
    stopped: int
    states: list[State]


class Crops(Struct):
    crops: list[CropInfo]


class Rate(Struct):
    v: float
    lo: float
    hi: float


class StateResult(Struct):
    state: State
    markets: int
    ringsFound: float


class CropEvaluation(Struct):
    """The model tested on locked 2025-2026 prices with planted rings. ringsNeverSeen: rings of a kind left out of training."""
    crop: Crop
    trained: str
    tested: str
    blocks: int
    trainBlocks: int
    markets: int
    macroF1: Rate
    ringsFound: Rate
    flagsRight: Rate
    auprc: float
    mcc: float
    ece: float
    realFlagged: float
    abstain: float
    byState: list[StateResult]
    thin: list[State]
    ringsNeverSeen: dict[str, Rate]


# ── The model ────────────────────────────────────────────────────────────────
class Weight(Struct):
    feature: str
    value: float
    weight: float


class Limits(Struct):
    border: float
    look: float


class Explain(Struct):
    """A published verdict worked out again from the saved model and the exact numbers it saw."""
    id: str
    crop: Crop
    to: Day
    score: float
    limits: Limits
    band: Band
    flag: Literal["look", "repeat", "normal"]
    quiet: int
    guards: list[Guard]
    clues: Clues
    top: list[Weight]
    model: str


Price = Annotated[float, Meta(gt=0, le=1_000_000)]


class Screen(Struct, forbid_unknown_fields=True):
    """Your own prices to check. At least 25 days, oldest first. The model compares the last 25 with the market's own past,
    so send at least 125 days, or name the published market they come from and its history is used."""
    crop: Crop
    state: State
    dates: Annotated[list[dt.date], Meta(min_length=25, max_length=275)]
    prices: Annotated[list[Price], Meta(min_length=25, max_length=275)]
    nearby: Annotated[list[Price], Meta(min_length=25, max_length=275)]
    market: MarketId | None = None


class ScreenResult(Struct):
    """flag weak: not enough history to say (need = days needed). Rain and arrivals are not known here, so an answer can
    differ from the published one when the score is close to the limit."""
    crop: Crop
    state: State
    flag: Literal["look", "repeat", "normal", "weak"]
    days: int
    need: int
    band: Band | None = None
    quiet: int | None = None
    why: list[str] = []
    guards: list[Guard] = []
    clues: Clues | None = None
    top: list[Weight] = []


# ── Live price, votes, health ────────────────────────────────────────────────
class LivePrice(Struct, omit_defaults=True):
    """price null: the market has sent nothing we can use yet. unavailable: the feed was not asked, or did not answer."""
    price: int | None
    date: Day | UnsetType = UNSET
    unavailable: bool = False


class Vote(Struct, forbid_unknown_fields=True):
    market: MarketId
    useful: bool


class VoteCounted(Struct):
    """counted false: this person already voted on this market today, and that vote stands."""
    ok: bool
    counted: bool


class VoteTotals(Struct):
    yes: int
    no: int
    markets: int
    since: Day | None


# ── Alerts and cases ─────────────────────────────────────────────────────────
class Alert(Strict):
    """was and change (percent) come with a jump only. found: the day the refresh noticed it."""
    market: MarketId
    crop: Crop
    kind: Literal["look", "cleared", "jump", "stopped"]
    date: Day
    price: float
    found: Day
    was: float | UnsetType = UNSET
    change: float | UnsetType = UNSET


class Alerts(Strict):
    made: str
    days: int
    jump: int
    alerts: list[Alert]


class CaseCheck(Strict):
    """explains: an ordinary reason that may explain the pattern. open: it does not explain it. unknown: no data here."""
    id: Literal["old", "side", "rain", "glut", "around"]
    found: Literal["explains", "open", "unknown"]
    n: float | None


Outcome = Literal["ordinary_reason", "asked_market", "reported", "data_error"]


class Reviewed(Struct):
    outcome: Outcome
    at: str


class Case(Strict):
    market: MarketId
    crop: Crop
    made: Day
    judged: Span
    state: Literal["waiting for a person", "reviewed"]
    checks: list[CaseCheck]
    next: Literal["wait", "receipts", "ask", "data"]
    text: str
    writer: Literal["template", "claude", "none"]
    problems: list[str]
    log: list[str]
    review: Reviewed | None = None


class Cases(Struct):
    made: str
    cases: list[Case]


class Review(Struct, forbid_unknown_fields=True):
    outcome: Outcome
    note: Annotated[str, Meta(max_length=500)] = ""


class LogLine(Struct):
    id: int
    at: str
    actor: str
    action: str
    market: str
    judgedTo: Day
    outcome: Outcome
    note: str


class Subscription(Struct, forbid_unknown_fields=True):
    """endpoint: the address the browser made for this site. markets: everything it follows; an empty list stops it."""
    endpoint: Annotated[str, Meta(min_length=10, max_length=1000)]
    markets: Annotated[list[MarketId], Meta(max_length=50)]


class Subscribed(Struct):
    ok: bool
    markets: int


class ModelInfo(Struct):
    crop: Crop
    sha256: str
    markets: int
    inStep: bool


class Health(Struct):
    ok: bool
    markets: int
    asOf: dict[str, Day]
    models: list[ModelInfo]
    livePrices: bool
    votes: bool
    push: str | None  # the public key browsers need to subscribe; null: no notifications here
