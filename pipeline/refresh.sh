#!/bin/bash
# Rebuild everything from the downloaded prices, test it, and publish. Stops at the first problem, so a bad build never goes live.
# Usage: bash pipeline/refresh.sh [preview]      The AI itself is retrained separately, with pipeline/model.py.
set -eo pipefail
cd "$(dirname "$0")/.."
export PYTHONUTF8=1 WRANGLER_HIDE_BANNER=true
PY=./.venv/Scripts/python.exe
$PY pipeline/pack.py
$PY pipeline/clean.py > /dev/null
$PY pipeline/places.py > /dev/null
$PY pipeline/rain.py > /dev/null
$PY pipeline/arrivals.py > /dev/null
$PY pipeline/boards.py > /dev/null
$PY pipeline/score.py > score.log; head -12 score.log
$PY -m unittest discover tests 2>&1 | tail -1
node --test tests/names.test.mjs > /dev/null
$PY - <<'CHECK'
import json
i = json.load(open("web/public/data/index.json", encoding="utf-8"))
assert len(i["states"]) == 6 and all(s["markets"] > 0 for s in i["states"]), "a state is missing"
tn = next(s for s in i["states"] if s["id"] == "TN")
assert tn["markets"] > 150 and tn["judged"] > 50, "Tamil Nadu is incomplete"
assert all(m["price"] > 0 and m["flag"] for m in i["markets"])
print("checks passed:", {s["id"]: (s["markets"], s["judged"]) for s in i["states"]})
CHECK
(cd web && npm run build 2>&1 | grep -E "error|built" && npx wrangler@latest pages deploy dist --project-name mandiscreen --branch "${1:-main}" --commit-dirty=true 2>&1 | grep -E "Success|complete|ERROR")
echo "PUBLISHED $(date +%H:%M)"
