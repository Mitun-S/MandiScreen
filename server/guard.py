"""What stands between the internet and the routes: who is asking, how often, with what, and one log line per request.

  limits      per person and minute: 60 reads, 10 writes, 10 PDF reports, 5 screens. Over it: 429 with Retry-After.
  JSON only   a POST must say Content-Type: application/json. A form on another website cannot do that, so it cannot
              vote with a visitor's browser.
  log         one JSON line per API request: time, request id, method, path, status, milliseconds. No address, no query.

A person is known only by a hash of the address with a salt that lives in memory and changes every hour.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import sys
import threading
import time
from typing import Any

from server.schema import Problem

PER_MINUTE = {"read": 60, "write": 10, "report": 10, "screen": 5}
FREE = {"/api/health", "/api/v1/health"}  # uptime checks
MOST_PEOPLE = 50_000

log = logging.getLogger("mandiscreen.api")
if not log.handlers:
    log.addHandler(logging.StreamHandler(sys.stdout))
    log.setLevel(logging.INFO)
    log.propagate = False


def client_address(headers: Any, peer: str | None) -> str:
    """The visitor's address. Proxies add the address they saw to the right end of X-Forwarded-For; anything further left
    was written by the visitor and can be made up. PROXY_HOPS says how many proxies of ours stand in front (0: none)."""
    hops = int(os.environ.get("PROXY_HOPS", "0"))
    seen = [p.strip() for p in (headers.get("x-forwarded-for") or "").split(",") if p.strip()]
    return seen[max(-hops, -len(seen))] if hops > 0 and seen else (peer or "")


class Limiter:
    """Requests per person in the current minute. Forgotten when the minute ends."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.minute = 0
        self.counts: dict[tuple[str, str], int] = {}
        self.hour, self.salt = 0, ""

    def left(self, kind: str, who: str, now: float) -> int:
        """How many more this minute after this one; negative when it is one too many."""
        with self.lock:
            if self.minute != (minute := int(now // 60)):
                self.minute, self.counts = minute, {}
            if self.hour != (hour := int(now // 3600) + 1):
                self.hour, self.salt = hour, secrets.token_hex(16)
            key = (kind, hashlib.sha256(f"{self.salt}|{who}".encode()).hexdigest())
            if key not in self.counts and len(self.counts) >= MOST_PEOPLE:
                return -1  # a flood from many addresses: refuse newcomers rather than run out of memory
            self.counts[key] = self.counts.get(key, 0) + 1
            return PER_MINUTE[kind] - self.counts[key]


def kind_of(method: str, path: str) -> str:
    if path == "/api/v1/screen":
        return "screen"
    if path.endswith("/report.pdf"):
        return "report"
    return "read" if method in ("GET", "HEAD") else "write"


class Guard:
    def __init__(self, inner: Any, limiter: Limiter | None = None) -> None:
        self.inner, self.limiter = inner, limiter or Limiter()

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/api/"):
            await self.inner(scope, receive, send)
            return
        start, ident, status = time.perf_counter(), secrets.token_hex(8), 500

        async def send_with_id(message: dict[str, Any]) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message = {**message, "headers": [*message.get("headers", []), (b"x-request-id", ident.encode())]}
            await send(message)

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        method = scope["method"]
        try:
            who = client_address(headers, (scope.get("client") or (None,))[0])
            now = time.time()
            if path not in FREE and self.limiter.left(kind_of(method, path), who, now) < 0:
                await refuse(send_with_id, Problem("Too many requests", 429, "Please wait a minute and try again."), {"retry-after": str(60 - int(now % 60))})
            elif method == "POST" and headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
                await refuse(send_with_id, Problem("Unsupported media type", 415, "Send JSON, with Content-Type: application/json."))
            else:
                await self.inner({**scope, "visitor": who}, receive, send_with_id)
        finally:
            log.info(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "id": ident, "method": method, "path": path[:160], "status": status,
                                 "ms": round((time.perf_counter() - start) * 1000, 1)}))


async def refuse(send: Any, problem: Problem, headers: dict[str, str] | None = None) -> None:
    body = json.dumps({"type": problem.type, "title": problem.title, "status": problem.status, "detail": problem.detail}).encode()
    sent = {"content-type": "application/problem+json", "content-length": str(len(body)), "cache-control": "no-store", **(headers or {})}
    await send({"type": "http.response.start", "status": problem.status, "headers": [(k.encode(), v.encode()) for k, v in sent.items()]})
    await send({"type": "http.response.body", "body": body})
