"""MandiScreen as a dynamic website: the built app plus its two live features, on any host that runs Python.

  GET  /api/live?market=<id>   today's price for one published market from data.gov.in, if it has reported one
                               since our saved data. Uses the owner's DATA_GOV_KEY only; without it the answer is
                               {"price": null, "unavailable": true} and the page works from the saved data.
  POST /api/feedback           one anonymous "Was this useful?" vote: the day, yes or no, the market. To count one
  GET  /api/feedback           vote per person, market and day, a one-way hash of the address is kept for two days.
                               Only when FEEDBACK_DB points at a file on lasting storage; otherwise both answer 404,
                               and the app hides the vote buttons rather than thank people for votes it cannot keep.
  GET  /healthz, /api/health   what is switched on (livePrices, votes); the app reads /api/health to know what to show.
  everything else              the built app (web/dist), with the same cache and security headers as web/public/_headers.

A port of the original Cloudflare functions (web/functions/api/live.ts, feedback.ts), with two changes: no shared
sample key, and no vote store pretending to work when nothing lasting is behind it. The typed /api/v1 server is
Phase 4 (docs/PHASE4_PLAN.md).

Run: granian --interface asgi --host 0.0.0.0 --port 8000 server.site:app
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
import time
from pathlib import Path
from typing import Any

import httpx
from litestar import Litestar, Request, Response, get, post
from litestar.static_files import create_static_files_router

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import names  # noqa: E402  (pipeline/names.py: the same market-name rules as web/src/names.ts, checked by tests/names.test.mjs)

DIST = Path(os.environ.get("SITE_DIST", ROOT / "web" / "dist"))
FEED = "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070"
FEED_STATE = {"KL": "Keralam"}  # the feed's own name for a state, where it differs from ours
CROPS = {"tomato": "Tomato", "potato": "Potato", "carrot": "Carrot"}
MARKET_ID = re.compile(r"^[a-z0-9-]{2,120}$")
LIVE_CACHE_MAX = 5000


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_markets(dist: Path = DIST) -> dict[str, dict[str, Any]]:
    """Every market the site publishes, by id, with its crop and the feed's name for its state."""
    out: dict[str, dict[str, Any]] = {}
    data = dist / "data" if (dist / "data" / "index.json").exists() else ROOT / "web" / "public" / "data"  # before a build
    files = [("onion", data / "index.json")] + [(c, data / "crops" / f"{c}.json") for c in CROPS]
    for crop, path in files:
        if not path.exists():
            continue
        doc = _read(path)
        state_names = {s["id"]: s["name"] for s in doc.get("states", [])}
        for m in doc["markets"]:
            out[m["id"]] = {**m, "crop": crop, "feed_state": FEED_STATE.get(m["state"], state_names.get(m["state"]))}
    return out


MARKETS = load_markets()


# ── Today's price ────────────────────────────────────────────────────────────
def other_spellings(key: str, state: str) -> list[str]:
    """Older spellings of a market that the feed may still use (web/src/names.ts otherSpellings)."""
    return [old.replace("-", " ") for old, now in names.SAME_PLACE.get(state, {}).items() if now == key]


def belongs(row: dict[str, Any], market: dict[str, Any], commodity: str) -> bool:
    """Is this row about our market and crop (and type of onion), with a price that can be right?"""
    try:
        price = float(row.get("modal_price"))
    except (TypeError, ValueError):
        return False
    return (
        # The feed matches loosely: "Onion" also returns "Onion Green", and a name can match other markets.
        row.get("commodity") == commodity
        and f"{market['state'].lower()}-{names.market_key(str(row.get('market', '')), market['state'])}" == market["place"]
        and (commodity != "Onion" or market["state"] != "KL" or (row.get("variety") == "Small") == (market["onion"] == "small"))
        # A jump this big overnight is a typing error, or the other type of onion.
        and market["price"] / 2 < price < market["price"] * 2
    )


def newest_price(rows: list[dict[str, Any]], market: dict[str, Any], commodity: str) -> dict[str, Any]:
    mine = [r for r in rows if belongs(r, market, commodity)]
    if not mine:
        return {"price": None}
    # Rows can come from several days, so keep only the newest one and report its date.
    dated = [("-".join(reversed(str(r["arrival_date"]).split("/"))), float(r["modal_price"])) for r in mine]
    newest = max(day for day, _ in dated)
    prices = sorted(p for day, p in dated if day == newest)
    mid = len(prices) // 2
    price = prices[mid] if len(prices) % 2 else (prices[mid - 1] + prices[mid]) / 2
    return {"price": round(price), "date": newest}


_live_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_live_lock = threading.Lock()


def _reply(body: dict[str, Any], seconds: int, status: int = 200) -> Response[dict[str, Any]]:
    return Response(body, status_code=status, headers={"Cache-Control": f"public, max-age={seconds}"})


@get("/api/live")
async def live(market: str = "", mandi: str = "") -> Response[dict[str, Any]]:
    ident = market or mandi
    if not MARKET_ID.match(ident):
        return _reply({"error": "Unknown market"}, 0, 400)
    m = MARKETS.get(ident)  # only markets we publish, so this cannot be used as an open proxy
    if not m or not m["feed_state"]:
        return _reply({"error": "Unknown market"}, 300, 404)
    now = time.time()
    with _live_lock:
        hit = _live_cache.get(ident)
    if hit and hit[0] > now:
        return _reply(hit[1], int(hit[0] - now))
    key = os.environ.get("DATA_GOV_KEY", "").strip()
    if not key:
        return _reply({"price": None, "unavailable": True}, 300)
    commodity = CROPS.get(m["crop"], "Onion")
    spellings = " ".join([m["name"], *other_spellings(m["place"][3:], m["state"])])
    params = {"api-key": key, "format": "json", "limit": "10", "filters[state.keyword]": m["feed_state"],
              "filters[commodity]": commodity, "filters[market]": re.sub(r"[^\w]+", " ", spellings).strip()}
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            got = await client.get(FEED, params=params)
        rows = got.json().get("records")
        if rows is None:
            raise ValueError("no records")
    except (httpx.HTTPError, ValueError):
        return _reply({"price": None, "unavailable": True}, 60)
    body = newest_price(rows, m, commodity)
    seconds = 1800 if body["price"] is not None else 900
    with _live_lock:
        if len(_live_cache) >= LIVE_CACHE_MAX:
            _live_cache.clear()
        _live_cache[ident] = (now + seconds, body)
    return _reply(body, seconds)


# ── "Was this useful?" ───────────────────────────────────────────────────────
class Votes:
    """SQLite on lasting storage. A vote is the day, yes or no, and the market; the address hash lives two days."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.lock = path, threading.Lock()
        with self._db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS votes (day TEXT NOT NULL, useful INTEGER NOT NULL, market TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS seen (key TEXT PRIMARY KEY, day TEXT NOT NULL)")

    def _db(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=5)

    def add(self, market: str, useful: bool, who: str, day: str) -> bool:
        key = hashlib.sha256(f"{who}|{day}|{market}".encode()).hexdigest()[:16]
        cutoff = (dt.date.fromisoformat(day) - dt.timedelta(days=2)).isoformat()
        with self.lock, self._db() as db:
            db.execute("DELETE FROM seen WHERE day < ?", (cutoff,))
            try:
                db.execute("INSERT INTO seen (key, day) VALUES (?, ?)", (f"{day}:{market}:{key}", day))
            except sqlite3.IntegrityError:
                return False
            db.execute("INSERT INTO votes (day, useful, market) VALUES (?, ?, ?)", (day, int(useful), market))
        return True

    def totals(self) -> dict[str, Any]:
        with self._db() as db:
            yes, no, markets, since = db.execute(
                "SELECT COALESCE(SUM(useful), 0), COALESCE(SUM(1 - useful), 0), COUNT(DISTINCT market), MIN(day) FROM votes").fetchone()
        return {"yes": int(yes), "no": int(no), "markets": int(markets), "since": since}


VOTES = Votes(Path(os.environ["FEEDBACK_DB"])) if os.environ.get("FEEDBACK_DB") else None
_NOT_HERE = Response("Not found", status_code=404, media_type="text/plain")  # not JSON, so the app hides the buttons


def _client(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[0].strip() or (request.client.host if request.client else "")


@post("/api/feedback", request_max_body_size=1024)
async def vote(request: Request) -> Response[Any]:
    if VOTES is None:
        return _NOT_HERE
    try:
        body = await request.json()
    except (ValueError, TypeError):
        return Response({"error": "Send JSON"}, status_code=400)
    market = body.get("market") if isinstance(body, dict) else None
    useful = body.get("useful") if isinstance(body, dict) else None
    if not isinstance(market, str) or not MARKET_ID.match(market) or not isinstance(useful, bool):
        return Response({"error": "Send a market and useful: true or false"}, status_code=400)
    if market not in MARKETS:
        return Response({"error": "Unknown market"}, status_code=404)
    counted = VOTES.add(market, useful, _client(request), dt.datetime.now(dt.UTC).date().isoformat())
    return Response({"ok": True, "counted": counted}, status_code=200, headers={"Cache-Control": "no-store"})


@get("/api/feedback")
async def vote_totals() -> Response[Any]:
    if VOTES is None:
        return _NOT_HERE
    return Response(VOTES.totals(), headers={"Cache-Control": "public, max-age=300"})


@get(["/healthz", "/api/health"])  # /healthz for Render's check; the app reads /api/health to know what to show
async def health() -> Response[dict[str, Any]]:
    body = {"ok": True, "markets": len(MARKETS), "livePrices": bool(os.environ.get("DATA_GOV_KEY", "").strip()),
            "votes": VOTES is not None, "app": (SERVED["dist"] / "index.html").exists()}
    return Response(body, headers={"Cache-Control": "no-store"})


# ── Headers (web/public/_headers) ────────────────────────────────────────────
def cache_for(path: str) -> str | None:
    if path.startswith("/data/"):
        return "public, max-age=300"
    if path.startswith("/assets/"):
        return "public, max-age=31536000, immutable"  # their file names carry a content hash
    if path in ("/", "/index.html", "/sw.js", "/manifest.webmanifest"):
        return "no-cache"  # always ask, so a new version is seen at once
    return None


class SiteHeaders:
    """ASGI middleware: security headers on every reply, cache headers by path unless a route set its own.

    It also answers HEAD (used by uptime monitors and link checkers) as GET without the body, as HTTP requires:
    Litestar's routes, the static files among them, answer only GET and would refuse HEAD with 405.
    """

    def __init__(self, inner: Any) -> None:
        self.inner = inner

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.inner(scope, receive, send)
            return
        cache = cache_for(scope.get("path", ""))
        head = scope.get("method") == "HEAD"
        if head:
            scope = {**scope, "method": "GET"}

        async def send_with_headers(message: dict[str, Any]) -> None:
            if head and message["type"] == "http.response.body":
                message = {**message, "body": b""}
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                have = {k.lower() for k, _ in headers}
                extra = [(b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"strict-origin-when-cross-origin")]
                if cache:
                    extra.append((b"cache-control", cache.encode()))
                headers += [(k, v) for k, v in extra if k not in have]
                message = {**message, "headers": headers}
            await send(message)

        await self.inner(scope, receive, send_with_headers)


SERVED: dict[str, Path] = {"dist": DIST}  # the folder the running app serves (for /healthz)


def build_app(dist: Path = DIST) -> SiteHeaders:
    SERVED["dist"] = dist
    routes: list[Any] = [live, vote, vote_totals, health]
    if dist.exists():
        routes.append(create_static_files_router(path="/", directories=[dist], html_mode=True, name="site"))
    return SiteHeaders(Litestar(route_handlers=routes))


app = build_app()
