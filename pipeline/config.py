"""Global deterministic configuration for MandiScreen v3.

Single source of truth for paths, random seed locking, verified policy regime dates,
and strict reproducibility settings across numpy, random, lightgbm, scikit-learn,
optuna, and optional torch.
"""
from __future__ import annotations

import os
import random
from pathlib import Path
from typing import Final

import numpy as np

# ── Global Seed Lock ──────────────────────────────────────────────────────────
SEED: Final[int] = 42
os.environ.setdefault("PYTHONHASHSEED", str(SEED))
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

# ── Canonical Project Paths ───────────────────────────────────────────────────
ROOT: Final[Path] = Path(__file__).resolve().parent.parent
DATA_DIR: Final[Path] = ROOT / "data"
PARQUET_DIR: Final[Path] = DATA_DIR / "parquet"
DUCKDB_PATH: Final[Path] = DATA_DIR / "mandiscreen.duckdb"
SQLITE_PATH: Final[Path] = DATA_DIR / "app_state.sqlite"
MODEL_DIR: Final[Path] = DATA_DIR / "model"
ARTIFACTS_DIR: Final[Path] = ROOT / "artifacts"
DOCS_DIR: Final[Path] = ROOT / "docs"
REPORTS_DIR: Final[Path] = ARTIFACTS_DIR / "reports"
WEB_DIR: Final[Path] = ROOT / "web"

# ── Feature & Evaluation Constants ────────────────────────────────────────────
BLOCK_SIZE: Final[int] = 25
MIN_PAST_BLOCKS: Final[int] = 4  # Strictly trailing past blocks (no future leak)
MIN_TOTAL_BLOCKS: Final[int] = MIN_PAST_BLOCKS + 1
REPEAT_RULE_THRESHOLD: Final[float] = 0.60
VARIETY_MISMATCH_GAP: Final[float] = 0.30  # >30% persistent cross-market gap
OVERNIGHT_SPIKE_PCT: Final[float] = 25.0   # >25% 1-day jump sanity guard
DEFAULT_OPTUNA_TRIALS: Final[int] = 24

# ── Verified Indian Onion Policy Regimes (NO statutory MSP exists for onion!) ─
# Sources: DGFT notifications, Ministry of Finance, PIB Press Releases.
# Used strictly as macro regime controls (0=normal, 1=export duty, 2=MEP/duty, 3=export ban).
ONION_POLICY_REGIMES: Final[list[tuple[str, str, int, str]]] = [
    ("2008-01-01", "2023-08-18", 0, "Open export regime (no statutory MSP for onion)"),
    ("2023-08-19", "2023-10-27", 1, "40% export duty imposed (MoF)"),
    ("2023-10-28", "2023-12-07", 2, "USD 800/MT Minimum Export Price + 40% duty (DGFT)"),
    ("2023-12-08", "2024-05-03", 3, "Onion export ban active (DGFT)"),
    ("2024-05-04", "2024-09-12", 2, "Ban lifted; USD 550/MT MEP + 40% duty (DGFT)"),
    ("2024-09-13", "2025-03-31", 1, "MEP removed; 20% export duty (MoF)"),
    ("2025-04-01", "2027-12-31", 0, "Zero export duty regime (effective Apr 2025)"),
]


def policy_regime_for_date(iso_date: str) -> int:
    """Return integer policy regime code for an ISO date string (YYYY-MM-DD)."""
    for start, end, code, _ in ONION_POLICY_REGIMES:
        if start <= iso_date <= end:
            return code
    return 0


def seed_everything(seed: int = SEED) -> np.random.Generator:
    """Lock Python random, NumPy, hash seed, and optional PyTorch deterministically."""
    os.environ["PYTHONHASHSEED"] = str(seed)
    random.seed(seed)
    np.random.seed(seed)
    try:
        import torch  # type: ignore[import-not-found]
    except ImportError:
        torch = None
    if torch is not None:
        torch.manual_seed(seed)
        if hasattr(torch, "use_deterministic_algorithms"):
            torch.use_deterministic_algorithms(True)
    return np.random.default_rng(seed)


def ensure_dirs() -> None:
    """Create standard output directories idempotently."""
    for d in (PARQUET_DIR, MODEL_DIR, ARTIFACTS_DIR, DOCS_DIR, REPORTS_DIR):
        d.mkdir(parents=True, exist_ok=True)
