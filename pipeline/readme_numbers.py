"""Write docs/VALIDATION.md and put the measured numbers into README.md, both from the result files.

    python pipeline/readme_numbers.py            # update both
    python pipeline/readme_numbers.py --check    # change nothing, fail when a number is out of date

The words of the README are written by hand. Each rule in readme_rules() finds one number by the words around it, so a sentence
that is rewritten without its rule fails loudly instead of keeping an old number.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from datetime import date
from typing import Any

from config import DOCS_DIR, MODEL_DIR, REPORTS_DIR, ROOT
from model_card import CROPS, STATES, TARGETS, headline, reports, table

README = ROOT / "README.md"
PAGE = DOCS_DIR / "VALIDATION.md"
PUBLIC = ROOT / "web" / "public" / "data"
Facts = dict[str, Any]


def read(path: Any) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def pct(x: float) -> str:
    """Halves round up, as in the app."""
    return f"{int(x * 100 + 0.5 + 1e-9)}%"


def ranged(r: dict[str, float]) -> str:
    return f"{pct(r['v'])} ({pct(r['lo'])[:-1]}-{pct(r['hi'])[:-1]})"


def day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%B %Y}"


def facts() -> Facts:
    r = reports()
    crops = {"onion": read(PUBLIC / "index.json"), **{c: read(PUBLIC / "crops" / f"{c}.json") for c in CROPS[1:]}}
    cells = {(x["crop"], x["state"]): x for x in read(PUBLIC / "coverage.json")["cells"]}
    goals = [(name, c, goal, headline(r[c])[key], up) for name, key, by_crop, up in TARGETS for c, goal in by_crop.items() if goal is not None]
    over = [(c, st, x["v"]) for c in CROPS for st, x in r[c]["real_world"]["holdout_real_fpr_by_state_ci"].items() if x["v"] > 0.06]
    return {
        "r": r, "v": read(PUBLIC / "validation.json"), "crops": crops, "cells": cells, "goals": goals, "over": over,
        "live": {c: sum(x["live"] for (k, _), x in cells.items() if k == c) for c in CROPS},
        "judged": {c: sum(x["judged"] for (k, _), x in cells.items() if k == c) for c in CROPS},
        "feed": {"onion": sum(s["rows"] for s in read(REPORTS_DIR / "onion_history.json")["states"].values()),
                 **{c: read(REPORTS_DIR / "crop_history.json")[c]["raw_rows"] for c in CROPS[1:]}},
        "bench": read(ROOT / "artifacts" / "benchmarks.json"), "gates": read(ROOT / "artifacts" / "gates.json")["gates"],
        "odd": read(ROOT / "artifacts" / "odd_prices.json"),
        "road": read(ROOT / "artifacts" / "road_factor.json"),
        "inputs": len(read(MODEL_DIR / "onion" / "stack.json")["feat_cols"]),
    }


def met(goal: float, got: float, up: bool) -> bool:
    return got >= goal if up else got <= goal


def page(f: Facts) -> str:
    r, v, o = f["r"], f["v"], f["r"]["onion"]
    ds, names = o["data_summary"], [c.capitalize() for c in CROPS]
    out = ["# How MandiScreen was tested", "",
           "Written by `pipeline/readme_numbers.py` from the result files. No number here is typed by hand. "
           "Every measure for every crop and state is in the [model card](MODEL_CARD.md).", "",
           "## The test", "",
           "Nobody publishes a list of markets with proven rings. So we hid rings in real prices, the way a burglar alarm is tested with a staged break-in. "
           "**We planted these rings ourselves. This shows what MandiScreen can notice. It does not show that any real market is cheating.**", "",
           f"- The onion AI learned from 2014 to 2024 prices: {ds['train_blocks']:,} stretches of 25 reports from {ds['train_markets']} markets.",
           f"- It was tested on 2025 and 2026 prices it had never seen: {ds['holdout_blocks']:,} stretches from {ds['holdout_markets']} markets.",
           "- A planted ring cuts price movement by 70% and shifts the price by 5%. Every planted price is rounded exactly like the real price it replaces.",
           "- Numbers in brackets are 95% ranges, found by resampling whole markets.",
           '- "Found" counts only "Worth a closer look". "Price not updated" is a separate label and is never counted as a find.', "",
           "## Against simpler methods (onion)", ""]
    methods = {m["id"]: m for m in v["methods"]}
    label = {"old": "Old method: only how much a price swings", "rule": "First version: three fixed rules", "ai": "**MandiScreen AI**"}
    out += table(["Method", "Finds a ring that copies the market and pays less", "Finds a ring that holds one price", "Harmless changes wrongly flagged", "Real prices flagged"],
                 [[label[i], *(ranged(methods[i][k]) for k in ("ring1", "ring2", "innocent", "real"))] for i in label])
    pb = o["locked_holdout_2025_2026"]["pattern_breakdown"]
    out += [f"Harmless changes are the same prices sent again (flagged {pct(pb['resent']['ai_flag_rate'])}), a sudden drop ({pct(pb['drop']['ai_flag_rate'])}) "
            f"and a rain shock ({pct(pb['shock']['ai_flag_rate'])}).", "",
            "## All four crops", "", "Each crop has its own AI, trained and tested on its own prices.", ""]
    rows = []
    for c in CROPS:
        e, ci = headline(r[c]), r[c]["statistics"]["holdout_ci95"]
        rows.append([c.capitalize(), f"{r[c]['data_summary']['holdout_blocks']:,}", ranged({"v": e["critical_recall"], **ci["critical_recall"]}),
                     ranged({"v": e["critical_precision"], **ci["critical_precision"]}), pct(e["real_flagged"]), f"{e['macro_f1']:.2f}"])
    out += table(["Crop", "Stretches tested", "Rings found", "Flags that were rings", "Real prices flagged", "Macro-F1"], rows)
    out += ["Potato is the weakest. Cold-stored potato prices move slowly anyway, so a quiet ring looks much like an ordinary month.", "",
            "## Weak, medium and strong rings (onion)", ""]
    out += table(["Price movement cut by", "Copies the market and pays less", "Holds one price"],
                 [[cut, *(ranged(v["strength"][s][k]) for k in ("ring1", "ring2"))] for s, cut in (("weak", "50%"), ("medium", "70%"), ("strong", "90%"))])
    out += ["## A state it never saw (onion)", "", "The AI was trained without one state, then tested on it.", ""]
    out += table(["State", "Stretches tested", "Rings found", "Flags that were rings", "Macro-F1"],
                 [[STATES[x["state"]], f"{x['rows']:,}", pct(x["critical_recall"]), pct(x["critical_precision"]), f"{x['macro_f1']:.2f}"]
                  for x in sorted(o["leave_one_state_out"], key=lambda x: STATES[x["state"]])])
    out += ["Tamil Nadu is not in this table. All its onion markets in the feed are farmers' markets, so they get the board check.", "",
            "## A ring shape it never saw", "", "One shape is left out of training, then looked for. The last three were never used for training at all.", ""]
    shape = {"ring1": "Copies the market and pays less", "ring2": "Holds one price", "ring3": "Sets a ceiling", "ring4": "Follows the market slowly",
             "ring5": "Buyers take turns to lead", "ring6": "Copies the neighbours days late", "ring7": "Moves only in fixed steps"}
    def left(c, k):
        return (r[c]["leave_one_ring_type_out"].get(k) or r[c]["unseen_pattern_suite"].get(k))["deployed_recall"]
    out += table(["Shape", *names], [[shape[k], *(pct(left(c, k)) for c in CROPS)] for k in shape])
    out += ["The first row is the biggest weakness: when the AI is not shown a ring that copies the market, it misses most of them. "
            "Copying days late is no longer a blind test, because its miss led us to add an input for it. "
            "A rule that would find more of the copying rings flagged too many real prices in some states, so it is switched off ([model card](MODEL_CARD.md)).", "",
            "## Real prices, with nothing planted", "",
            "How often the AI flags real onion prices, 2014 to 2026, in ordinary times and when there was an innocent reason to look odd:", ""]
    shock = {"ordinary": "Nothing special", "supply_glut_arrivals_z_gt_2": "Far more onions than usual", "supply_shortfall_arrivals_z_lt_-2": "Far fewer onions than usual", "heavy_rain_14d_gt_150mm": "Heavy rain"}
    out += table(["What was happening", "Stretches", "Flagged"], [[shock[k], f"{x['blocks']:,}", ranged(x)] for k in shock for x in [o["real_world"]["flag_rate_in_shocks"][k]]])
    worst = max(f["over"], key=lambda x: x[2])
    out += [f"The aim was under 6% in every state and crop. It was missed in {len(f['over'])} of them, most of all {worst[0]} in {STATES[worst[1]]} ({pct(worst[2])}).", "",
            "## Kurnool, 2021", ""]
    case = v["case"]
    block = next(x for x in o["kurnool_2021_real_world_test"]["around_2021_08_11"] if x["from"] == case["block"]["from"])
    out += [f"On 11 August 2021 the secretary of Kurnool's market yard told [Deccan Chronicle]({case['claim']['url']}) that traders usually collude to keep onion prices low. "
            "We retrained the AI without any Andhra Pradesh market and asked it about Kurnool. "
            f"It did **not** flag Kurnool: the stretch covering that date scored {round(case['block']['score'])} of 100 on the quiet meter, and a flag needs {v['limit']} (calibrated chance {block['prob']:.2f}). "
            'Each market is compared with its own past, so a long-standing habit leaves little mark. That is why a flag means "ask first", and no flag does not mean "all clear".', "",
            "## Farmers' market boards", ""]
    b, low, high, cc = v["boards"], v["next"]["low"], v["next"]["high"], v["crossCheck"]
    out += ["A board counts as out of date when its price stood still for 4 reports or more while nearby boards moved 8% or more and left it behind. "
            f"In {b['episodes']:,} past cases, its next change went the way the others had gone {ranged(b['right'])} of the time. For ordinary changes it is {pct(b['ordinary'])}.", "",
            "## Sell today or wait", "",
            f"After an unusually low onion price, the price was higher 3 to 10 days later in {pct(low['better'] / low['n'])} of {low['n']:,} cases, against {pct(low['ordinary'])} on ordinary days. "
            f"After an unusually high one, it was lower in {pct(high['better'] / high['n'])} of {high['n']:,} cases, against {pct(high['ordinary'])}. This is the past, not a forecast.", "",
            "## Are the prices right?", "",
            f"We compared {cc['compared']:,} onion prices with a second official source, the state market boards. {cc['same']:.1%} were the same.", ""]
    out += table(["State", "Compared", "Same"], [[STATES[s], f"{x['compared']:,}", f"{x['same']:.1%}"] for s, x in cc["byState"].items()])
    out += ["## What testing taught us", "",
            "- **Our first test was too kind to us.** The planted prices were rounder than real ones, so they gave themselves away. Now they are rounded like the price they replace.",
            "- **Names change.** `Yeola`, `Yeola APMC` and `APMC Yeola ` are one market. Joining raw names cuts histories into pieces.",
            "- **Villages share names.** A map search put Sattur 420 km from where it is. Tamil Nadu positions now come from the [state's register](https://agrimark.tn.gov.in), checked against Wikipedia and GeoNames.",
            "- **Small onions are a different product.** In Kerala they cost about three times as much as big ones, so they are never mixed.",
            "- **Some \"most common\" prices are calculated.** At Pune the figure is exactly halfway between the lowest and highest price on nearly every day. We show those prices but don't judge them.", "",
            "## Repeat it", "",
            "`python pipeline/train_eval.py` (onion) and `python pipeline/train_multicrop.py` (the others) train and test again, with seed 42. "
            "The same code and data give the same prediction hash, printed in the model card. The settings were chosen on 2014 to 2024 prices only.", ""]
    return "\n".join(out)


def readme_rules(f: Facts) -> list[tuple[str, list[str]]]:
    """(words with one group per number, the numbers). Every pattern must match exactly once."""
    r, v, live, judged = f["r"], f["v"], f["live"], f["judged"]
    o, tot = r["onion"], f["crops"]["onion"]["totals"]
    shown = {c: f["crops"][c]["totals"]["markets"] for c in CROPS}
    m = {x["id"]: x for x in v["methods"]}
    low, b, cc, weak = v["next"]["low"], v["boards"], v["crossCheck"], v["strength"]["weak"]
    kinds = Counter(k for k, _ in {(x["kind"], x["place"]) for x in f["crops"]["onion"]["markets"]})
    good = sum(met(goal, got, up) for _, _, goal, got, up in f["goals"])
    left, unseen = o["leave_one_ring_type_out"], o["unseen_pattern_suite"]
    others = [day(f["crops"][c]["asOf"]) for c in CROPS[1:]]
    states = [x["critical_recall"] for x in o["leave_one_state_out"]]
    rules = [
        (r"any of (\d+) onion, (\d+) tomato, (\d+) potato or (\d+) carrot markets", [str(shown[c]) for c in CROPS]),
        (r"Pictures show prices up to (\d+ \w+ \d+) \(onion\) and (\d+ \w+ \d+) \(the others\)", [day(f["crops"]["onion"]["asOf"]), max(others, key=others.count)]),
        (r"holds ([\d,]+) onion, ([\d,]+) tomato, ([\d,]+) potato and ([\d,]+) carrot reports", [f"{f['feed'][c]:,}" for c in CROPS]),
        (r"([\d,]+) spellings became ([\d,]+) onion markets", [f"{tot['names']:,}", f"{tot['markets'] + tot['stopped']:,}"]),
        (r"([\d,]+) impossible rows were removed", [f"{tot['rejected']:,}"]),
        (r"On ([\d,]+) past reports such a price fell by a fifth or more at the next report in (\d+%) of cases, against (\d+%) for ordinary prices",
         [f"{f['odd']['all']:,}", pct(f["odd"]["odd"]["fell"]), pct(f["odd"]["ordinary"]["fell"])]),
        (r"On ([\d,]+) pairs of our markets the road was ([\d.]+) times as long", [f"{f['road']['pairs']:,}", f"{f['road']['median']:.2f}"]),
        (r"in Kerala the road was ([\d.]+) times as long", [f"{f['road']['byState']['KL']:.2f}"]),
        (r"reads (\d+) measurements", [str(f["inputs"])]),
        (r"wholesale markets \((\d+) for onion\)", [str(kinds["wholesale"])]),
        (r"farmers' markets \((\d+) for onion\)", [str(kinds["farmers"])]),
        (r"it finds \*\*(\d+%)\*\* of rings that copy the market and \*\*(\d+%)\*\* of rings that hold one price", [pct(m["ai"]["ring1"]["v"]), pct(m["ai"]["ring2"]["v"])]),
        (r"The old way of checking price swings finds (\d+%) and (\d+%)", [pct(m["old"]["ring1"]["v"]), pct(m["old"]["ring2"]["v"])]),
        (r"We compared ([\d,]+) prices with the state market boards: \*\*([\d.]+%)\*\*", [f"{cc['compared']:,}", f"{cc['same']:.1%}"]),
        (r"higher 3 to 10 days later in \*\*(\d+%)\*\* of ([\d,]+) cases, against (\d+%) on ordinary days", [pct(low["better"] / low["n"]), f"{low['n']:,}", pct(low["ordinary"])]),
        (r"In ([\d,]+) past cases an old board's next change went the way its neighbours had gone \*\*(\d+%)\*\* of the time, against (\d+%)", [f"{b['episodes']:,}", pct(b["right"]["v"]), pct(b["ordinary"])]),
        (r"still finds (\d+%) to (\d+%) of the rings in a state it never saw", [pct(min(states)), pct(max(states))]),
        (r"finds only (\d+%) of rings that copy the market when", [pct(left["ring1"]["deployed_recall"])]),
        (r"finds (\d+%) of those that copy the market and (\d+%) of those that hold a price", [pct(weak["ring1"]["v"]), pct(weak["ring2"]["v"])]),
        (r"(\d+) of (\d+) accuracy targets", [str(good), str(len(f["goals"]))]),
        (r"found when left out of training: (\d+%), the target was 40%", [pct(min(x["deployed_recall"] for x in left.values()))]),
        (r"new shapes of ring: (\d+%) and (\d+%) found", [pct(unseen["ring5"]["deployed_recall"]), pct(unseen["ring7"]["deployed_recall"])]),
        (r"missed in (\d+) of the (\d+) places tested", [str(len(f["over"])), str(sum(len(r[c]["real_world"]["holdout_real_fpr_by_state_ci"]) for c in CROPS))]),
        (r"same price sent again is now flagged (\d+%) of the time", [pct(o["locked_holdout_2025_2026"]["pattern_breakdown"]["resent"]["ai_flag_rate"])]),
        (r"(\d+) of 6 release gates passed", [str(sum(g["result"] == "PASS" for g in f["gates"]))]),
        (r"95 of 100 price checks took (\d+) ms or less, with 10 people at once", [f"{f['bench']['screen_p95_ms']:.0f}"]),
        (r"With 50 people at once it is (\d+) ms", [f"{f['bench']['routes']['screen']['50']['p95_ms']:.0f}"]),
        (r"takes ([\d.]+) ms", [f"{o['system_benchmarks']['python_inference_ms_per_item']:.2f}"]),
        (r"(\d+) of (\d+) onion price series are too short", [str(live["onion"] - judged["onion"]), str(live["onion"])]),
        (r"\| \*\*All\*\* \| \*\*(\d+ / \d+)\*\* \| \*\*(\d+ / \d+)\*\* \| \*\*(\d+ / \d+)\*\* \| \*\*(\d+ / \d+)\*\* \|", [f"{live[c]} / {judged[c]}" for c in CROPS]),
    ]
    for c in CROPS:
        e = headline(r[c])
        rules.append((rf"\| {c.capitalize()} \| ([\d,]+) \| (\d+%) \| (\d+%) \| (\d+%) \| ([\d.]+) \|",
                      [f"{r[c]['data_summary']['holdout_blocks']:,}", pct(e["critical_recall"]), pct(e["critical_precision"]), pct(e["real_flagged"]), f"{e['macro_f1']:.2f}"]))
    for st, name in STATES.items():
        rules.append((rf"\| {name} \| (\d+ / \d+) \| (\d+ / \d+) \| (\d+ / \d+) \| (\d+ / \d+) \|", [f"{f['cells'][c, st]['live']} / {f['cells'][c, st]['judged']}" for c in CROPS]))
    return rules


def fill(text: str, f: Facts) -> str:
    for pattern, values in readme_rules(f):
        found = list(re.finditer(pattern, text))
        if len(found) != 1 or len(found[0].groups()) != len(values):
            raise ValueError(f"README.md: expected these words once, found {len(found)}: {pattern}")
        for i in range(len(values), 0, -1):
            text = text[:found[0].start(i)] + values[i - 1] + text[found[0].end(i):]
    return text


def main() -> int:
    f, stale = facts(), []
    for path, new in ((PAGE, page(f)), (README, fill(README.read_text(encoding="utf-8"), f))):
        if not path.exists() or path.read_text(encoding="utf-8") != new:
            stale.append(path.name)
            if "--check" not in sys.argv:
                path.write_text(new, encoding="utf-8", newline="\n")
    print(("out of date: " if "--check" in sys.argv else "updated: ") + ", ".join(stale) if stale else "README.md and docs/VALIDATION.md match the result files")
    return 1 if stale and "--check" in sys.argv else 0


if __name__ == "__main__":
    raise SystemExit(main())
