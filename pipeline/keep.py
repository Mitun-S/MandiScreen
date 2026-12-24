"""Carry the growing data from one daily refresh to the next, outside git.

The refresh runs on a fresh GitHub machine each day. What it adds (new prices, rain, arrivals, positions of new markets) is
kept in the files of one GitHub Release, "data-latest", so the repository does not grow by a commit a day. The copies in
git are the base and the fallback.

    python pipeline/keep.py mode kept/          # print full or light: may the kept pages be published with today's code?
    python pipeline/keep.py load kept/          # put the kept days on top of the data in git
    python pipeline/keep.py check kept/         # compare the new pages with the last published ones; fails on a bad day
    python pipeline/keep.py save kept/          # write data.tar.gz, pages.tar.gz and refresh.json, add a line to refreshes.jsonl

load never replaces the data in git: it adds only days from shortly before git's newest day onwards, so a correction
committed later is not undone by an old release file.
"""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
PAGES = "web/public/data"
ONION, RAIN, PLACES, ARRIVALS = "data/raw/onion.csv.gz", "data/clean/rain.json", "data/clean/places.json", "data/arrivals/arrivals.csv"
PANELS = [f"data/parquet/feed_panel_{c}.parquet" for c in ("tomato", "potato", "carrot")]
DATA = [ONION, *PANELS, RAIN, PLACES, ARRIVALS]
OVERLAP = dt.timedelta(days=15)  # prices sent late for days git already had
CROPS = {"onion": "index.json", "tomato": "crops/tomato.json", "potato": "crops/potato.json", "carrot": "crops/carrot.json"}
OLDEST_HOURS = 26                # after a failed evening, the next run tries the whole refresh again
MOST_RUNS = 1000                 # lines kept in refreshes.jsonl, almost three years
MOST_LOST = 0.15                 # a crop may not lose more than this share of its live markets in one refresh


def trees() -> dict[str, str]:
    """What the pages depend on, as git sees it. When it changes, the kept pages are out of step with the code."""
    return {d: subprocess.run(["git", "rev-parse", f"HEAD:{d}"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip() for d in ("pipeline", "data")}


def mode(kept: Path, now: dt.datetime | None = None) -> str:
    info = kept / "refresh.json"
    if not info.exists() or not (kept / "pages.tar.gz").exists():
        return "full"
    last = json.loads(info.read_text(encoding="utf-8"))
    age = (now or dt.datetime.now(dt.UTC)) - dt.datetime.fromisoformat(last["made"])
    return "light" if last["built_from"] == trees() and age < dt.timedelta(hours=OLDEST_HOURS) else "full"


def newer_rows(base: pd.DataFrame, kept: pd.DataFrame, days_base: pd.Series, days_kept: pd.Series) -> pd.DataFrame:
    return kept[days_kept > days_base.max() - OVERLAP]


def load(kept: Path, root: Path = ROOT) -> dict[str, Any]:
    if not (kept / "data.tar.gz").exists():
        return {"kept": "nothing yet, using the data in git"}
    import arrivals
    import pandas as pd
    from ingest_kaggle_verified import replace_days

    did: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(kept / "data.tar.gz") as tar:
            tar.extractall(tmp, filter="data")
        old = Path(tmp)
        day = lambda f: pd.to_datetime(f["Arrival_Date"], format="%d/%m/%Y")  # noqa: E731
        base, more = (pd.read_csv(p / ONION, dtype=str, keep_default_na=False) for p in (root, old))
        more = newer_rows(base, more, day(base), day(more))
        both = pd.concat([base, more], ignore_index=True).drop_duplicates()
        both.to_csv(root / ONION, index=False, compression={"method": "gzip", "mtime": 0})
        did["onion"] = len(both) - len(base)
        for panel in PANELS:
            base, more = pd.read_parquet(root / panel), pd.read_parquet(old / panel)
            more = newer_rows(base, more, base["date"], more["date"])
            both = replace_days(base, more)
            both.to_parquet(root / panel, index=False, compression="zstd")
            did[Path(panel).stem.removeprefix("feed_panel_")] = len(both) - len(base)
        rain, seen = (json.loads((p / RAIN).read_text(encoding="utf-8")) for p in (root, old))
        (root / RAIN).write_text(json.dumps({s: dict(sorted({**seen.get(s, {}), **rain.get(s, {})}.items())) for s in {**seen, **rain}}), encoding="utf-8")
        places, found = (json.loads((p / PLACES).read_text(encoding="utf-8")) for p in (root, old))
        (root / PLACES).write_text(json.dumps({**found, **places}, indent=1), encoding="utf-8")
        a, b = (pd.read_csv(p / ARRIVALS, parse_dates=["date"]) for p in (old, root))
        arrivals.keep_old_days(a, b).to_csv(root / ARRIVALS, index=False)
    return did


def summary(read: Any) -> dict[str, dict[str, Any]]:
    out = {}
    for crop, name in CROPS.items():
        page = json.loads(read(name))
        out[crop] = {"asOf": page["asOf"], "live": len(page["markets"]), "judged": sum(m["flag"] != "weak" for m in page["markets"])}
    return out


def new_pages() -> dict[str, dict[str, Any]]:
    return summary(lambda name: (ROOT / PAGES / name).read_text(encoding="utf-8"))


def problems(before: dict[str, dict[str, Any]], after: dict[str, dict[str, Any]], today: str) -> list[str]:
    """Reasons not to publish. A refresh may never go back in time, promise the future, or lose markets by the dozen."""
    bad = []
    for crop, new in after.items():
        old = before.get(crop)
        if new["asOf"] > today:
            bad.append(f"{crop}: prices from the future ({new['asOf']})")
        if old and new["asOf"] < old["asOf"]:
            bad.append(f"{crop}: went back from {old['asOf']} to {new['asOf']}")
        for what in ("live", "judged"):
            if old and new[what] < old[what] * (1 - MOST_LOST):
                bad.append(f"{crop}: {what} markets fell from {old[what]} to {new[what]}")
    return bad


def note(kept: Path, info: dict[str, Any]) -> None:
    """One line per refresh in refreshes.jsonl: the run list of the daily job (pipeline/runs.py keeps the one for training)."""
    file = kept / "refreshes.jsonl"
    old = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
    line = {"made": info["made"], "git": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False).stdout.strip(), "crops": info["crops"]}
    file.write_text("\n".join([*old[-(MOST_RUNS - 1):], json.dumps(line, separators=(",", ":"))]) + "\n", encoding="utf-8", newline="\n")


def save(kept: Path) -> dict[str, Any]:
    kept.mkdir(parents=True, exist_ok=True)
    with tarfile.open(kept / "data.tar.gz", "w:gz") as tar:
        for name in DATA:
            tar.add(ROOT / name, arcname=name)
    with tarfile.open(kept / "pages.tar.gz", "w:gz") as tar:
        tar.add(ROOT / PAGES, arcname=PAGES, filter=lambda f: None if f.name.endswith("/today.json") else f)
    last = ROOT / "artifacts" / "last_ingest.json"
    info = {"made": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "built_from": trees(), "crops": new_pages(),
            "fetched": json.loads(last.read_text(encoding="utf-8")) if last.exists() else None}
    (kept / "refresh.json").write_text(json.dumps(info, indent=1), encoding="utf-8", newline="\n")
    note(kept, info)
    return info


def main() -> int:
    what, kept = sys.argv[1], Path(sys.argv[2])
    if what == "mode":
        print(mode(kept))
    elif what == "load":
        print("rows added to the data in git:", load(kept))
    elif what == "check":
        info = kept / "refresh.json"
        before = json.loads(info.read_text(encoding="utf-8"))["crops"] if info.exists() else {}
        after = new_pages()
        for crop, new in after.items():
            print(f"{crop}: {before.get(crop)} -> {new}")
        bad = problems(before, after, str(dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date()))
        for b in bad:
            print(f"::error::not published. {b}")
        return 1 if bad else 0
    elif what == "save":
        print(json.dumps(save(kept)["crops"]))
    else:
        raise SystemExit(__doc__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
