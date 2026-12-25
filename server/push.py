"""Notifications to phones, for people who follow a market. On only when votes are kept (FEEDBACK_DB) and PUSH_CONTACT
(mailto:... or https://...) names someone the push services can reach, as their rules ask (RFC 8292).

The message itself is empty. It only wakes the app's own service worker (web/public/sw.js), which reads /data/alerts.json
and shows the text in the reader's language. So the push service of the browser maker learns that something happened,
not which market. We keep the address the browser gave us and the markets chosen, nothing else; 404 or 410 from the push
service means the person switched it off, and the address is deleted.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
import time
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

log = logging.getLogger("mandiscreen.api")
# Only the push services of the browser makers. Otherwise anyone could make this server call any address.
SERVICES = re.compile(r"^(fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com|web\.push\.apple\.com|[a-z0-9-]+\.notify\.windows\.com)$")
MOST_ROWS = 200_000
DAY = 86_400


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def allowed(endpoint: str) -> bool:
    try:
        u = urlsplit(endpoint)
        return u.scheme == "https" and u.port is None and "@" not in u.netloc and bool(SERVICES.match(u.hostname or ""))
    except ValueError:
        return False


class Push:
    def __init__(self, path: Path, contact: str) -> None:
        if not contact.startswith(("mailto:", "https://")):
            raise ValueError("PUSH_CONTACT must start with mailto: or https://")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.contact, self.lock = path, contact, threading.Lock()
        with closing(self._db()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS alert_subscriptions (id INTEGER PRIMARY KEY, market TEXT NOT NULL, endpoint TEXT NOT NULL, "
                       "endpoint_hash TEXT NOT NULL, told TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE (market, endpoint_hash))")
            db.execute("CREATE TABLE IF NOT EXISTS push_key (id INTEGER PRIMARY KEY CHECK (id = 1), pem TEXT NOT NULL)")
            new = ec.generate_private_key(ec.SECP256R1()).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
            db.execute("INSERT OR IGNORE INTO push_key (id, pem) VALUES (1, ?)", (new.decode(),))  # made once; browsers tie their address to it
            pem = db.execute("SELECT pem FROM push_key").fetchone()[0]
        self.key: Any = serialization.load_pem_private_key(pem.encode(), None)
        self.public = b64(self.key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))

    def _db(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=5)

    def follow(self, endpoint: str, markets: Iterable[str], told: str) -> int:
        """Replace what this browser follows; no markets means stop. told: the alerts already out, which are not sent again."""
        who, now = hashlib.sha256(endpoint.encode()).hexdigest(), time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        wanted = sorted(set(markets))
        with self.lock, closing(self._db()) as db, db:
            before = {m: t for m, t in db.execute("SELECT market, told FROM alert_subscriptions WHERE endpoint_hash = ?", (who,))}
            db.execute("DELETE FROM alert_subscriptions WHERE endpoint_hash = ?", (who,))
            if wanted and db.execute("SELECT COUNT(*) FROM alert_subscriptions").fetchone()[0] >= MOST_ROWS:
                raise OverflowError("full")
            db.executemany("INSERT INTO alert_subscriptions (market, endpoint, endpoint_hash, told, created_at) VALUES (?, ?, ?, ?, ?)",
                           [(m, endpoint, who, before.get(m, told), now) for m in wanted])
        return len(wanted)

    def token(self, endpoint: str, now: float) -> str:
        """The signed note that says who is sending (VAPID, RFC 8292)."""
        u = urlsplit(endpoint)
        body = ".".join(b64(json.dumps(p, separators=(",", ":")).encode()) for p in (
            {"typ": "JWT", "alg": "ES256"}, {"aud": f"{u.scheme}://{u.netloc}", "exp": int(now) + DAY // 2, "sub": self.contact}))
        r, s = decode_dss_signature(self.key.sign(body.encode(), ec.ECDSA(hashes.SHA256())))
        return f"{body}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"

    def send(self, alerts: dict[str, Any], client: httpx.Client | None = None) -> dict[str, int]:
        """One empty message to each browser that follows a market with news it was not told about."""
        found: dict[str, str] = {}
        for a in alerts.get("alerts", []):
            found[a["market"]] = max(found.get(a["market"], ""), a["found"])
        with closing(self._db()) as db:
            rows = db.execute("SELECT endpoint_hash, endpoint, market, told FROM alert_subscriptions").fetchall()
        news = {who: endpoint for who, endpoint, market, told in rows if found.get(market, "") > told}
        did = {"sent": 0, "gone": 0, "failed": 0}
        values: tuple[Any, ...]
        with client or httpx.Client(timeout=10) as http:
            for who, endpoint in news.items():
                try:
                    said = http.post(endpoint, headers={"TTL": str(DAY), "Urgency": "normal", "Authorization": f"vapid t={self.token(endpoint, time.time())}, k={self.public}"}).status_code
                except httpx.HTTPError:
                    said = 0
                if said in (404, 410):
                    what, sql, values = "gone", "DELETE FROM alert_subscriptions WHERE endpoint_hash = ?", (who,)
                elif 200 <= said < 300:
                    what, sql, values = "sent", "UPDATE alert_subscriptions SET told = ? WHERE endpoint_hash = ?", (alerts["made"], who)
                else:
                    did["failed"] += 1  # tried again at the next look
                    continue
                did[what] += 1
                with self.lock, closing(self._db()) as db, db:
                    db.execute(sql, values)
        return did


def open_push() -> Push | None:
    db, contact = os.environ.get("FEEDBACK_DB"), os.environ.get("PUSH_CONTACT", "").strip()
    return Push(Path(db), contact) if db and contact else None


STORE = open_push()
