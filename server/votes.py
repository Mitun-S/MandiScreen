"""The "Was this useful?" votes, in SQLite. Kept only when FEEDBACK_DB names a file on lasting storage; without it the site has
no votes at all, and the app hides the buttons rather than thank people for votes it cannot keep.

A vote is the day, yes or no, and the market. To count one vote per person, market and day, a one-way hash of the address
is kept beside it. The hash uses that day's random salt, and both are deleted after two days, so nobody can later work
out who voted, not even by trying every address.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import os
import secrets
import sqlite3
import threading
from contextlib import closing
from pathlib import Path
from typing import Any

KEEP_DAYS = 2


class Votes:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.lock = path, threading.Lock()
        with closing(self._db()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS votes (day TEXT NOT NULL, useful INTEGER NOT NULL, market TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS seen (key TEXT PRIMARY KEY, day TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS salts (day TEXT PRIMARY KEY, salt TEXT NOT NULL)")

    def _db(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=5)

    def add(self, market: str, useful: bool, who: str, day: str) -> bool:
        """True when the vote was counted, False when this person already voted on this market that day."""
        cutoff = (dt.date.fromisoformat(day) - dt.timedelta(days=KEEP_DAYS)).isoformat()
        with self.lock, closing(self._db()) as db, db:
            db.execute("DELETE FROM seen WHERE day < ?", (cutoff,))
            db.execute("DELETE FROM salts WHERE day < ?", (cutoff,))
            db.execute("INSERT OR IGNORE INTO salts (day, salt) VALUES (?, ?)", (day, secrets.token_hex(16)))
            salt = db.execute("SELECT salt FROM salts WHERE day = ?", (day,)).fetchone()[0]
            key = hashlib.sha256(f"{salt}|{who}|{market}".encode()).hexdigest()
            if db.execute("INSERT OR IGNORE INTO seen (key, day) VALUES (?, ?)", (key, day)).rowcount == 0:
                return False
            db.execute("INSERT INTO votes (day, useful, market) VALUES (?, ?, ?)", (day, int(useful), market))
        return True

    def totals(self) -> dict[str, Any]:
        with closing(self._db()) as db:
            yes, no, markets, since = db.execute(
                "SELECT COALESCE(SUM(useful), 0), COALESCE(SUM(1 - useful), 0), COUNT(DISTINCT market), MIN(day) FROM votes").fetchone()
        return {"yes": int(yes), "no": int(no), "markets": int(markets), "since": since}


STORE = Votes(Path(os.environ["FEEDBACK_DB"])) if os.environ.get("FEEDBACK_DB") else None


def today() -> str:
    return dt.datetime.now(dt.UTC).date().isoformat()
