"""How fast is the server, how much memory does it take, and what does it cost? Writes artifacts/benchmarks.json.

    python deploy/benchmark.py [web/dist]      needs the built app and Linux (memory is read from /proc); runs on GitHub, see measure.yml

One server process, as in the Docker image, asked by 1, 10 and 50 people at once, over the computer's own network, so an
internet connection's delay is not in the numbers. Every request comes from another made-up address, because one person may
only send 5 price checks a minute. The headline, fixed before measuring, is the 95th percentile of price checks with 10 at once.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import platform
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "artifacts" / "benchmarks.json"
PEOPLE, REQUESTS = (1, 10, 50), 400


def percentile(values: list[float], share: float) -> float:
    s = sorted(values)
    return round(s[min(int(share * len(s)), len(s) - 1)], 1)


def own_prices(dist: Path, ident: str = "mh-lasalgaon") -> dict[str, Any]:
    s = json.loads((dist / "data" / "series" / f"{ident}.json").read_text(encoding="utf-8"))
    rows = [r for r in zip(s["d"], s["p"], s["n"], strict=True) if r[2] is not None][-150:]
    return {"crop": "onion", "state": "MH", "dates": [r[0] for r in rows], "prices": [r[1] for r in rows], "nearby": [r[2] for r in rows]}


async def load(home: str, method: str, path: str, body: Any, people: int, first: int) -> dict[str, Any]:
    times: list[float] = []
    todo = iter(range(first, first + REQUESTS))

    async def person(client: httpx.AsyncClient) -> None:
        for n in todo:
            start = time.perf_counter()
            r = await client.request(method, home + path, json=body, headers={"x-forwarded-for": f"10.{n >> 16 & 255}.{n >> 8 & 255}.{n & 255}"})
            times.append((time.perf_counter() - start) * 1000)
            if r.status_code != 200:
                raise RuntimeError(f"{path}: {r.status_code} {r.text[:200]}")

    async with httpx.AsyncClient(timeout=30, limits=httpx.Limits(max_connections=people)) as client:
        start = time.perf_counter()
        await asyncio.gather(*(person(client) for _ in range(people)))
        took = time.perf_counter() - start
    return {"p50_ms": percentile(times, 0.5), "p95_ms": percentile(times, 0.95), "p99_ms": percentile(times, 0.99), "per_second": round(REQUESTS / took)}


def peak_mb(pid: int) -> float:
    """Highest memory of the server and the worker it starts."""
    total, todo = 0, [pid]
    while todo:
        p = Path(f"/proc/{todo.pop()}")
        total += next(int(x.split()[1]) for x in (p / "status").read_text().splitlines() if x.startswith("VmHWM"))
        todo += [int(c) for t in (p / "task").iterdir() for c in (t / "children").read_text().split()]
    return round(total / 1024, 1)


def database_ms() -> float | None:
    """The middle price of every onion market in each 30-day stretch of the whole history, the kind of question the analysis asks."""
    file = ROOT / "data" / "mandiscreen.duckdb"
    if not file.exists():
        return None
    import duckdb
    with duckdb.connect(str(file), read_only=True) as db:
        times = []
        for _ in range(20):
            start = time.perf_counter()
            db.execute("SELECT id, date_trunc('month', date) m, median(price), stddev(gap) FROM onion_daily GROUP BY ALL").fetchall()
            times.append((time.perf_counter() - start) * 1000)
    return percentile(times, 0.5)


def main() -> None:
    dist = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "web" / "dist").resolve()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    home = f"http://127.0.0.1:{port}"
    env = os.environ | {"SITE_DIST": str(dist), "PROXY_HOPS": "1", "PAGES_URL": "", "DATA_GOV_KEY": ""}
    with tempfile.TemporaryFile() as said:
        start = time.perf_counter()
        server = subprocess.Popen([sys.executable, "-m", "granian", "--interface", "asgi", "--host", "127.0.0.1", "--port", str(port), "--workers", "1", "server.site:app"], cwd=ROOT, env=env, stdout=said, stderr=said)
        try:
            while True:
                try:
                    if httpx.get(f"{home}/api/v1/health", timeout=2).status_code == 200:
                        break
                except httpx.HTTPError:
                    if time.perf_counter() - start > 60 or server.poll() is not None:
                        raise
                time.sleep(0.1)
            ready = time.perf_counter() - start
            asked = {"market": ("GET", "/api/v1/markets/mh-lasalgaon", None), "explain": ("GET", "/api/v1/markets/mh-lasalgaon/explain", None), "screen": ("POST", "/api/v1/screen", own_prices(dist))}
            routes: dict[str, Any] = {}
            n = 1
            for name, (method, path, body) in asked.items():
                asyncio.run(load(home, method, path, body, 1, n))  # warm up, not counted
                n += REQUESTS
                routes[name] = {}
                for people in PEOPLE:
                    routes[name][str(people)] = asyncio.run(load(home, method, path, body, people, n))
                    n += REQUESTS
            memory = peak_mb(server.pid)
        finally:
            server.terminate()
            server.wait(20)
    cpu = next((x.split(":")[1].strip() for x in Path("/proc/cpuinfo").read_text().splitlines() if x.startswith("model name")), platform.processor())
    out = {"measured_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "git": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip(),
           "machine": f"GitHub runner, {os.cpu_count()} processors, {cpu}" if os.environ.get("GITHUB_ACTIONS") else f"{os.cpu_count()} processors, {cpu}",
           "requests_each": REQUESTS, "routes": routes, "screen_p95_ms": routes["screen"]["10"]["p95_ms"], "screen_p95_is": "10 people at once, one server process, no internet delay",
           "ready_seconds": round(ready, 1), "server_peak_mb": memory, "duckdb_query_ms": database_ms(), "inr_per_1000_requests": 0,
           "cost_is": "The public site is plain files on a free plan and the server runs on the owner's computer. No server is rented, so no rented price was measured."}
    OUT.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
