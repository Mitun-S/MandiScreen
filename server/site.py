"""MandiScreen as a dynamic website: the built app, the typed API, and the two routes the first version had.

  /api/v1/...                  the typed API (server/api.py), documented at /schema/openapi.json
  GET  /api/live?market=<id>   today's price, for the app built for the original Cloudflare host. Without the owner's
                               DATA_GOV_KEY the answer is {"price": null, "unavailable": true}.
  POST /api/feedback           one anonymous "Was this useful?" vote, and the totals. Only when FEEDBACK_DB points at a
  GET  /api/feedback           file on lasting storage; otherwise both answer 404 and the app hides the vote buttons.
  GET  /healthz, /api/health   what is switched on; the app reads /api/health to know what to show.
  /data/...                    the published files, from the newest pages this server has (server/fresh.py)
  everything else              the built app (web/dist), with the cache headers of web/public/_headers.

Run: granian --interface asgi --host 0.0.0.0 --port 8000 server.site:app
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from litestar import Litestar, Request, Response, get, post
from litestar.exceptions import NotFoundException
from litestar.openapi import OpenAPIConfig
from litestar.response import File
from litestar.static_files import create_static_files_router

from server import api, fresh, live, push, votes
from server.guard import Guard
from server.jobs import hourly
from server.models import models
from server.published import DIST, SITE


def _reply(body: dict[str, Any], seconds: int, status: int = 200) -> Response[dict[str, Any]]:
    return Response(body, status_code=status, headers={"Cache-Control": f"public, max-age={seconds}"})


@get("/api/live", include_in_schema=False)
async def live_price(market: str = "", mandi: str = "") -> Response[dict[str, Any]]:
    ident = market or mandi
    if ident not in SITE.markets:  # only markets we publish, so this cannot be used as an open proxy
        return _reply({"error": "Unknown market"}, 300, 404)
    return _reply(*await live.todays_price(ident))


_NOT_HERE = Response("Not found", status_code=404, media_type="text/plain")  # not JSON, so the app hides the buttons


@post("/api/feedback", request_max_body_size=1024, include_in_schema=False)
async def vote(request: Request) -> Response[Any]:
    if votes.STORE is None:
        return _NOT_HERE
    try:
        body = await request.json()
    except (ValueError, TypeError):
        return Response({"error": "Send JSON"}, status_code=400)
    market = body.get("market") if isinstance(body, dict) else None
    useful = body.get("useful") if isinstance(body, dict) else None
    if not isinstance(market, str) or not isinstance(useful, bool):
        return Response({"error": "Send a market and useful: true or false"}, status_code=400)
    if market not in SITE.markets:
        return Response({"error": "Unknown market"}, status_code=404)
    counted = votes.STORE.add(market, useful, str(request.scope.get("visitor", "")), votes.today())
    return Response({"ok": True, "counted": counted}, status_code=200, headers={"Cache-Control": "no-store"})


@get("/api/feedback", include_in_schema=False)
async def vote_totals() -> Response[Any]:
    if votes.STORE is None:
        return _NOT_HERE
    return Response(votes.STORE.totals(), headers={"Cache-Control": "public, max-age=300"})


@get(["/healthz", "/api/health"], include_in_schema=False)  # /healthz for the host's check; the app reads /api/health
async def health() -> Response[dict[str, Any]]:
    body = {"ok": True, "markets": len(SITE.markets), "livePrices": bool(live.key()), "votes": votes.STORE is not None,
            "push": push.STORE.public if push.STORE else None, "api": 1,
            "app": (SERVED["dist"] / "index.html").exists()}
    return Response(body, headers={"Cache-Control": "no-store"})


def data_route(dist: Path) -> Any:
    """The published files. Downloaded newer pages come first; what they do not hold comes from the build."""

    @get("/data/{name:path}", include_in_schema=False, sync_to_thread=True)
    def data_file(name: str) -> Response[Any]:
        for root in ([SITE.folder.resolve()] if fresh.HOLDS["folder"] else []) + [(dist / "data").resolve()]:
            file = (root / str(name).lstrip("/")).resolve()
            if file.is_relative_to(root) and file.is_file():
                return File(file, content_disposition_type="inline")
        if str(name).strip("/") == "today.json":  # made only for hosts without a server; the app asks for it when live prices are off
            return Response({"markets": {}})
        raise NotFoundException("There is no such file.")

    return data_file


# ── Headers (web/public/_headers) ────────────────────────────────────────────
SECURITY = [
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    # Everything the app needs is its own. Styles may be inline because React sets sizes that way, and the build puts its
    # smallest fonts inside the style file (data:); scripts may be neither.
    # Hugging Face shows a Space inside its own page, so that one site may frame it.
    (b"content-security-policy", b"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; object-src 'none'; base-uri 'self'; "
                                 b"form-action 'self'; frame-ancestors 'self' https://huggingface.co"),
    (b"permissions-policy", b"geolocation=(self), camera=(), microphone=(), payment=()"),
]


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
                extra = list(SECURITY)
                if cache:
                    extra.append((b"cache-control", cache.encode()))
                headers += [(k, v) for k, v in extra if k not in have]
                message = {**message, "headers": headers}
            await send(message)

        await self.inner(scope, receive, send_with_headers)


SERVED: dict[str, Path] = {"dist": DIST}  # the folder the running app serves (for /healthz)


def on_error(request: Request, exc: Exception) -> Response[Any]:
    return api.problem(request, exc)


def load_models() -> None:
    """Before the first visitor, and so that a changed model file stops the start instead of giving wrong answers."""
    models()
    live.key()  # asks a cloud's secret store now, if one is set, so a wrong setting shows at the start


def inner_app(dist: Path = DIST) -> Litestar:
    routes: list[Any] = [api.router(), live_price, vote, vote_totals, health, data_route(dist)]
    if dist.exists():
        routes.append(create_static_files_router(path="/", directories=[dist], html_mode=True, name="site"))
    docs = OpenAPIConfig(title="MandiScreen API", version="1", description="Government mandi prices for onion, tomato, potato and carrot in six states, with an honest check of each. "
                         "Source: data.gov.in. Prices are rupees per 100 kg.", path="/schema", render_plugins=[api.Described()])
    return Litestar(route_handlers=routes, exception_handlers={Exception: on_error}, on_startup=[load_models], lifespan=[hourly], openapi_config=docs)


def build_app(dist: Path = DIST) -> SiteHeaders:
    SERVED["dist"] = dist
    return SiteHeaders(Guard(inner_app(dist)))


app = build_app()
