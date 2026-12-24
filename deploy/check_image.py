"""Build the website image and check the promises made about it: under 600 MB, no training tools or pickles inside, not run
as root, works with a read-only disk, starts in under 20 seconds, and answers. Needs Docker; CI runs it on every push.

    python deploy/check_image.py [--no-build]
"""
from __future__ import annotations

import json
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGE, PORT = "mandiscreen:check", 10099
MOST_MB, MOST_SECONDS = 600, 20


def docker(*args: str) -> str:
    return subprocess.run(["docker", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def ask(path: str, body: dict | None = None) -> tuple[int, bytes, float]:
    data = json.dumps(body).encode() if body is not None else None
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=data, headers={"Content-Type": "application/json"}), timeout=10) as r:
            return r.status, r.read(), (time.perf_counter() - start) * 1000
    except urllib.error.HTTPError as e:
        return e.code, e.read(), (time.perf_counter() - start) * 1000


def main() -> None:
    if "--no-build" not in sys.argv:
        subprocess.run(["docker", "build", "-f", "deploy/site.Dockerfile", "-t", IMAGE, "."], cwd=ROOT, check=True)
    # Newer Docker versions report the compressed size, so the files are counted from inside, as they lie on the disk.
    mb = int(docker("run", "--rm", "--user", "0", "--entrypoint", "du", IMAGE, "-sxb", "/").split()[0]) / 1e6
    print(f"size {mb:.0f} MB unpacked, {int(docker('image', 'inspect', IMAGE, '--format', '{{.Size}}')) / 1e6:.0f} MB as Docker reports it")
    assert mb < MOST_MB, f"the image is {mb:.0f} MB, over {MOST_MB}"
    uid = docker("run", "--rm", "--entrypoint", "id", IMAGE, "-u")
    assert uid != "0", "runs as root"
    names = docker("run", "--rm", "--entrypoint", "pip", IMAGE, "list", "--format=freeze").lower()
    # Faker is not on this list: Litestar itself needs it (through polyfactory). Nothing here calls it.
    extra = [n for n in ("pytest", "hypothesis", "ruff", "scikit-learn", "pandas", "optuna", "shap") if f"\n{n}==" in f"\n{names}"]
    assert not extra, f"training or test tools inside: {extra}"
    found = docker("run", "--rm", "--entrypoint", "find", IMAGE, "/app", "-name", "*.pkl", "-o", "-name", "*.joblib", "-o", "-name", ".env*")
    assert not found, f"must not be inside: {found}"

    start = time.perf_counter()
    box = docker("run", "-d", "--rm", "--read-only", "--tmpfs", "/tmp", "-e", "PAGES_URL=", "-p", f"127.0.0.1:{PORT}:10000", IMAGE)
    try:
        while True:
            try:
                status, body, _ = ask("/api/v1/health")
                break
            except (urllib.error.URLError, ConnectionError, TimeoutError):
                assert time.perf_counter() - start < MOST_SECONDS, "did not start in time:\n" + docker("logs", box)
                time.sleep(0.2)
        took = time.perf_counter() - start
        health = json.loads(body)
        assert status == 200 and len(health["models"]) == 4 and all(m["inStep"] for m in health["models"]), health
        assert took < MOST_SECONDS
        print(f"runs as user {uid}, ready in {took:.1f} s, {health['markets']} markets, 4 models checked")
        assert ask("/")[1].startswith(b"<!doctype html>")
        pdf = ask("/api/v1/markets/mh-lasalgaon/report.pdf?lang=ta")
        assert pdf[0] == 200 and pdf[1].startswith(b"%PDF"), pdf[1][:200]
        for name, path in (("market", "/api/v1/markets/mh-lasalgaon"), ("explain", "/api/v1/markets/mh-lasalgaon/explain")):
            times = [ask(path) for _ in range(20)]
            assert all(t[0] == 200 for t in times)
            print(f"{name}: middle {statistics.median(t[2] for t in times):.0f} ms, slowest {max(t[2] for t in times):.0f} ms; first PDF {pdf[2]:.0f} ms")
        print("memory", docker("stats", "--no-stream", "--format", "{{.MemUsage}}", box))
    finally:
        docker("stop", box)
    print("ok")


if __name__ == "__main__":
    main()
