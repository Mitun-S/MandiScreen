"""A daily copy of the server's own database (votes, notifications, reviews), and the way back.

    python -m server.backup make                          copy FEEDBACK_DB to BACKUP_TO now
    python -m server.backup list
    python -m server.backup restore NAME TARGET.sqlite    into a new file; never over an existing one

The running server makes one copy a day by itself when both settings are there, and keeps the last 14. The copy is taken
with SQLite's own backup call, so it is whole even while people vote. The hashes that stop double votes, and their salts,
are left out: the site promises to forget them after two days, and a backup must not keep them longer.
"""
from __future__ import annotations

import datetime as dt
import gzip
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from server.cloud import Storage, storage

KEEP = 14
FORGET = ("seen", "salts")
NAME = "mandiscreen-{day}.sqlite.gz"


def make(db: Path, to: Storage, day: str) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "copy.sqlite"
        with closing(sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True, timeout=10)) as src, closing(sqlite3.connect(copy)) as dst:
            src.backup(dst)
            have = {r[0] for r in dst.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            with dst:
                for table in have.intersection(FORGET):
                    dst.execute(f"DELETE FROM {table}")
            dst.execute("PRAGMA journal_mode=DELETE")
            dst.execute("VACUUM")  # deleted rows would otherwise still be readable in the file
        data = gzip.compress(copy.read_bytes(), mtime=0)
    name = NAME.format(day=day)
    to.put(name, data)
    for old in ours(to)[:-KEEP]:
        to.delete(old)
    return name


def ours(to: Storage) -> list[str]:
    """Oldest first. Anything else in that place is not ours, and is never deleted."""
    start, end = NAME.split("{day}")
    return sorted(n for n in to.names() if n.startswith(start) and n.endswith(end))


def restore(name: str, source: Storage, target: Path) -> dict[str, int]:
    """Rows per table of the restored file."""
    if target.exists():
        raise FileExistsError(f"{target} exists. Restore into a new file, look at it, then point FEEDBACK_DB at it.")
    data = gzip.decompress(source.get(name))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    with closing(sqlite3.connect(target)) as db:
        if (said := db.execute("PRAGMA integrity_check").fetchone()[0]) != "ok":
            raise ValueError(f"the backup is damaged: {said}")
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
        return {t: db.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in sorted(tables)}


def due(day: str) -> bool:
    """Is a copy wanted, and is today's still missing?"""
    db, to = os.environ.get("FEEDBACK_DB"), os.environ.get("BACKUP_TO")
    return bool(db and to and Path(db).exists() and NAME.format(day=day) not in storage(to).names())


def main(args: list[str]) -> None:
    to = storage(os.environ["BACKUP_TO"])
    if args == ["make"]:
        print("made", make(Path(os.environ["FEEDBACK_DB"]), to, dt.datetime.now(dt.UTC).date().isoformat()))
    elif args == ["list"]:
        print("\n".join(ours(to)) or "no backups yet")
    elif len(args) == 3 and args[0] == "restore":
        print("restored, rows per table:", restore(args[1], to, Path(args[2])))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
