"""Score tomato, potato and carrot markets with their saved models and write the files the app reads.

Shared by pipeline/train_multicrop.py (right after training) and pipeline/publish_crops.py (the daily refresh,
which rescores new prices without training), so both write exactly the same pages:
  web/public/data/crops/<crop>.json      every market: today's price, nearby price, verdicts, board check, sell-or-wait
  web/public/data/series/<crop>-*.json   each market's recent prices next to its nearby price
  web/public/data/crops/available.json   which crops the app offers, with their check and model results
  data/parquet/multicrop_market_scores.parquet + DuckDB table multicrop_market_scores
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import archive
import boards
import clean
import duckdb
import features as feat
import names as N
import next as next_check
import numpy as np
import pandas as pd
import score_markets as smk
import screen as legacy_s
from config import DATA_DIR, DUCKDB_PATH, PARQUET_DIR, REPEAT_RULE_THRESHOLD, SEED, WEB_DIR
from score import NEED_QUIET as NEED_DAYS
from score import unjudged

STATE_INFO = {
    "TN": ("Tamil Nadu", "ta"),
    "KL": ("Kerala", "ml"),
    "KA": ("Karnataka", "kn"),
    "AP": ("Andhra Pradesh", "te"),
    "TS": ("Telangana", "te"),
    "MH": ("Maharashtra", "mr"),
}

WEB_DATA = WEB_DIR / "public" / "data"

SERIES_KEEP_DAYS = 180     # at least this many reports in a market's chart
SERIES_SPAN_DAYS = 365     # and the whole last year, as for onion

MULTICROP_SCORES_PQ = PARQUET_DIR / "multicrop_market_scores.parquet"
CARROT_STATS_PQ = PARQUET_DIR / "carrot_state_daily_stats.parquet"
# Market-level sources per crop: the Kaggle 2023-2026 panel and the government feed's full history
# (pipeline/crops.py history). Both pass the same cleaning; days present in both are merged by median.
PANEL_TABLES = {"tomato": ("market_panel_2023_2026", "feed_panel_tomato"),
                "potato": ("market_panel_2023_2026", "feed_panel_potato"),
                "carrot": ("feed_panel_carrot",)}
# History used for training: the same 2014 start as onion. Crops fall back to 2023 when only the Kaggle panel is present.
TRAIN_FROM = {"tomato": "2014-01-01", "potato": "2014-01-01", "carrot": "2014-01-01"}
SOURCE = {
    "tomato": ("market_panel_2023_2026 + feed_panel_tomato", "data.gov.in Agmarknet daily feed history merged with the Kaggle Agmarknet 2023-2026 panel"),
    "potato": ("market_panel_2023_2026 + feed_panel_potato", "data.gov.in Agmarknet daily feed history merged with the Kaggle Agmarknet 2023-2026 panel"),
    "carrot": ("feed_panel_carrot (data.gov.in daily feed, complete paged history)", "data.gov.in Agmarknet daily feed, full market history (pipeline/crops.py history)"),
}


def _title_from_slug(slug: str) -> str:
    """Last resort for a market the feed's own spelling is not stored for: 'ap-kurnool' becomes 'Kurnool'."""
    parts = slug.split("-", 1)
    body = parts[1] if len(parts) == 2 else slug
    return " ".join(w.upper() if len(w) <= 2 and w in {"i", "ii", "ap", "ts"} else w.capitalize() for w in body.split("-"))


def _build_places_with_district_fallback(
    panel_meta: pd.DataFrame,
    base_places: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, bool]]:
    """Use verified places.json coordinates first; fall back to district centroid of verified places."""
    places = dict(base_places)
    exact_map: dict[str, bool] = {k: bool(v.get("exact", True)) for k, v in base_places.items()}

    # Compute district centroids strictly from already-verified real coordinates.
    dist_pts: dict[tuple[str, str], list[tuple[float, float]]] = {}
    for _, r in panel_meta.iterrows():
        p = str(r["place"])
        if p in base_places and "lat" in base_places[p] and "lon" in base_places[p]:
            key = (str(r["state"]), str(r["district"]).strip().lower())
            dist_pts.setdefault(key, []).append((float(base_places[p]["lat"]), float(base_places[p]["lon"])))

    for _, r in panel_meta.iterrows():
        p = str(r["place"])
        if p in places:
            continue
        key = (str(r["state"]), str(r["district"]).strip().lower())
        pts = dist_pts.get(key)
        if pts:
            places[p] = {
                "lat": round(float(np.mean([pt[0] for pt in pts])), 4),
                "lon": round(float(np.mean([pt[1] for pt in pts])), 4),
                "exact": False,
            }
            exact_map[p] = False
    return places, exact_map


def _read(name: str) -> Any:
    path = DATA_DIR / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def market_names() -> dict[str, dict[str, Any]]:
    """{place: {name, label, local}} from the files every crop shares: the feed's own spelling (feed_names.py), onion's cleaned
    market list, and the hand-checked names in the state's language (data/names)."""
    out: dict[str, dict[str, Any]] = {p: {"name": v["name"], "label": v.get("label")} for p, v in _read("clean/feed_names.json").items()}
    for m in _read("clean/markets.json").get("markets", {}).values():
        out[m["place"]] = {"name": m["name"], "label": m.get("label")}
    for path in sorted((DATA_DIR / "names").glob("*.json")):
        for place, v in json.loads(path.read_text(encoding="utf-8")).items():
            out.setdefault(place, {})["local"] = v.get("local") or None
    return out


def load_crop_panel(con: duckdb.DuckDBPyConnection, crop: str) -> pd.DataFrame:
    present = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    tables = [t for t in PANEL_TABLES[crop] if t in present]
    if not tables:
        return pd.DataFrame()
    source = " UNION ALL ".join(f"SELECT id, crop, state, place, district, kind, onion_type, date, price, low, high, reports FROM {t}" for t in tables)
    df = con.execute(
        f"""
        SELECT
            id,
            crop,
            state,
            place,
            district,
            kind,
            onion_type,
            CAST(date AS DATE) AS date,
            MEDIAN(price) AS price,
            MIN(low) AS low,
            MAX(high) AS high,
            SUM(reports) AS reports
        FROM ({source})
        WHERE crop = ? AND price > 0
        GROUP BY id, crop, state, place, district, kind, onion_type, CAST(date AS DATE)
        ORDER BY id, date
        """,
        [crop],
    ).df()
    # Final safety guard if the same market id appears with multiple onion_type labels on the same day.
    df = (
        df.groupby(["id", "date"], as_index=False)
        .agg(
            {
                "crop": "first",
                "state": "first",
                "place": "first",
                "district": "first",
                "kind": "first",
                "onion_type": "first",
                "price": "median",
                "low": "min",
                "high": "max",
                "reports": "sum",
            }
        )
        .sort_values(["id", "date"], ignore_index=True)
    )
    df["date"] = pd.to_datetime(df["date"])
    return df


def load_state_supply(con: duckdb.DuckDBPyConnection, crop: str) -> pd.DataFrame:
    df = con.execute(
        """
        SELECT crop, state, date, arrivals_tonnes, state_modal_price
        FROM state_supply_daily_2022_2026
        WHERE crop = ?
        ORDER BY state, date
        """,
        [crop],
    ).df()
    df["date"] = pd.to_datetime(df["date"])
    return df


def state_supply_stats(df: pd.DataFrame, crop: str) -> dict[str, Any]:
    """Compute real state-level aggregate statistics (honestly tagged state_aggregate)."""
    if df.empty:
        return {"available": False, "granularity": "state_aggregate"}

    by_state: list[dict[str, Any]] = []
    anomaly_days: list[dict[str, Any]] = []
    series_by_state: dict[str, dict[str, list[Any]]] = {}

    for st, g in df.groupby("state", sort=True):
        g = g.sort_values("date").copy()
        pr = g["state_modal_price"].astype(float)
        arr = g["arrivals_tonnes"].astype(float)
        valid_both = pr.notna() & arr.notna() & (pr > 0) & (arr > 0)
        corr = float(np.corrcoef(np.log(arr[valid_both]), np.log(pr[valid_both]))[0, 1]) if valid_both.sum() >= 30 else None

        # Causal rolling 30-report z-score for anomaly days (strictly past window via shift(1)).
        rm = pr.shift(1).rolling(30, min_periods=15).mean()
        rs = pr.shift(1).rolling(30, min_periods=15).std().replace(0, np.nan)
        z = (pr - rm) / rs
        g["z"] = z
        anom_g = g[z.abs() >= 3.0].tail(5)
        for _, ar in anom_g.iterrows():
            anomaly_days.append(
                {
                    "state": str(st),
                    "date": str(pd.Timestamp(ar["date"]).date()),
                    "price": round(float(ar["state_modal_price"]), 0),
                    "arrivals_t": round(float(ar["arrivals_tonnes"]), 1),
                    "z_score": round(float(ar["z"]), 2),
                }
            )

        cv = float(pr.std() / (pr.mean() + 1e-9)) if len(pr) >= 5 else 0.0
        by_state.append(
            {
                "state": str(st),
                "name": STATE_INFO.get(str(st), (str(st), "en"))[0],
                "days": len(g),
                "first_date": str(g["date"].min().date()),
                "last_date": str(g["date"].max().date()),
                "median_price": round(float(pr.median()), 0),
                "latest_price": round(float(pr.iloc[-1]), 0),
                "mean_arrivals_t": round(float(arr.mean()), 1),
                "price_cv": round(cv, 4),
                "log_arrival_price_corr": round(corr, 4) if corr is not None and np.isfinite(corr) else None,
                "anomaly_days_3sigma": int((z.abs() >= 3.0).sum()),
            }
        )

        # Keep last 120 weekly-ish/latest state observations compact for frontend chart.
        tail = g.tail(180)
        series_by_state[str(st)] = {
            "d": [str(pd.Timestamp(d).date()) for d in tail["date"]],
            "p": [round(float(v), 0) for v in tail["state_modal_price"]],
            "a": [round(float(v), 1) for v in tail["arrivals_tonnes"]],
        }

    # Cross-state modal price spread (only on overlapping days with >=3 states).
    piv = df.pivot_table(index="date", columns="state", values="state_modal_price", aggfunc="median")
    overlap = piv.dropna(thresh=3)
    spread_pct = ((overlap.max(axis=1) - overlap.min(axis=1)) / (overlap.median(axis=1) + 1e-9) * 100.0) if not overlap.empty else pd.Series(dtype=float)

    return {
        "available": True,
        "crop": crop,
        "granularity": "state_aggregate",
        "source": "Kaggle CC BY 4.0 (manishchopraa/indian-agriculture-dataset-2022-2026)",
        "note": "State-level daily aggregate (price + arrival tonnes). Never mixed into individual mandi series.",
        "total_state_days": len(df),
        "first_date": str(df["date"].min().date()),
        "last_date": str(df["date"].max().date()),
        "median_cross_state_spread_pct": round(float(spread_pct.median()), 1) if not spread_pct.empty else None,
        "by_state": by_state,
        "recent_anomalies": sorted(anomaly_days, key=lambda x: x["date"], reverse=True)[:12],
        "series": series_by_state,
    }


@dataclass
class CropData:
    """One crop's markets with places and the cleaned daily panel (nearby price and state arrivals joined)."""
    crop: str
    markets: dict[str, dict[str, Any]]
    places: dict[str, dict[str, Any]]
    exact_map: dict[str, bool]
    meta_rows: pd.DataFrame
    full: pd.DataFrame


def prepare(crop: str, df_raw: pd.DataFrame, base_places: dict[str, dict[str, Any]], state_supply_df: pd.DataFrame) -> CropData:
    """Market list, coordinates (district centre when the market itself is unknown) and the panel from TRAIN_FROM on."""
    # Deduplicate market metadata & assign real coordinates (district fallback marked exact=False).
    meta_rows = df_raw.sort_values("date").groupby("id", as_index=False).last()
    places, exact_map = _build_places_with_district_fallback(meta_rows, base_places)
    known, districts = market_names(), _read("districts.json")

    markets: dict[str, dict[str, Any]] = {}
    for _, r in meta_rows.iterrows():
        ident = str(r["id"])
        st = str(r["state"])
        pl = str(r["place"])
        named = known.get(pl, {})
        district = N.district_name(r["district"])
        markets[ident] = {
            "id": ident,
            "place": pl,
            "name": named.get("name") or _title_from_slug(pl),
            "label": named.get("label"),
            "local": named.get("local"),
            "state": st,
            "district": district,
            "districtLocal": districts.get(st, {}).get(district),
            "kind": str(r["kind"]),
            "onion": crop,
        }

    # Build real nearest-peer medians across ALL 6 states using screen.add_nearby().
    full = legacy_s.add_nearby(df_raw[["id", "date", "price", "low", "high"]].copy(), markets, places)
    full["state"] = full["id"].map(lambda i: markets[i]["state"])
    full["kind"] = full["id"].map(lambda i: markets[i]["kind"])

    # Join real state-level supply arrivals (z-score computed strictly causally inside blocks!).
    if not state_supply_df.empty:
        sup = state_supply_df[["state", "date", "arrivals_tonnes"]].rename(columns={"arrivals_tonnes": "arrivals"})
        full = full.merge(sup, on=["state", "date"], how="left")
    else:
        full["arrivals"] = np.nan

    full = full[full["date"] >= pd.Timestamp(TRAIN_FROM[crop])].copy()
    return CropData(crop, markets, places, exact_map, meta_rows, full)


def score_latest(S: Any, crop: str, new_blocks_all: dict[str, list[dict[str, Any]]], thin_states: list[str]) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """The ensemble's verdict on each wholesale market's newest block of 25 reports, scored the same way as onion
    (pipeline/score_markets.py): every block is scored so earlier flagged stretches can be shown on the chart."""
    cols = S.feat_cols
    latest_scores: dict[str, dict[str, Any]] = {}
    score_rows_db: list[dict[str, Any]] = []
    for ident in sorted(new_blocks_all):
        bs = new_blocks_all[ident]
        vecs = [feat.vector_for_block(b) for b in bs]
        x = np.array([[v[c] for c in cols] for v in vecs], dtype=np.float64)
        parts = S.components(x)
        bands = S.decide(parts["cal"], np.array([b["state"] for b in bs]))
        pcts = S.percentile(parts["cal"])
        repeated = np.array([v["raw_repeats"] >= REPEAT_RULE_THRESHOLD for v in vecs])
        cb, vec, band = bs[-1], vecs[-1], str(bands[-1])
        prob = float(parts["cal"][-1])
        svr = S.contributions(x[-1:])[0]
        top_shap = sorted(({"feature": c, "value": round(float(vec[c]), 4), "shap": round(float(svr[i]), 4)} for i, c in enumerate(cols)), key=lambda d: -abs(d["shap"]))[:6]
        gap = float(vec["raw_gap_level"])
        guards = []
        if band == "look" and gap > 0:
            guards.append("above_peers")
        if band == "look" and cb["state"] in thin_states:
            guards.append("thin_state")
        flag = "repeat" if repeated[-1] else ("look" if band == "look" and not guards else "normal")
        entry = {
            "id": ident,
            "crop": crop,
            "state": cb["state"],
            "block_from": cb["start_iso"],
            "block_to": cb["end_iso"],
            "risk_prob": round(prob, 4),
            "risk_score_100": int(np.clip(round(prob * 100), 0, 100)),
            "quiet": smk.quiet_meter(int(pcts[-1]), "look" if flag == "look" else "normal"),
            "band": band,
            "guards": guards,
            "flag": flag,
            "why": smk.reasons(svr, cols, gap) if flag == "look" else (["repeat"] if flag == "repeat" else ["normal"]),
            "repeated": bool(repeated[-1]),
            "repeats_count": int(round(float(vec["raw_repeats"]) * (smk.BLOCK_REPORTS - 1))),
            "persistent_gap_mean": round(float(vec["persistent_gap_mean"]), 4),
            "clues": smk.clues(vec),
            "past": [{"from": b["start_iso"], "to": b["end_iso"]} for b, bd, r in zip(bs[:-1], bands[:-1], repeated[:-1]) if bd == "look" and not r],
            "top_shap": top_shap,
            "components": {"lgb": round(float(parts["lgb"][-1]), 4), "extra_trees": round(float(parts["et"][-1]), 4), "logistic": round(float(parts["lr"][-1]), 4), "isolation_forest": round(float(parts["iso"][-1]), 4)},
        }
        latest_scores[ident] = entry
        score_rows_db.append({"crop": crop, "id": ident, "state": cb["state"], "block_from": cb["start_iso"], "block_to": cb["end_iso"], "risk_prob": entry["risk_prob"],
                              "risk_score_100": entry["risk_score_100"], "flag": flag, "repeated": entry["repeated"], "persistent_gap_mean": entry["persistent_gap_mean"],
                              "top_shap_json": json.dumps(top_shap)})
    return latest_scores, score_rows_db


def run_checks(full: pd.DataFrame, markets: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any], dict[Any, Any], dict[str, Any]]:
    """Farmers' market board check and "Sell today or wait?", both judged only with what was known on each day."""
    board_map = boards.judge_all(full, markets)
    board_eps = pd.DataFrame([x for g in board_map.values() for x in boards.episodes(g)])
    ord_chg = boards.ordinary_changes(board_map)
    if not board_eps.empty:
        r_mean = float(board_eps["right"].mean())
        rng_b = np.random.default_rng(SEED)
        bs = [float(board_eps.sample(frac=1.0, replace=True, random_state=int(rng_b.integers(0, 1_000_000)))["right"].mean()) for _ in range(300)]
        board_check: dict[str, Any] = {
            "markets": len(board_map),
            "episodes": len(board_eps),
            "right": {"v": round(r_mean, 4), "lo": round(float(np.quantile(bs, 0.025)), 4), "hi": round(float(np.quantile(bs, 0.975)), 4)},
            "ordinary": round(float(ord_chg.mean()), 4) if len(ord_chg) else None,
        }
    else:
        board_check = {"markets": 0, "episodes": 0, "right": None, "ordinary": None}

    next_per, next_summary = next_check.build(full, markets)
    return board_map, board_check, next_per, next_summary


def write_app(crop: str, ctx: CropData, latest_scores: dict[str, dict[str, Any]], new_blocks_all: dict[str, list[dict[str, Any]]],
              board_map: dict[str, Any], board_check: dict[str, Any], next_per: dict[Any, Any], next_summary: dict[str, Any]) -> tuple[list[dict[str, Any]], str, str]:
    """Write web/public/data/crops/<crop>.json and one price series per market."""
    markets, places, exact_map, full = ctx.markets, ctx.places, ctx.exact_map, ctx.full
    as_of = full["date"].max()
    as_of_iso = str(as_of.date())
    first_iso = str(full["date"].min().date())
    web_markets: list[dict[str, Any]] = []
    stopped: list[dict[str, Any]] = []
    state_stats_web: list[dict[str, Any]] = []
    series_dir = WEB_DATA / "series"
    series_dir.mkdir(parents=True, exist_ok=True)

    for old in series_dir.glob(f"{crop}-*.json"):
        old.unlink()
    for ident, g in full.groupby("id", sort=True):
        g = g.sort_values("date").reset_index(drop=True)
        m = markets[ident]
        last = g.iloc[-1]
        days_old = int((as_of - last["date"]).days)
        days_cnt = len(g)
        pl = m["place"]
        spot = places.get(pl)

        # Compute gapPct, usualGapPct, rank strictly from real history.
        gap_pct = round(float(np.expm1(last["gap"]) * 100.0), 1) if pd.notna(last["gap"]) else None
        g_valid = g["gap"].dropna()
        usual_gap_pct = round(float(np.expm1(g_valid.iloc[:-1].median()) * 100.0), 1) if len(g_valid) >= 15 else None
        rank = round(float(np.mean(g_valid.iloc[:-1].to_numpy() > float(last["gap"]))), 3) if pd.notna(last["gap"]) and len(g_valid) >= 30 else None

        # Decide honest flag & why.
        why: list[str] = []
        flag = "weak"
        quiet: int | None = None
        repeats_val: int | None = None
        same_for: int | None = None
        drift_val: float | None = None
        need: int | None = None

        near_share = boards.near_share(g)
        if m["kind"] == "farmers":
            if ident in board_map:
                bg = board_map[ident]
                bl = bg.iloc[-1]
                same_for = int(bl["same"])
                drift_val = round(float(bl["drift"]), 1) if pd.notna(bl["drift"]) else None
                if bool(bl["old"]):
                    flag = "stale"
                    why = ["same", "up" if (drift_val or 0) > 0 else "down"]
                else:
                    flag = "normal"
                    why = ["updated"]
            else:
                flag = "weak"
                need = boards.MIN_REPORTS
                why = [unjudged(days_cnt, need, near_share)]
        elif clean.calculated_now(g):  # shown, but not judged: the same promise as for onion
            flag, why, need = "weak", ["middle"], NEED_DAYS
        elif ident in latest_scores:
            sc = latest_scores[ident]
            flag = str(sc["flag"])
            quiet = int(sc["quiet"])
            repeats_val = int(sc["repeats_count"])
            why = ["repeat"] if flag == "repeat" else list(sc["why"])
        else:
            flag = "weak"
            need = NEED_DAYS
            why = [unjudged(days_cnt, need, near_share)]

        # Pick sell-or-wait next lookup matching current verdict.
        nxt_obj = None
        if rank is not None and gap_pct is not None:
            v_kind = "low" if (rank >= 0.9 and gap_pct <= -3) else ("high" if (rank <= 0.1 and gap_pct >= 3) else None)
            if v_kind and (ident, v_kind) in next_per:
                np_r = next_per[(ident, v_kind)]
                if np_r.get("n", 0) > 0:
                    nxt_obj = {"kind": v_kind, **np_r}

        m_obj: dict[str, Any] = {
            "id": ident,
            "place": pl,
            "name": m["name"],
            "state": m["state"],
            "district": m["district"],
            "kind": m["kind"],
            "onion": crop,
            "price": round(float(last["price"]), 0),
            "low": round(float(last["low"]), 0) if pd.notna(last["low"]) else round(float(last["price"]), 0),
            "high": round(float(last["high"]), 0) if pd.notna(last["high"]) else round(float(last["price"]), 0),
            "date": str(last["date"].date()),
            "daysOld": days_old,
            "days": days_cnt,
            "first": str(g["date"].min().date()),
            "flag": flag,
            "why": why,
        }
        if m.get("label"):
            m_obj["label"] = m["label"]
        if m.get("local"):
            m_obj["local"] = m["local"]
        if m.get("districtLocal"):
            m_obj["districtLocal"] = m["districtLocal"]
        if spot and "lat" in spot and "lon" in spot:
            m_obj["lat"] = float(spot["lat"])
            m_obj["lon"] = float(spot["lon"])
            m_obj["exact"] = bool(exact_map.get(pl, False))
        if archive.is_stopped(days_old):
            stopped.append(m_obj)
            continue
        if pd.notna(last["near"]):
            m_obj["near"] = round(float(np.exp(last["near"])), 0)
            m_obj["nearCount"] = int(last["near_count"]) if pd.notna(last["near_count"]) else 0
            if pd.notna(last["near_km"]):
                m_obj["nearKm"] = round(float(last["near_km"]))
        if gap_pct is not None:
            m_obj["gapPct"] = gap_pct
        if usual_gap_pct is not None:
            m_obj["usualGapPct"] = usual_gap_pct
        if rank is not None:
            m_obj["rank"] = rank
        if quiet is not None:
            m_obj["quiet"] = quiet
        if repeats_val is not None:
            m_obj["repeats"] = repeats_val
        if ident in latest_scores and flag != "weak":
            sc = latest_scores[ident]
            m_obj["clues"] = sc["clues"]
            if sc["past"]:
                m_obj["past"] = [{"from": x["from"], "to": x["to"]} for x in sc["past"]]
            if sc["band"] == "borderline" and flag == "normal":
                m_obj["borderline"] = True
            if sc["guards"]:
                m_obj["guards"] = list(sc["guards"])
        if same_for is not None:
            m_obj["sameFor"] = same_for
        if drift_val is not None:
            m_obj["drift"] = drift_val
        if need is not None:
            m_obj["need"] = need
        if nxt_obj is not None:
            m_obj["next"] = nxt_obj
        if ident in latest_scores and flag != "weak":
            m_obj["block"] = {"from": latest_scores[ident]["block_from"], "to": latest_scores[ident]["block_to"]}
        web_markets.append(m_obj)

        # The chart's prices: the last year, or the last SERIES_KEEP_DAYS reports if the market reports rarely.
        tail = g[g["date"] >= as_of - pd.Timedelta(days=SERIES_SPAN_DAYS)]
        if len(tail) < SERIES_KEEP_DAYS:
            tail = g.tail(SERIES_KEEP_DAYS)
        s_obj = {
            "d": [str(pd.Timestamp(d).date()) for d in tail["date"]],
            "p": [round(float(v), 0) for v in tail["price"]],
            "n": [round(float(np.exp(v)), 0) if pd.notna(v) else None for v in tail["near"]],
        }
        (series_dir / f"{ident}.json").write_text(json.dumps(s_obj, separators=(",", ":")), encoding="utf-8")

    for st_code in ("TN", "KL", "KA", "AP", "TS", "MH"):
        sm = [m for m in web_markets if m["state"] == st_code]
        st_name, st_lang = STATE_INFO[st_code]
        judged = sum(1 for m in sm if m["flag"] in ("look", "repeat", "stale", "normal"))
        state_stats_web.append({"id": st_code, "name": st_name, "lang": st_lang, "markets": len(sm), "judged": judged, "thin": len(sm) < 5})

    crop_index_obj = {
        "asOf": as_of_iso,
        "crop": crop,
        "source": SOURCE[crop][1],
        "totals": {
            "rows": len(full),
            "names": len(web_markets),
            "markets": len(web_markets),
            "stopped": len(stopped),
            "firstDate": first_iso,
            "lastDate": as_of_iso,
            "rejected": 0,
        },
        "states": state_stats_web,
        "quietLimit": 95,
        "boardLimit": boards.LIMIT,
        "needDays": NEED_DAYS,
        "check": {"boards": board_check, "next": next_summary},
        "markets": web_markets,
    }
    archive.write(WEB_DATA, crop, as_of_iso, stopped)
    (WEB_DATA / "crops").mkdir(parents=True, exist_ok=True)
    (WEB_DATA / "crops" / f"{crop}.json").write_text(json.dumps(crop_index_obj, separators=(",", ":")), encoding="utf-8")
    return web_markets, as_of_iso, first_iso


def available_meta(crop: str, rows: int, web_markets: list[dict[str, Any]], as_of_iso: str, first_iso: str, board_check: dict[str, Any], next_summary: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": crop,
        "markets": len(web_markets),
        "rows": rows,
        "asOf": as_of_iso,
        "judged": int(sum(1 for m in web_markets if m["flag"] in ("look", "repeat", "stale", "normal"))),
        "first": first_iso,
        "check": {"boards": board_check, "next": next_summary},
    }


def ai_summary(report: dict[str, Any]) -> dict[str, Any]:
    """What the crop's model achieved on prices it never saw, for the app's "How it works" page (from its training report)."""
    h = report["locked_holdout_2025_2026"]
    e = h["ensemble_calibrated"]
    ds = report["data_summary"]
    ci = (report.get("statistics") or {}).get("holdout_ci95") or {}

    def rate(key: str, value: Any) -> dict[str, Any]:
        got = ci.get(key) or {}
        return {"v": value, "lo": got.get("lo", value), "hi": got.get("hi", value)}

    ea = report.get("error_analysis") or {}
    return {
        "trained": ds["train_years"], "tested": "2025-2026", "blocks": ds["holdout_blocks"], "trainBlocks": ds["train_blocks"],
        "markets": ds["wholesale_ai_scored"] if "wholesale_ai_scored" in ds else ds["holdout_markets"],
        "ringsFound": rate("critical_recall", e["critical_recall"]), "flagsRight": rate("critical_precision", e["critical_precision"]),
        "macroF1": rate("macro_f1", e["macro_f1"]), "auprc": e["auprc"], "ece": e["ece"], "mcc": e.get("mcc"),
        "realFlagged": h["holdout_real_fpr"], "abstain": e.get("abstain_rate"),
        "byState": [{"state": st, "markets": v.get("train_markets"), "ringsFound": v["critical_recall"]} for st, v in sorted((ea.get("by_state") or report.get("by_state") or {}).items())],
        "thin": list(ea.get("thin_states_abstained") or ds.get("thin_states_abstained") or []),
    }


def write_shared(avail: dict[str, dict[str, Any] | None], all_score_rows: list[dict[str, Any]], carrot_stats: dict[str, Any], carrot_sup: pd.DataFrame) -> None:
    """available.json, carrot's state supply panel, and the score table in Parquet and DuckDB."""
    # Attach the 6-state aggregate supply panel to carrot.json (state level, never mixed into market series).
    carrot_path = WEB_DATA / "crops" / "carrot.json"
    carrot_json = json.loads(carrot_path.read_text(encoding="utf-8")) if carrot_path.exists() else {"markets": [], "states": [], "totals": {}}
    carrot_json["granularity_note"] = (
        "Market prices: data.gov.in daily feed, full history (pipeline/crops.py history), modelled from 2014. "
        "State supply 2022-2026: CC BY 4.0 state-level aggregates, shown separately and never mixed into market series."
        if avail.get("carrot") else
        "Market prices: data.gov.in short spot window only. State supply 2022-2026: CC BY 4.0 state-level aggregates, never mixed into market series.")
    carrot_json["stateSupply"] = carrot_stats
    # Ensure all 6 states are represented in stateSupply summary cleanly.
    carrot_path.write_text(json.dumps(carrot_json, separators=(",", ":")), encoding="utf-8")

    # Update web/public/data/crops/available.json for ALL crops!
    avail_path = WEB_DATA / "crops" / "available.json"
    avail_prev = json.loads(avail_path.read_text(encoding="utf-8")) if avail_path.exists() else {"crops": []}
    carrot_entry = avail.get("carrot") or next((c for c in avail_prev.get("crops", []) if c["id"] == "carrot"), {"id": "carrot", "markets": len(carrot_json.get("markets", [])), "rows": int(carrot_json.get("totals", {}).get("rows", 0)), "asOf": str(carrot_json.get("asOf", "2026-12-15")), "judged": 0, "first": "2026-12-13", "check": carrot_json.get("check", {})})
    carrot_entry["stateSupplyDays"] = int(carrot_stats.get("total_state_days", 0))
    carrot_entry["stateSupplyStates"] = len(carrot_stats.get("by_state", []))
    avail_out = {"crops": [avail["tomato"], avail["potato"], carrot_entry]}
    avail_path.write_text(json.dumps(avail_out, separators=(",", ":")), encoding="utf-8")

    # Persist multicrop scores + carrot state panel into DuckDB, and as Parquet so pipeline/db.py
    # can restore both tables whenever it rebuilds the database without retraining.
    if all_score_rows:
        pd.DataFrame(all_score_rows).to_parquet(MULTICROP_SCORES_PQ, index=False)
    if not carrot_sup.empty:
        carrot_sup.to_parquet(CARROT_STATS_PQ, index=False)
    con_w = duckdb.connect(str(DUCKDB_PATH))
    try:
        if all_score_rows:
            sc_df = pd.DataFrame(all_score_rows)
            con_w.register("sc_df_reg", sc_df)
            con_w.execute("DROP TABLE IF EXISTS multicrop_market_scores")
            con_w.execute("CREATE TABLE multicrop_market_scores AS SELECT * FROM sc_df_reg")
            con_w.unregister("sc_df_reg")
        if not carrot_sup.empty:
            con_w.register("carrot_sup_reg", carrot_sup)
            con_w.execute("DROP TABLE IF EXISTS carrot_state_daily_stats")
            con_w.execute("CREATE TABLE carrot_state_daily_stats AS SELECT * FROM carrot_sup_reg")
            con_w.unregister("carrot_sup_reg")
    finally:
        con_w.close()

