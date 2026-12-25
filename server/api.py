"""The /api/v1 routes: typed, documented at /schema/openapi.json, the same answers as the published files for every crop."""
from __future__ import annotations

import datetime as dt
import logging
from bisect import bisect_right
from typing import Annotated, Any

import msgspec
from litestar import Request, Response, Router, get, post
from litestar.datastructures import CacheControlHeader
from litestar.exceptions import HTTPException, NotAuthorizedException, NotFoundException, ServiceUnavailableException, ValidationException
from litestar.openapi.datastructures import ResponseSpec
from litestar.openapi.plugins import JsonRenderPlugin
from litestar.params import Parameter

from server import live, push, reviews, votes
from server.models import MODEL_DIR, models
from server.published import PAGES, SITE, read
from server.schema import (
    Alerts,
    Case,
    Cases,
    Crop,
    CropEvaluation,
    CropInfo,
    Crops,
    Explain,
    Flag,
    Health,
    Kind,
    Lang,
    LivePrice,
    LogLine,
    Market,
    MarketId,
    MarketPage,
    ModelInfo,
    Problem,
    Rate,
    Review,
    Reviewed,
    Role,
    Screen,
    ScreenResult,
    Series,
    State,
    StateResult,
    Subscribed,
    Subscription,
    Vote,
    VoteCounted,
    VoteTotals,
)

BODY_MAX = 16 * 1024
INDIA = dt.timezone(dt.timedelta(hours=5, minutes=30))
log = logging.getLogger("mandiscreen.api")
FIVE_MINUTES = CacheControlHeader(public=True, max_age=300)
NO_STORE = CacheControlHeader(no_store=True)


def _problem(what: str) -> ResponseSpec:
    return ResponseSpec(data_container=Problem, description=what, media_type="application/problem+json", generate_examples=False)


LIMITED = {429: _problem("Too many requests this minute")}
UNKNOWN = {404: _problem("Unknown market")}
INVALID = {400: _problem("The request could not be read"), 422: _problem("A value is not one of those allowed")}
SENT = {413: _problem("More than 16 KB"), 415: _problem("Not JSON")}


# ── Errors ───────────────────────────────────────────────────────────────────
TITLES = {400: "Bad request", 401: "Not allowed", 404: "Not found", 405: "Method not allowed", 413: "Too large", 415: "Unsupported media type", 422: "Invalid value", 500: "Something went wrong here", 503: "Not available"}


def problem(request: Request, exc: Exception) -> Response[Problem]:
    """Every error on /api/ as RFC 9457. A fault of ours is logged and told without its details."""
    status = exc.status_code if isinstance(exc, HTTPException) else 500
    errors: list[str] = []
    if isinstance(exc, ValidationException):
        extra = exc.extra if isinstance(exc.extra, list) else []
        errors = [": ".join(str(e[k]) for k in ("key", "message") if e.get(k)) for e in extra if isinstance(e, dict)]
        status, detail = 422, "Some values are missing or not allowed." if errors else str(exc.detail)
    elif status >= 500 and not isinstance(exc, HTTPException):
        log.error("failed on %s %s", request.method, request.url.path, exc_info=exc)
        detail = "The error was noted. Please try again later."
    else:
        detail = str(getattr(exc, "detail", "")) or TITLES.get(status, "Error")
    headers = {k: v for k, v in (getattr(exc, "headers", None) or {}).items() if k.lower() in ("allow", "retry-after")}
    body = Problem(TITLES.get(status, "Error"), status, detail, errors=errors)
    return Response(body, status_code=status, media_type="application/problem+json", headers={**headers, "Cache-Control": "no-store"})


def known(ident: str) -> dict[str, Any]:
    m = SITE.markets.get(ident)
    if m is None:
        old = SITE.stopped.get(ident)
        raise NotFoundException(f"This market stopped reporting on {old['date']}." if old else "No published market has this id.")
    return m


# ── Data ─────────────────────────────────────────────────────────────────────
@get("/health", cache_control=NO_STORE, sync_to_thread=True, summary="What this server holds and what is switched on")
def health() -> Health:
    held = models()
    return Health(ok=True, markets=len(SITE.markets), asOf={c: p["asOf"] for c, p in SITE.pages.items()},
                  models=[ModelInfo(c, held.hash[c], len(held.facts[c]["markets"]), held.in_step(c)) for c in PAGES if c in held.stacks],
                  livePrices=bool(live.key()), votes=votes.STORE is not None, push=push.STORE.public if push.STORE else None)


@get("/crops", cache_control=FIVE_MINUTES, sync_to_thread=False, responses=LIMITED, summary="Every crop, how much of it is live and judged")
def crops() -> Crops:
    return Crops([CropInfo(c, p["asOf"], len(p["markets"]), sum(m["flag"] != "weak" for m in p["markets"]), p["totals"]["stopped"],
                           [s["id"] for s in p["states"] if s["markets"]]) for c, p in SITE.pages.items()])


@get("/markets", cache_control=FIVE_MINUTES, sync_to_thread=False, responses=INVALID | LIMITED, summary="Markets of one crop, in order of id")
def markets(
    crop: Crop = "onion",
    in_state: Annotated[State | None, Parameter(query="state")] = None,  # Litestar keeps the name "state" for itself
    kind: Kind | None = None,
    flag: Flag | None = None,
    limit: Annotated[int, Parameter(ge=1, le=500)] = 100,
    cursor: Annotated[str | None, Parameter(max_length=120, description="The cursor of the page before")] = None,
) -> MarketPage:
    want = {k: v for k, v in (("state", in_state), ("kind", kind), ("flag", flag)) if v}
    ids = [i for i in SITE.sorted_ids[crop] if all(SITE.markets[i][k] == v for k, v in want.items())]
    start = bisect_right(ids, cursor) if cursor else 0
    page = ids[start:start + limit]
    more = start + limit < len(ids)
    return MarketPage(crop, SITE.pages[crop]["asOf"], len(ids), page[-1] if more else None, [msgspec.convert(SITE.markets[i], Market) for i in page])


@get("/markets/{market_id:str}", cache_control=FIVE_MINUTES, sync_to_thread=False, responses=UNKNOWN | INVALID | LIMITED, summary="One market, exactly as published")
def market(market_id: MarketId) -> Market:
    return msgspec.convert(known(market_id), Market)


@get("/markets/{market_id:str}/series", cache_control=FIVE_MINUTES, sync_to_thread=True, responses=UNKNOWN | INVALID | LIMITED, summary="Its recent prices beside the nearby price")
def series(market_id: MarketId) -> Series:
    known(market_id)
    return msgspec.convert(SITE.series(market_id), Series)


@get("/markets/{market_id:str}/explain", cache_control=FIVE_MINUTES, sync_to_thread=True, summary="Its verdict worked out again by the saved model",
     responses=UNKNOWN | INVALID | LIMITED | {503: _problem("The published verdicts come from another model than this server holds")})
def explain(market_id: MarketId) -> Explain:
    m = known(market_id)
    held = models()
    if not held.in_step(SITE.crop_of[market_id]):
        raise ServiceUnavailableException("The published verdicts come from another model than this server holds.")
    got = held.explain(market_id)
    if got is None:
        why = "Farmers' markets post an official price, so the AI does not judge them." if m["kind"] == "farmers" else "This market does not have enough days of prices for the AI yet."
        raise NotFoundException(why)
    return got


@get("/markets/{market_id:str}/report.pdf", cache_control=FIVE_MINUTES, sync_to_thread=True, media_type="application/pdf", summary="A one-page report to print or share",
     responses=UNKNOWN | INVALID | LIMITED)
def report(market_id: MarketId, lang: Lang = "en", role: Role = "sell") -> Response[bytes]:
    from server.report import pdf  # Typst is loaded only when someone asks for a report

    known(market_id)
    name = f'attachment; filename="mandiscreen-{market_id}-{lang}.pdf"'
    return Response(pdf(market_id, lang, role, dt.datetime.now(INDIA).date().isoformat()), media_type="application/pdf", headers={"Content-Disposition": name})


@get("/evaluation/{crop:str}", cache_control=FIVE_MINUTES, sync_to_thread=True, responses=INVALID | LIMITED, summary="How the crop's model did on locked 2025-2026 prices")
def evaluation(crop: Crop) -> CropEvaluation:
    ai = SITE.tests[crop]["ai"]
    if crop == "onion":
        unseen = {k: Rate(**v) for k, v in SITE.validation["newRing"].items()}
    else:
        left_out = read(MODEL_DIR / "multicrop_eval_report.json")["crops"][crop]["leave_one_ring_type_out"]
        unseen = {k: Rate(v["deployed_recall"], *v["deployed_recall_ci"]) for k, v in left_out.items()}
    rates: dict[str, Any] = {k: Rate(**ai[k]) for k in ("macroF1", "ringsFound", "flagsRight")}
    plain: dict[str, Any] = {k: ai[k] for k in ("trained", "tested", "blocks", "trainBlocks", "markets", "auprc", "mcc", "ece", "realFlagged", "abstain", "thin")}
    return CropEvaluation(crop=crop, **plain, **rates, byState=[StateResult(s["state"], s["markets"], s["ringsFound"]) for s in ai["byState"]], ringsNeverSeen=unseen)


# ── The model on a visitor's own prices ──────────────────────────────────────
@post("/screen", status_code=200, cache_control=NO_STORE, sync_to_thread=True, responses=INVALID | SENT | UNKNOWN | LIMITED, summary="Check a price series of your own")
def screen(data: Screen) -> ScreenResult:
    if not len(data.dates) == len(data.prices) == len(data.nearby):
        raise ValidationException("dates, prices and nearby must have the same length.")
    if any(b <= a for a, b in zip(data.dates, data.dates[1:], strict=False)):
        raise ValidationException("dates must run from old to new, each day once.")
    if data.dates[-1] > dt.datetime.now(dt.UTC).date() + dt.timedelta(days=1) or data.dates[0].year < 2000:
        raise ValidationException("dates must lie between 2000 and today.")
    if data.market:
        m = known(data.market)
        if SITE.crop_of[data.market] != data.crop or m["state"] != data.state:
            raise ValidationException("This market is published for another crop or state.")
        if m["kind"] != "wholesale":
            raise ValidationException("Farmers' markets post an official price, so the AI does not judge them.")
    return models().screen(data)


# ── Today's price and votes ──────────────────────────────────────────────────
@get("/live", responses=UNKNOWN | INVALID | LIMITED, summary="Today's price from data.gov.in, if the market has sent one")
async def live_price(market: MarketId) -> Response[LivePrice]:
    known(market)
    body, seconds = await live.todays_price(market)
    return Response(msgspec.convert(body, LivePrice), headers={"Cache-Control": f"public, max-age={seconds}"})


NO_VOTES = {404: _problem("Unknown market, or this server keeps no votes")}


def kept() -> votes.Votes:
    if votes.STORE is None:
        raise NotFoundException("This server keeps no votes.")
    return votes.STORE


@post("/feedback", status_code=200, cache_control=NO_STORE, sync_to_thread=True, responses=INVALID | SENT | NO_VOTES | LIMITED, summary="Was this useful? One vote per person, market and day")
def vote(data: Vote, request: Request) -> VoteCounted:
    store = kept()
    known(data.market)
    return VoteCounted(ok=True, counted=store.add(data.market, data.useful, str(request.scope.get("visitor", "")), votes.today()))


@get("/feedback", cache_control=FIVE_MINUTES, sync_to_thread=True, responses=NO_VOTES | LIMITED, summary="All votes so far")
def vote_totals() -> VoteTotals:
    return VoteTotals(**kept().totals())


# ── Alerts and cases ─────────────────────────────────────────────────────────
@get("/alerts", cache_control=FIVE_MINUTES, sync_to_thread=False, responses=LIMITED, summary="What changed in the last days, newest first")
def alerts() -> Alerts:
    return msgspec.convert(SITE.alerts, Alerts)


@post("/alerts/subscription", status_code=200, cache_control=NO_STORE, sync_to_thread=True, summary="Follow markets with notifications, or stop",
      responses=INVALID | SENT | LIMITED | {404: _problem("Unknown market, or this server sends no notifications"), 503: _problem("No room for more")})
def subscribe(data: Subscription) -> Subscribed:
    if push.STORE is None:
        raise NotFoundException("This server sends no notifications.")
    if not push.allowed(data.endpoint):
        raise ValidationException("endpoint is not an address of a browser's push service.")
    for ident in data.markets:
        known(ident)
    try:
        return Subscribed(True, push.STORE.follow(data.endpoint, data.markets, SITE.alerts["made"]))
    except OverflowError:
        raise ServiceUnavailableException("No room for more followers.") from None


def all_cases() -> list[Case]:
    done = reviews.STORE.latest() if reviews.STORE else {}
    out = []
    for c in SITE.cases["cases"]:
        seen = done.get((c["market"], c["judged"]["to"]))
        out.append(msgspec.convert(c | ({"state": "reviewed", "review": seen} if seen else {}), Case))
    return out


NO_CASE = {404: _problem("No case for this market")}


@get("/cases", cache_control=FIVE_MINUTES, sync_to_thread=True, responses=LIMITED, summary="Every flagged market as a case for a person")
def cases() -> Cases:
    return Cases(SITE.cases["made"], all_cases())


def one_case(ident: str) -> Case:
    got = next((c for c in all_cases() if c.market == ident), None)
    if got is None:
        raise NotFoundException("There is no case for this market.")
    return got


@get("/cases/{market_id:str}", cache_control=NO_STORE, sync_to_thread=True, responses=NO_CASE | INVALID | LIMITED, summary="One case: the checks, the next step and how it was made")
def case(market_id: MarketId) -> Case:
    return one_case(market_id)


OWNER = {401: _problem("The owner's token is missing or wrong"), 404: _problem("No case for this market, or this server keeps no reviews")}


def owner(request: Request) -> tuple[reviews.Reviews, str]:
    if reviews.STORE is None:
        raise NotFoundException("This server keeps no reviews.")
    token = reviews.owner(request.headers.get("authorization"))
    if token is None:
        raise NotAuthorizedException("Send the owner's token as Authorization: Bearer ...")
    return reviews.STORE, token


@post("/cases/{market_id:str}/review", status_code=200, cache_control=NO_STORE, sync_to_thread=True, responses=INVALID | SENT | OWNER | LIMITED, summary="Close a case (the site's owner)")
def review(market_id: MarketId, data: Review, request: Request) -> Reviewed:
    store, token = owner(request)
    return Reviewed(**store.add(token, market_id, one_case(market_id).judged.to, data.outcome, data.note))


@get("/audit", cache_control=NO_STORE, sync_to_thread=True, responses=OWNER | LIMITED, summary="The last 500 reviews with their notes (the site's owner)")
def audit(request: Request) -> list[LogLine]:
    return [msgspec.convert(line, LogLine) for line in owner(request)[0].log()]


def exact(doc: dict[str, Any]) -> dict[str, Any]:
    """What a request may hold, as msgspec itself checks it. Litestar's own description leaves out that unknown fields are
    refused and that every price must be above zero (found by the fuzzing in tests/test_api.py)."""
    _, parts = msgspec.json.schema_components([Screen, Vote, Review, Subscription], ref_template="#/components/schemas/{name}")
    doc["components"]["schemas"] |= {name: {k: v for k, v in body.items() if k != "title"} for name, body in parts.items()}
    return doc


class Described(JsonRenderPlugin):
    """/schema/openapi.json"""

    def render(self, request: Request, openapi_schema: dict[str, Any]) -> bytes:
        return super().render(request, exact(openapi_schema))


def router() -> Router:
    return Router(path="/api/v1", tags=["v1"], request_max_body_size=BODY_MAX,
                  route_handlers=[health, crops, markets, market, series, explain, report, evaluation, screen, live_price, vote, vote_totals,
                                  alerts, subscribe, cases, case, review, audit])
