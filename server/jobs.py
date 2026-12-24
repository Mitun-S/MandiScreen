"""What the server does by itself, once an hour: look for newer pages, tell followers, and make the daily backup.

One failing step never stops the others or the site; it is written to the log and tried again an hour later.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any

from litestar import Litestar

from server import backup, fresh, push, votes
from server.cloud import storage
from server.published import SITE

EVERY = 3600
log = logging.getLogger("mandiscreen.api")


def tell() -> Any:
    return push.STORE.send(SITE.alerts) if push.STORE else None


def back_up() -> Any:
    day = votes.today()
    return backup.make(Path(os.environ["FEEDBACK_DB"]), storage(os.environ["BACKUP_TO"]), day) if backup.due(day) else None


STEPS: dict[str, Callable[[], Any]] = {"newer pages": fresh.update, "notifications": tell, "backup": back_up}


def once() -> dict[str, Any]:
    did = {}
    for name, step in STEPS.items():
        try:
            did[name] = step()
        except Exception as e:
            did[name] = f"failed: {type(e).__name__}"
            log.warning(json.dumps({"job": name, "failed": f"{type(e).__name__}: {str(e)[:300]}"}))
    if any(did.values()):
        log.info(json.dumps({"jobs": did}, default=str))
    return did


async def _forever() -> None:
    while True:
        await asyncio.to_thread(once)
        await asyncio.sleep(EVERY)


@asynccontextmanager
async def hourly(_: Litestar) -> AsyncIterator[None]:
    if not (os.environ.get("PAGES_URL") or push.STORE or os.environ.get("BACKUP_TO")):
        yield  # nothing is switched on
        return
    task = asyncio.create_task(_forever())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
