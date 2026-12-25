"""What the daily refresh published, read at start and again when newer pages arrive (server/fresh.py): every market of every crop, its price line, and the test results.

The app reads the same files from /data. The API answers from them too, so the two can never disagree.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from server.schema import Crop

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))  # names, features, stack and verdict are shared with the pipeline

DIST = Path(os.environ.get("SITE_DIST", ROOT / "web" / "dist"))
PAGES: dict[Crop, str] = {"onion": "index.json", "tomato": "crops/tomato.json", "potato": "crops/potato.json", "carrot": "crops/carrot.json"}
FEED_STATE = {"KL": "Keralam"}  # the feed's own name for a state, where it differs from ours


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def data_folder(dist: Path = DIST) -> Path:
    return dist / "data" if (dist / "data" / "index.json").exists() else ROOT / "web" / "public" / "data"  # before a build


class Published:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.pages: dict[Crop, dict[str, Any]] = {c: read(folder / p) for c, p in PAGES.items() if (folder / p).exists()}
        self.markets: dict[str, dict[str, Any]] = {}  # the published market by id, exactly as in the file
        self.crop_of: dict[str, Crop] = {}
        self.feed_state: dict[str, str] = {}
        self.stopped: dict[str, dict[str, Any]] = {}
        for crop, page in self.pages.items():
            state_names = {s["id"]: s["name"] for s in page["states"]}
            for m in page["markets"]:
                self.markets[m["id"]], self.crop_of[m["id"]] = m, crop
                self.feed_state[m["id"]] = FEED_STATE.get(m["state"], state_names[m["state"]])
            old = folder / "stopped" / f"{crop}.json"
            self.stopped |= {m["id"]: m for m in read(old)["markets"]} if old.exists() else {}
        self.sorted_ids = {c: sorted(m["id"] for m in p["markets"]) for c, p in self.pages.items()}
        self.validation: dict[str, Any] = read(folder / "validation.json")
        self.tests: dict[str, dict[str, Any]] = {"onion": {"ai": self.validation["ai"], "check": {"boards": self.validation["boards"], "next": self.validation["next"]}}}
        self.alerts: dict[str, Any] = self._maybe("alerts.json", {"made": "", "days": 0, "jump": 0, "alerts": []})  # pipeline/alerts.py
        self.cases: dict[str, Any] = self._maybe("cases.json", {"made": "", "cases": []})                              # pipeline/agent.py
        self.tests |= {c["id"]: {"ai": c["ai"], "check": c["check"]} for c in read(folder / "crops" / "available.json")["crops"]}

    def _maybe(self, name: str, without: dict[str, Any]) -> dict[str, Any]:
        return read(self.folder / name) if (self.folder / name).exists() else without

    def series(self, ident: str) -> dict[str, Any]:
        """Only for ids in self.markets, so a request can never name a file of its own."""
        return read(self.folder / "series" / f"{self.markets[ident]['id']}.json")


SITE = Published(data_folder())
