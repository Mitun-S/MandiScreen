"""Pack every downloaded page into one small file, data/raw/onion.csv.gz, with exact duplicates removed."""
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
PACKED = ROOT / "data" / "raw" / "onion.csv.gz"
COLUMNS = ["Arrival_Date", "State", "District", "Market", "Variety", "Grade", "Min_Price", "Max_Price", "Modal_Price"]


def main():
    frames = [pd.read_csv(PACKED, dtype=str, keep_default_na=False)] if PACKED.exists() else []
    for path in [*sorted((ROOT / "data" / "pages").glob("*/rows.jsonl")), ROOT / "data" / "pages" / "onion.jsonl", ROOT / "data" / "raw" / "onion.jsonl"]:
        if path.exists():
            with open(path, encoding="utf-8") as f:
                rows = [json.loads(line) for line in f if line.endswith("}\n")]
            rows = [r for r in rows if r.get("Commodity") == "Onion"]
            if rows:
                frames.append(pd.DataFrame(rows)[COLUMNS].astype(str))
    every = pd.concat(frames, ignore_index=True)
    # The same report can arrive twice, once as "1200" and once as "1200.0".
    for c in COLUMNS[-3:]:
        every[c] = pd.to_numeric(every[c], errors="coerce").map(lambda x: "" if pd.isna(x) else f"{x:g}")
    unique = every.drop_duplicates().sort_values(["State", "Market", "Arrival_Date", "Variety", "Grade"], ignore_index=True)
    PACKED.parent.mkdir(parents=True, exist_ok=True)
    unique.to_csv(PACKED, index=False, compression={"method": "gzip", "mtime": 0})
    print(f"{len(every):,} rows read, {len(unique):,} different, {PACKED.stat().st_size / 1e6:.1f} MB")
    print(unique.State.value_counts().to_dict())


if __name__ == "__main__":
    main()
