"""Newer prices without building a new image. A server image holds the prices of the day it was built; with PAGES_URL set
(the image sets it), the server looks once an hour at the pages of the last good daily refresh (.github/workflows/
deploy-free.yml keeps them in a GitHub Release) and changes over when they are newer.

Nothing is changed until the whole download has passed: size limits, only plain files inside the data folder, every market
fits its type and has its price line, no crop goes back in time or loses many markets (pipeline/keep.py, problems). When
anything is wrong the server keeps what it has, and says so in its log.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import tarfile
import tempfile
from pathlib import Path
from typing import Any

import httpx
import msgspec

from server import schema
from server.models import models
from server.published import SITE, Published

import keep  # isort: skip  (pipeline/, added to the path by server.published)

MOST_BYTES, MOST_UNPACKED, MOST_FILES = 80_000_000, 600_000_000, 20_000
HOLDS: dict[str, Any] = {"made": "", "folder": None}  # the downloaded pages in use, if any


class Unfit(ValueError):
    """The downloaded pages must not be served."""


def _download(http: httpx.Client, url: str, to: Path) -> None:
    size = 0
    with http.stream("GET", url) as r, to.open("wb") as f:
        r.raise_for_status()
        for part in r.iter_bytes():
            size += len(part)
            if size > MOST_BYTES:
                raise Unfit("the download is too large")
            f.write(part)


def unpack(file: Path, to: Path) -> Path:
    with tarfile.open(file) as tar:
        members, size = [], 0
        for m in tar:
            members.append(m)
            size += m.size
            if not (m.isfile() or m.isdir()) or not (m.name + "/").startswith(keep.PAGES + "/"):
                raise Unfit(f"unexpected entry {m.name[:80]}")
            if size > MOST_UNPACKED or len(members) > MOST_FILES:
                raise Unfit("too much inside")
        tar.extractall(to, members=members, filter="data")
    return to / keep.PAGES


def check(new: Published, now: Published, today: str) -> None:
    if set(new.pages) != set(now.pages):
        raise Unfit("a crop is missing")
    small = lambda s: {c: {"asOf": p["asOf"], "live": len(p["markets"]), "judged": sum(m["flag"] != "weak" for m in p["markets"])} for c, p in s.pages.items()}  # noqa: E731
    if bad := keep.problems(small(now), small(new), today):
        raise Unfit("; ".join(bad))
    for ident, m in new.markets.items():
        msgspec.convert(m, schema.Market)
        if not (new.folder / "series" / f"{ident}.json").is_file():
            raise Unfit(f"no price line for {ident}")


def use(new: Published) -> None:
    """Everything that answers from the pages changes over together."""
    from server import report

    models().renew(new)
    SITE.__dict__.update(new.__dict__)  # one shared object: every route sees the new pages from here on
    report.pdf.cache_clear()


def update(client: httpx.Client | None = None, url: str | None = None) -> bool:
    """True when newer pages are now in use."""
    source = (url if url is not None else os.environ.get("PAGES_URL", "")).strip().rstrip("/")
    if not source:
        return False
    with client or httpx.Client(timeout=60, follow_redirects=True) as http:
        info = http.get(f"{source}/refresh.json").raise_for_status().json()
        ahead = [c for c, p in SITE.pages.items() if info["crops"].get(c, {}).get("asOf", "") > p["asOf"]]
        if not ahead or info["made"] <= HOLDS["made"]:
            return False
        folder = Path(tempfile.mkdtemp(prefix="mandiscreen-pages-"))
        try:
            _download(http, f"{source}/pages.tar.gz", folder / "pages.tar.gz")
            pages = unpack(folder / "pages.tar.gz", folder)
            (folder / "pages.tar.gz").unlink()
            new = Published(pages)
            check(new, SITE, dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date().isoformat())
            use(new)
        except (Unfit, KeyError, OSError, tarfile.TarError, msgspec.ValidationError, json.JSONDecodeError):
            shutil.rmtree(folder, ignore_errors=True)
            raise
    before, HOLDS["made"], HOLDS["folder"] = HOLDS["folder"], info["made"], folder
    if before:
        shutil.rmtree(before, ignore_errors=True)
    return True
