"""What a person decided about a case (pipeline/agent.py), kept for good in an audit log.

The agent stops at "waiting for a person". The site's owner closes a case with POST /api/v1/cases/{market}/review and the
REVIEW_TOKEN. Nothing in the log can be changed or removed through the API: a second review is a second line.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import secrets
import sqlite3
import threading
from contextlib import closing
from pathlib import Path
from typing import Any

from server.cloud import secret


class Reviews:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.lock = path, threading.Lock()
        with closing(self._db()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, actor_hash TEXT NOT NULL, "
                       "action TEXT NOT NULL, target TEXT NOT NULL, detail TEXT NOT NULL)")

    def _db(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=5)

    def add(self, token: str, market: str, judged_to: str, outcome: str, note: str) -> dict[str, Any]:
        at = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        detail = json.dumps({"judgedTo": judged_to, "outcome": outcome, "note": note}, ensure_ascii=False)
        with self.lock, closing(self._db()) as db, db:
            db.execute("INSERT INTO audit_log (at, actor_hash, action, target, detail) VALUES (?, ?, 'review', ?, ?)",
                       (at, hashlib.sha256(token.encode()).hexdigest()[:12], market, detail))
        return {"outcome": outcome, "at": at}

    def latest(self) -> dict[tuple[str, str], dict[str, Any]]:
        """The newest review of each case. A case is a market and the last day of the stretch that was judged."""
        with closing(self._db()) as db:
            rows = db.execute("SELECT target, at, detail FROM audit_log WHERE action = 'review' ORDER BY id").fetchall()
        return {(m, (d := json.loads(detail))["judgedTo"]): {"outcome": d["outcome"], "at": at} for m, at, detail in rows}

    def log(self) -> list[dict[str, Any]]:
        with closing(self._db()) as db:
            rows = db.execute("SELECT id, at, actor_hash, action, target, detail FROM audit_log ORDER BY id DESC LIMIT 500").fetchall()
        return [{"id": i, "at": at, "actor": who, "action": action, "market": m, **json.loads(detail)} for i, at, who, action, m, detail in rows]


def owner(sent: str | None) -> str | None:
    """The token when it is the owner's, else None. Compared in constant time."""
    want = secret("REVIEW_TOKEN")
    got = (sent or "").removeprefix("Bearer ").strip()
    return got if len(want) >= 16 and secrets.compare_digest(got.encode(), want.encode()) else None


STORE = Reviews(Path(os.environ["FEEDBACK_DB"])) if os.environ.get("FEEDBACK_DB") else None
