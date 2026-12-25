"""Today's price for one published market from data.gov.in, with the owner's DATA_GOV_KEY only, never a shared sample key.

A port of web/functions/api/live.ts. Only markets we publish can be asked for, so this is not an open proxy, and an
answer is kept for 15 to 30 minutes.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any

import httpx

from server.cloud import secret
from server.published import SITE

import names  # isort: skip  (pipeline/names.py: the same market-name rules as web/src/names.ts, checked by tests/names.test.mjs)

FEED = "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070"
COMMODITY = {"onion": "Onion", "tomato": "Tomato", "potato": "Potato", "carrot": "Carrot"}
CACHE_MAX = 5000
logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs whole addresses at INFO, and ours carry the key


def other_spellings(key: str, state: str) -> list[str]:
    """Older spellings of a market that the feed may still use (web/src/names.ts otherSpellings)."""
    return [old.replace("-", " ") for old, now in names.SAME_PLACE.get(state, {}).items() if now == key]


def belongs(row: dict[str, Any], market: dict[str, Any], commodity: str) -> bool:
    """Is this row about our market and crop (and type of onion), with a price that can be right?"""
    try:
        price = float(row["modal_price"])
    except (KeyError, TypeError, ValueError):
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


cache: dict[str, tuple[float, dict[str, Any]]] = {}
_lock = threading.Lock()


def key() -> str:
    return secret("DATA_GOV_KEY")


async def todays_price(ident: str) -> tuple[dict[str, Any], int]:
    """The answer for a published market, and for how many seconds it may be kept."""
    now = time.time()
    with _lock:
        hit = cache.get(ident)
    if hit and hit[0] > now:
        return hit[1], int(hit[0] - now)
    if not key():
        return {"price": None, "unavailable": True}, 300
    m, commodity = SITE.markets[ident], COMMODITY[SITE.crop_of[ident]]
    spellings = " ".join([m["name"], *other_spellings(m["place"][3:], m["state"])])
    params = {"api-key": key(), "format": "json", "limit": "10", "filters[state.keyword]": SITE.feed_state[ident],
              "filters[commodity]": commodity, "filters[market]": re.sub(r"[^\w]+", " ", spellings).strip()}
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            got = await client.get(FEED, params=params)
        rows = got.json().get("records")
        if rows is None:
            raise ValueError("no records")
        body = newest_price(rows, m, commodity)
    except (httpx.HTTPError, ValueError, AttributeError, KeyError, TypeError):  # down, slow, or an answer in another shape
        return {"price": None, "unavailable": True}, 60
    seconds = 1800 if body["price"] is not None else 900
    with _lock:
        if len(cache) >= CACHE_MAX:
            cache.clear()
        cache[ident] = (now + seconds, body)
    return body, seconds
