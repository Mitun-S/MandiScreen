"""Rebuild everything from the downloaded prices and test it. Stops at the first failing step, so a bad build is never served.

    python pipeline/refresh.py              # rebuild data, database, scores and app snapshot, then run tests
    python pipeline/refresh.py --retrain    # also retrain the onion and multi-crop models (slow, deterministic)
    python pipeline/refresh.py --no-tests   # skip the test step (used by the daily ingest job, which tests separately)

Works the same on Windows, Linux and macOS: every step runs with the current Python interpreter.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DATA_STEPS = ["rejoin.py", "pack.py", "clean.py", "feed_names.py", "places.py", "rain.py", "arrivals.py", "boards.py", "db.py", "datasets.py"]
TRAIN_STEPS = ["train_eval.py", "train_multicrop.py"]
# The database also holds what was published (market list, chart prices, coverage), so it is brought up to date last.
PUBLISH_STEPS = ["score_markets.py", "score.py", "publish_crops.py", "coverage.py", "alerts.py", "agent.py", "db.py"]


def run(cmd: list[str]) -> None:
    started = time.time()
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONHASHSEED": "42"}
    print(f"> {' '.join(cmd)}", flush=True)
    done = subprocess.run(cmd, cwd=ROOT, env=env, check=False)
    if done.returncode != 0:
        raise SystemExit(f"step failed ({done.returncode}): {' '.join(cmd)}")
    print(f"  ok in {time.time() - started:.1f}s", flush=True)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--retrain", action="store_true")
    ap.add_argument("--fresh", action="store_true", help="ask the state market boards for their newest arrivals too (the daily job)")
    ap.add_argument("--no-tests", action="store_true")
    args = ap.parse_args(argv)
    steps = DATA_STEPS + (TRAIN_STEPS if args.retrain else []) + PUBLISH_STEPS
    for step in steps:
        run([sys.executable, str(Path("pipeline") / step), *(["--fresh"] if args.fresh and step == "arrivals.py" else [])])
    if not args.no_tests:
        run([sys.executable, str(Path("pipeline") / "readme_numbers.py")])
        if importlib.util.find_spec("pptx"):  # only with requirements-extra.txt; without it the deck and its test are left alone
            run([sys.executable, str(Path("docs") / "deck.py")])
        run([sys.executable, "-m", "pytest", "-q", "tests"])
        run(["node", "--test", "tests/names.test.mjs"])
    print("refresh complete", flush=True)


if __name__ == "__main__":
    main()
