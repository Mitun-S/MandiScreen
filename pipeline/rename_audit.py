"""Find markets that the government feed renamed, so one market is not split into a dead page and a short one.

    python pipeline/rename_audit.py          # print candidates and write artifacts/reports/rename_audit.json

For every place that stopped reporting, this looks for a place in the same state that carried on, and collects evidence:
  name       how alike the two names sound once spelling habits are removed (th/t, ee/i, doubled letters)
  district   whether the feed files both under the same district
  handover   days from the old name's last report to the new name's first (negative: both were used for a while)
  same       on days when both names reported the same crop, the share of prices that agree within 1%

Nothing is joined automatically. A pair counts only once it is written into names.SAME_PLACE (or refused, with a reason, in
DIFFERENT below); tests/test_coverage.py fails while a strong candidate is undecided.
"""
from __future__ import annotations

import difflib
import json
import re
import sys
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import names as N  # noqa: E402
from config import PARQUET_DIR  # noqa: E402

OUT = ROOT / "artifacts" / "reports" / "rename_audit.json"
STOPPED = 30          # days without a report before a name counts as stopped
MIN_OVERLAP = 5       # shared crop-days needed before "same" means anything
# Pairs that look alike and are not the same market.
DIFFERENT: dict[tuple[str, str], str] = {
    ("ap-bapulapadu", "ap-jaggayyapeta"): "two towns of Krishna district; in 2003-04 its Rythu Bazars posted one common price",
    ("ap-lawyer-pet-sai-tmpl", "ap-kothapatnam-b-stand"): "two Rythu Bazars of Ongole that posted one common price in 2003-04",
    ("tn-mannargudi-i", "tn-mannargudi-ii"): "two yards of one town; the feed lists both every day, at the same official price",
    ("ap-eluru", "ap-eluru-ii"): "only 79% of shared prices agree: two yards",
    ("ka-koppa", "ka-koppal"): "towns 250 km apart, in different districts",
    ("kl-kunnamangalam-vfpck", "kl-kannamangalam-vfpck"): "two villages",
    ("mh-nandurbar", "mh-nandura"): "different districts; no shared price agrees",
    ("mh-shirur", "mh-shirpur"): "Pune and Dhule districts; no shared price agrees",
    ("tn-sathur", "tn-athur"): "Sattur is in Virudhunagar, Attur in Salem",
    ("ts-sardarnagar", "ts-saroornagar"): "Sardarnagar is a wholesale yard, Saroornagar a Rythu Bazar",
    ("ts-sardarnagar", "ts-shadnagar"): "two yards of Ranga Reddy district that reported in the same years",
}


def sound(place: str) -> str:
    """A rough spelling-free form: 'Kanchipuram' and 'Kancheepuram' become equal."""
    text = re.sub(r"[^a-z]", "", place.split("-", 1)[1])
    for a, b in (("th", "t"), ("dh", "d"), ("bh", "b"), ("ee", "i"), ("oo", "u"), ("aa", "a"), ("ck", "k"), ("v", "w"), ("y", "i")):
        text = text.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", text)


def load() -> pd.DataFrame:
    """Every market-day we hold, all crops, with today's join rules applied."""
    cols = ["crop", "state", "place", "district", "date", "price"]
    frames = [pd.read_parquet(PARQUET_DIR / f"{t}.parquet", columns=cols) for t in ("feed_panel_tomato", "feed_panel_potato", "feed_panel_carrot", "market_panel_2023_2026")]
    onion = ROOT / "data" / "raw" / "onion_feed_history.parquet"  # the whole onion download (pipeline/onion_history.py)
    if onion.exists():
        o = pd.read_parquet(onion, columns=["State", "Market", "District", "date", "Modal_Price"])
        o["state"] = o["State"].map(N.STATES)
        pairs = o[["state", "Market"]].drop_duplicates()
        key = {(s, m): f"{s.lower()}-{N.market_key(m, s)}" for s, m in zip(pairs["state"], pairs["Market"])}
        o["place"] = [key[k] for k in zip(o["state"], o["Market"])]
        frames.append(o.rename(columns={"District": "district", "Modal_Price": "price"}).assign(crop="onion")[cols])
    df = pd.concat(frames, ignore_index=True)
    df["place"] = N.rejoin(df["place"])
    df["date"] = pd.to_datetime(df["date"])
    return df.groupby(["crop", "state", "place", "date"], as_index=False).agg(price=("price", "median"), district=("district", "last"))


def candidates(df: pd.DataFrame) -> list[dict[str, Any]]:
    span = df.groupby(["state", "place"]).agg(first=("date", "min"), last=("date", "max"), days=("date", "nunique"), district=("district", "last")).reset_index()
    by_place = {p: g.set_index(["crop", "date"])["price"] for p, g in df.groupby("place")}
    newest = df.groupby("state")["date"].max()
    out = []
    for st, g in span.groupby("state"):
        rows = g.to_dict("records")
        for a in rows:
            if (newest[st] - a["last"]).days <= STOPPED:
                continue
            for b in rows:
                if b["place"] == a["place"] or (b["last"] - a["last"]).days < STOPPED:
                    continue
                alike = difflib.SequenceMatcher(None, sound(a["place"]), sound(b["place"])).ratio()
                handover = (b["first"] - a["last"]).days
                near = -75 <= handover <= 45
                district = a["district"].lower() == b["district"].lower()
                if not (alike >= 0.8 or (alike >= 0.6 and near) or (near and district)):
                    continue
                both = pd.concat([by_place[a["place"]], by_place[b["place"]]], axis=1, join="inner").set_axis(["a", "b"], axis=1)
                same = float(((both.a / both.b - 1).abs() <= 0.01).mean()) if len(both) else None
                out.append({"old": a["place"], "new": b["place"], "alike": round(alike, 2), "sameDistrict": district, "handover": handover, "overlap": len(both),
                            "same": None if same is None else round(same, 2), "oldDays": int(a["days"]), "newDays": int(b["days"]),
                            "oldLast": str(a["last"].date()), "newFirst": str(b["first"].date()), "newLast": str(b["last"].date()), "district": f"{a['district']} / {b['district']}"})
    return sorted(out, key=lambda c: (c["old"], -c["alike"]))


def strong(c: dict[str, Any]) -> bool:
    """Evidence good enough that leaving the pair undecided would be a mistake."""
    if c["overlap"] >= MIN_OVERLAP:
        return bool(c["same"] >= 0.9 and (c["alike"] >= 0.6 or c["sameDistrict"]))
    return bool(c["alike"] >= 0.85 and c["sameDistrict"] and -75 <= c["handover"] <= 45)


def undecided(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [c for c in found if strong(c) and (c["old"], c["new"]) not in DIFFERENT]


def main() -> None:
    found = candidates(load())
    left = undecided(found)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    joined = {st: dict(sorted(m.items())) for st, m in N.SAME_PLACE.items()}
    OUT.write_text(json.dumps({"joined": joined, "refused": [{"old": a, "new": b, "why": w} for (a, b), w in DIFFERENT.items()], "undecided": left}, indent=1), encoding="utf-8", newline="\n")
    for c in found:
        print("*" if strong(c) else " ", c["old"], "->", c["new"], {k: v for k, v in c.items() if k not in ("old", "new")})
    print(f"{len(found)} candidates, {len(left)} strong ones undecided")


if __name__ == "__main__":
    main()
