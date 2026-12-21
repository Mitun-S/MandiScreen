"""One-command Phase 2 data refresh & multi-crop backfill runner.

Simply paste your free `DATA_GOV_KEY` into `.env` (and/or drop Agmarknet/Kaggle CSVs
into `data/bulk/<crop>/`, and/or drop `data/raw/enam_mandis.csv`), then run:

    .\\.venv\\Scripts\\python.exe pipeline/fetch_all_data.py

What it does automatically (zero silent failures, zero fake data):
  1. Loads `.env` into environment without external dependencies.
  2. If `DATA_GOV_KEY` is configured: fetches up to 365 days for Tomato, Potato & Carrot
     (1,000 rows/call!) + refreshes Onion (`update.py`) + rescores crop pages (`publish_crops.py`).
  3. If any CSV/JSONL files exist in `data/bulk/{onion,tomato,potato,carrot}/`:
     runs `ingest_bulk_csv.py` (history downloads from `crops.py history` are skipped) + `publish_crops.py`.
  4. Verifies Open-Meteo weather cache (`fetch_weather_full.py` — instant no-op when cached).
  5. Rebuilds DuckDB + Parquet + SQLite WAL + `crop_coverage` + `enam_verified` (`db.py`).
  6. Runs `pytest tests/test_phase2_db.py` to assert all integrity invariants pass.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"
BULK_DIR = ROOT / "data" / "bulk"
PY = sys.executable


def is_history_download(path: Path) -> bool:
    """A full-history download from `crops.py history` (it has a <crop>_fetch.json beside it): not a manual bulk drop."""
    return path.with_name(f"{path.stem}_fetch.json").exists()


def _load_dotenv(path: Path = ENV_PATH) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


def _run(label: str, args: list[str]) -> int:
    print(f"\n── {label} ──", flush=True)
    proc = subprocess.run([PY, *args], cwd=str(ROOT), check=False)
    print(f"[exit {proc.returncode}] {label}", flush=True)
    return proc.returncode


def main() -> int:
    _load_dotenv()
    api_key = os.environ.get("DATA_GOV_KEY", "").strip()
    has_key = bool(api_key) and not api_key.startswith("paste_")

    bulk_files = [
        p
        for crop in ("onion", "tomato", "potato", "carrot")
        for p in ((BULK_DIR / crop).glob("*.csv") if (BULK_DIR / crop).exists() else [])
    ] + [
        p
        for crop in ("onion", "tomato", "potato", "carrot")
        for p in ((BULK_DIR / crop).glob("*.jsonl") if (BULK_DIR / crop).exists() else [])
        if not is_history_download(p)
    ]

    enam_exists = (ROOT / "data" / "raw" / "enam_mandis.csv").exists()
    print(f"DATA_GOV_KEY set : {has_key}")
    print(f"Bulk CSV/JSONL   : {len(bulk_files)} file(s)")
    print(f"eNAM directory   : {'FOUND' if enam_exists else 'not provided yet (data/raw/enam_mandis.csv)'}")

    ran_crop_fetch = False
    if has_key:
        _run("Fetch Tomato/Potato/Carrot (365d, 1000 rows/call)", ["pipeline/crops.py", "fetch", "--days", "365", "--minutes", "20"])
        _run("Refresh latest Onion prices", ["pipeline/update.py"])
        ran_crop_fetch = True
    else:
        print("\n[skip] DATA_GOV_KEY not set in .env — skipping live data.gov.in API fetch.", flush=True)

    if bulk_files:
        _run("Ingest bulk CSV/JSONL drops", ["pipeline/ingest_bulk_csv.py"])
        ran_crop_fetch = True

    _run("Verify Open-Meteo weather cache", ["pipeline/fetch_weather_full.py"])
    rc_db = _run("Rebuild DuckDB + Parquet + SQLite WAL + Audit", ["pipeline/db.py"])
    if rc_db != 0:
        return rc_db
    if ran_crop_fetch:
        # New rows reach the crop panels through db.py; the saved models then rescore every crop market.
        _run("Rescore tomato, potato and carrot pages", ["pipeline/publish_crops.py"])
    return _run("Verify Phase 2 invariants (pytest)", ["-m", "pytest", "tests/test_phase2_db.py", "-v"])


if __name__ == "__main__":
    raise SystemExit(main())
