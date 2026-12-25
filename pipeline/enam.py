"""Official eNAM (National Agriculture Market) lists from data.gov.in, joined to our markets.

enam.gov.in itself has no usable list: its list calls returned HTTP 500 on 2026-12-20 and, from 2026-12-21, every
address on it (even a made-up one) returns the same fallback page. The Ministry of Agriculture's own lists are
published on data.gov.in, the portal our prices come from:

  3b13a9de-bbcf-4408-8096-d93e8ab3e950  State wise name of mandis integrated with e-NAM as on September 2016 (names)
  a5803bc1-f194-48be-a916-74a0406de068  State/UT-wise number of mandis integrated with e-NAM as on 31-10-2024 (counts)

The 2016 list names 44 Telangana and 12 Andhra Pradesh markets (none in our other four states). By 2024 there were
more (Telangana 57, Andhra Pradesh 33, Tamil Nadu 157, Maharashtra 133, Kerala 6, Karnataka 5), so a market that is
not on the 2016 list is "unknown", never "not on eNAM".

Writes data/raw/enam_mandis.csv (read by pipeline/db.py), data/raw/enam_state_counts.csv and the raw replies in
data/raw/enam/. Needs your own DATA_GOV_KEY in .env (no shared key).

`slice` measures how often each crop's saved model flags real prices in listed eNAM markets and in the other markets of
the same states. Only stretches ending in 2025-2026 are used: the models were trained on 2014-2024, so these are prices
they never saw. The deployed limits and guards are applied, exactly as in the app. This describes; it proves nothing
about any market. Writes artifacts/reports/enam_slice.json.

Run: python pipeline/enam.py          (lists)
     python pipeline/enam.py slice    (after db.py; also records it in eval_report.json)
     python pipeline/enam.py record   (only copy an existing slice into eval_report.json; no scoring)
"""
from __future__ import annotations

import csv
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import fetch  # noqa: E402
import names  # noqa: E402

RAW = ROOT / "data" / "raw"
NAMES_RESOURCE = "3b13a9de-bbcf-4408-8096-d93e8ab3e950"
COUNTS_RESOURCE = "a5803bc1-f194-48be-a916-74a0406de068"
NAMES_AS_OF = "2016-09-30"
COUNTS_AS_OF = "2024-10-31"
OUT_MARKETS = RAW / "enam_mandis.csv"
OUT_COUNTS = RAW / "enam_state_counts.csv"
SLICE_REPORT = ROOT / "artifacts" / "reports" / "enam_slice.json"
HOLDOUT_FROM = "2025-01-01"
# The list's own spelling -> the feed's spelling, only where it is plainly the same town (checked by district).
SPELLING = {
    ("AP", "Vijaywada"): "Vijayawada", ("AP", "Pidugralla"): "Piduguralla", ("AP", "Chittoor"): "Chittor",
    ("AP", "Gurramkonda"): "Guramkonda Sub-yard of AMC Valmikipuram",  # the same yard, now run by Valmikipuram AMC
    ("TS", "Mahbubnagar"): "Mahabubnagar", ("TS", "Miryalaguda"): "Miryalguda", ("TS", "Shankarpalli"): "Shankarapally",
}
# Not matched on purpose: different towns with similar names (Devarakonda/Devarakadra, Gadwal/Gaddiannaram,
# Tiruchanuru/Tirupati, Tirumalgiri/Tirupati). Most other listed markets trade grain and never report our crops.


def get(resource: str, key: str, tries: int = 5) -> dict:
    query = urllib.parse.urlencode({"api-key": key, "format": "json", "limit": "5000"})
    for attempt in range(1, tries + 1):
        try:
            with urllib.request.urlopen(f"https://api.data.gov.in/resource/{resource}?{query}", timeout=180) as reply:
                data = json.loads(reply.read().decode("utf-8"))
            break
        except (TimeoutError, OSError, json.JSONDecodeError) as e:
            if attempt == tries:
                raise RuntimeError(f"data.gov.in resource {resource} did not answer after {tries} tries: {e}") from e
            time.sleep(10 * attempt)
    if not data.get("records"):
        raise RuntimeError(f"data.gov.in resource {resource} returned no records: {data.get('message', '')}")
    return data


def latest(resource: str, key: str) -> dict:
    """The portal's current reply, saved under data/raw/enam/. When the portal is down, the last saved reply is used and said so."""
    saved = RAW / "enam" / f"{resource}.json"
    try:
        data = get(resource, key)
    except RuntimeError as e:
        if not saved.exists():
            raise
        print(f"data.gov.in did not answer ({e}); using the reply saved on {json.loads(saved.read_text(encoding='utf-8'))['fetched_on']}")
        return json.loads(saved.read_text(encoding="utf-8"))
    keep = {k: data.get(k) for k in ("title", "desc", "org", "updated_date", "total", "field", "records")}
    keep["fetched_on"] = time.strftime("%Y-%m-%d")
    saved.write_text(json.dumps(keep, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
    return keep


def state_code(text: str) -> str | None:
    """'TELANGANA (44)' or 'Andhra Pradesh' -> 'TS' / 'AP'; None for states we do not cover."""
    plain = re.sub(r"\s*\(\d+\)\s*$", "", text).strip().title()
    return names.STATES.get(plain)


def market_rows(data: dict) -> list[dict[str, str]]:
    rows = []
    for r in data["records"]:
        st = state_code(str(r["state"]))
        if st and str(r["apmc"]).strip():
            market = SPELLING.get((st, str(r["apmc"]).strip()), str(r["apmc"]).strip())
            rows.append({"state": st, "market": market, "listed_name": str(r["apmc"]).strip(), "as_of": NAMES_AS_OF,
                         "source": f"data.gov.in {NAMES_RESOURCE}"})
    return rows


def count_rows(data: dict) -> list[dict[str, str | int]]:
    return [{"state": names.STATES[r["state_ut"]], "mandis_on_enam": int(r["number_of_mandis_integrated_with_e_nam_platform"]),
             "as_of": COUNTS_AS_OF, "source": f"data.gov.in {COUNTS_RESOURCE}"}
            for r in data["records"] if r["state_ut"] in names.STATES]


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    key = fetch.read_key()
    (RAW / "enam").mkdir(parents=True, exist_ok=True)
    listed, counts = latest(NAMES_RESOURCE, key), latest(COUNTS_RESOURCE, key)
    markets, states = market_rows(listed), count_rows(counts)
    write_csv(OUT_MARKETS, markets)
    write_csv(OUT_COUNTS, states)
    by_state = {s: sum(m["state"] == s for m in markets) for s in sorted({m["state"] for m in markets})}
    print(f"eNAM: {len(markets)} named markets in our states as of {NAMES_AS_OF} {by_state}; "
          f"counts as of {COUNTS_AS_OF}: {{{', '.join(f'{r['state']}: {r['mandis_on_enam']}' for r in states)}}}")


def listed_places() -> set[str]:
    with OUT_MARKETS.open(encoding="utf-8") as f:
        return {f"{r['state'].lower()}-{names.market_key(r['market'], r['state'])}" for r in csv.DictReader(f)}


def holdout_flags(stack: Any, blocks: dict[str, Any], thin: list[str], mismatch: set[str], place_of: Any) -> list[dict[str, Any]]:
    """One row per 2025-2026 stretch in a state with listed markets: was it flagged, with the app's own rules?"""
    import features as feat
    import numpy as np
    from config import REPEAT_RULE_THRESHOLD

    rows = []
    for ident, bs in sorted(blocks.items()):
        keep = [b for b in bs if b["start_iso"] >= HOLDOUT_FROM and b["state"] in ("TS", "AP")]
        if not keep:
            continue
        vecs = [feat.vector_for_block(b) for b in keep]
        x = np.array([[v[c] for c in stack.feat_cols] for v in vecs], dtype=np.float64)
        bands = stack.decide(stack.components(x)["cal"], np.array([b["state"] for b in keep]))
        for b, v, band in zip(keep, vecs, bands):
            guarded = v["raw_gap_level"] > 0 or b["state"] in thin or ident in mismatch
            rows.append({"id": ident, "place": place_of(ident), "state": b["state"], "to": b["end_iso"],
                         "look": float(band == "look" and not guarded and v["raw_repeats"] < REPEAT_RULE_THRESHOLD)})
    return rows


def slice_report() -> dict:
    import crop_publish as cp
    import duckdb
    import features as feat
    import ml_stats as ms
    import pandas as pd
    import publish_crops as pc
    import score_markets as smk
    from config import DUCKDB_PATH, MODEL_DIR
    from stack import Stack

    listed = listed_places()
    out: dict = {"what": "share of 2025-2026 stretches flagged 'worth a closer look' (deployed limits and guards), Telangana and Andhra Pradesh",
                 "list": f"data.gov.in {NAMES_RESOURCE}, as of {NAMES_AS_OF}", "holdout_from": HOLDOUT_FROM, "crops": {}}
    live, markets, meta = smk.load_live()
    mismatch = set(meta.loc[meta["variety_mismatch"].fillna(False).astype(bool), "id"]) if "variety_mismatch" in meta else set()
    place_by_id = {m: v.get("place", m) for m, v in markets.items()} if isinstance(markets, dict) else {}
    per_crop = {"onion": holdout_flags(Stack.load(MODEL_DIR / "onion"), smk.live_blocks(live, markets), [], mismatch, lambda i: place_by_id.get(i, i))}
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        base_places = json.loads((ROOT / "data" / "clean" / "places.json").read_text(encoding="utf-8"))
        for crop in pc.CROPS:
            stack = Stack.load(MODEL_DIR / crop)
            ctx = cp.prepare(crop, cp.load_crop_panel(con, crop), base_places, cp.load_state_supply(con, crop))
            per_crop[crop] = holdout_flags(stack, feat.make_causal_blocks(ctx.full, ctx.markets), pc.thin_states_of(stack, crop), set(),
                                           lambda i, c=crop: i[len(c) + 1:])
    finally:
        con.close()
    pooled = []
    for crop, rows in per_crop.items():
        frame = pd.DataFrame(rows)
        if frame.empty:
            continue
        frame["listed"] = frame["place"].isin(listed)
        frame["crop"] = crop
        pooled.append(frame)
        out["crops"][crop] = {grp: {"markets": int(g["id"].nunique()), "stretches": len(g), **ms.market_rate(g["look"].to_numpy(), g["id"].to_numpy())}
                              for grp, g in (("listed_on_enam", frame[frame["listed"]]), ("not_listed", frame[~frame["listed"]])) if len(g)}
    allf = pd.concat(pooled)
    out["all_crops"] = {grp: {"markets": int(g["id"].nunique()), "stretches": len(g), **ms.market_rate(g["look"].to_numpy(), g["id"].to_numpy())}
                        for grp, g in (("listed_on_enam", allf[allf["listed"]]), ("not_listed", allf[~allf["listed"]]))}
    a, b = out["all_crops"]["listed_on_enam"], out["all_crops"]["not_listed"]
    overlap = not (a["hi"] < b["lo"] or b["hi"] < a["lo"])
    out["caution"] = (f"Small numbers: {a['markets']} listed and {b['markets']} other markets; onion has "
                      f"{out['crops'].get('onion', {}).get('listed_on_enam', {}).get('markets', 0)} listed market with 2025-2026 stretches.")
    out["reading"] = ("The two ranges overlap: no measurable difference between listed eNAM markets and the others." if overlap else
                      f"Listed eNAM markets are flagged {'less' if a['v'] < b['v'] else 'more'} often than the others; "
                      "a description only, since markets did not join eNAM at random.")
    out["listed_markets_matched"] = int(allf.loc[allf["listed"], "place"].nunique())
    SLICE_REPORT.write_text(json.dumps(out, indent=1), encoding="utf-8", newline="\n")
    record_slice()
    return out


def record_slice() -> None:
    """Put the measured slice into the onion evaluation report (both copies) without retraining anything.
    The slice uses the saved models only, so it does not need a training run; train_eval.py reads the same file."""
    slice_data = json.loads(SLICE_REPORT.read_text(encoding="utf-8"))
    for path in (ROOT / "artifacts" / "reports" / "eval_report.json", ROOT / "eval_report.json"):
        report = json.loads(path.read_text(encoding="utf-8"))
        report["real_world"]["enam_slice"] = slice_data
        path.write_text(json.dumps(report, indent=2), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["record"]:
        record_slice()
    elif sys.argv[1:] == ["slice"]:
        r = slice_report()
        print(json.dumps(r["all_crops"]), "|", r["reading"])
    else:
        main()
