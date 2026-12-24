"""Rescore tomato, potato and carrot markets with their saved models and rewrite the app's crop pages. No training.

    python pipeline/publish_crops.py

Reads the crop panels from DuckDB (built by pipeline/db.py, with each day's new rows merged in by
pipeline/ingest_daily.py) and the models saved by pipeline/train_multicrop.py in data/model/<crop>/.
Writes the same files as training does (pipeline/crop_publish.py), so a daily refresh shows today's prices
and verdicts for every crop, not only onion. A crop without a saved model is left as it is.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import crop_publish as cp
import duckdb
import facts
import features as feat
from config import DUCKDB_PATH, MODEL_DIR, ROOT, SEED, seed_everything
from stack import Stack

CROPS = ("tomato", "potato", "carrot")


def thin_states_of(stack: Stack, crop: str) -> list[str]:
    """States where the crop's screen abstains: saved with the model, or read from the training report."""
    if stack.meta.get("thin_states") is not None:
        return list(stack.meta["thin_states"])
    report = json.loads((MODEL_DIR / "multicrop_eval_report.json").read_text(encoding="utf-8"))
    return list(report["crops"][crop]["data_summary"]["thin_states_abstained"])


def publish(crop: str, con: duckdb.DuckDBPyConnection, base_places: dict[str, Any], folder: Path = MODEL_DIR) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
    if not (folder / crop / "stack.json").exists():
        print(f"[{crop}] no saved model: page left unchanged", flush=True)
        return None
    df = cp.load_crop_panel(con, crop)
    sup = cp.load_state_supply(con, crop)
    ctx = cp.prepare(crop, df, base_places, sup)
    blocks = feat.make_causal_blocks(ctx.full, ctx.markets)
    stack = Stack.load(folder / crop)
    thin = thin_states_of(stack, crop)
    latest, rows = cp.score_latest(stack, crop, blocks, thin)
    facts.write(crop, stack, blocks, thin=thin, model=folder / crop)
    board_map, board_check, next_per, next_summary = cp.run_checks(ctx.full, ctx.markets)
    web_markets, as_of, first = cp.write_app(crop, ctx, latest, blocks, board_map, board_check, next_per, next_summary)
    meta = cp.available_meta(crop, len(ctx.full), web_markets, as_of, first, board_check, next_summary)
    report = json.loads((folder / "multicrop_eval_report.json").read_text(encoding="utf-8"))["crops"].get(crop)
    if report:
        meta["ai"] = cp.ai_summary(report)
    print(f"[{crop}] as of {as_of}: {len(web_markets)} markets, {meta['judged']} judged, {len(latest)} scored by the model", flush=True)
    return meta, rows


def main() -> None:
    seed_everything(SEED)
    base_places = json.loads((ROOT / "data/clean/places.json").read_text(encoding="utf-8"))
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        done = {crop: publish(crop, con, base_places) for crop in CROPS}
        carrot_sup = cp.load_state_supply(con, "carrot")
    finally:
        con.close()
    if not all(done[c] for c in ("tomato", "potato")):
        print("tomato or potato has no saved model: run pipeline/train_multicrop.py first", flush=True)
        return
    rows = [r for got in done.values() if got for r in got[1]]
    cp.write_shared({c: (got[0] if got else None) for c, got in done.items()}, rows, cp.state_supply_stats(carrot_sup, "carrot"), carrot_sup)


if __name__ == "__main__":
    main()
