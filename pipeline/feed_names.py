"""Remember how the government feed spells each market, so pages show "V. Kota (Sub-yard of AMC, Palamaneru)", not a name rebuilt from a key.

    python pipeline/feed_names.py        # read the downloaded histories in data/bulk/<crop>/ and data/crops/

Writes data/clean/feed_names.json: {place: {"name", "label", "seen"}}, the spelling on the newest day seen. Names already stored stay when a
download is missing (the raw files are not in git), and are replaced only by a newer spelling.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import duckdb

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import names as N  # noqa: E402

OUT = ROOT / "data" / "clean" / "feed_names.json"


def raw_files() -> list[Path]:
    return [p for folder in ("data/bulk/*", "data/crops") for p in sorted(ROOT.glob(f"{folder}/*.jsonl"))]


def read_names(files: list[Path]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for path in files:
        if not path.stat().st_size:
            continue
        rows = duckdb.execute("""SELECT State, Market, max(strptime(Arrival_Date, '%d/%m/%Y'))::DATE::VARCHAR AS seen
                                 FROM read_json(?, format='newline_delimited', columns={State: 'VARCHAR', Market: 'VARCHAR', Arrival_Date: 'VARCHAR'})
                                 GROUP BY ALL ORDER BY seen, Market""", [str(path)]).fetchall()
        merge(out, rows)
    return out


def merge(out: dict[str, dict[str, Any]], rows: list[tuple[str, str, str]]) -> None:
    for state, market, seen in rows:
        st = N.STATES.get(state)
        if not st:
            continue
        place = f"{st.lower()}-{N.market_key(market, st)}"
        if place not in out or seen >= out[place]["seen"]:
            label = N.kind_label(market, st)[1]
            out[place] = {"name": N.show_name(market, st), **({"label": label} if label else {}), "seen": seen}


def main() -> None:
    stored = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    for place, new in read_names(raw_files()).items():
        if place not in stored or new["seen"] >= stored[place]["seen"]:
            stored[place] = new
    OUT.write_text(json.dumps(dict(sorted(stored.items())), indent=0, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(len(stored), "market names")


if __name__ == "__main__":
    main()
