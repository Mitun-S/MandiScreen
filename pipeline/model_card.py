"""Write docs/MODEL_CARD.md from the result files, so no number in it is typed by hand.

    python pipeline/model_card.py

Also keeps artifacts/reports/evaluation_versions.json: one entry each time the 2025-2026 test prices were scored, never overwritten
by a later version, so nobody has to take our word for how often we looked.
"""
from __future__ import annotations

import json
from typing import Any

import runs
from config import DOCS_DIR, MODEL_DIR, REPORTS_DIR, ROOT

VERSIONS = REPORTS_DIR / "evaluation_versions.json"
CROPS = ("onion", "tomato", "potato", "carrot")
STATES = {"AP": "Andhra Pradesh", "KA": "Karnataka", "KL": "Kerala", "MH": "Maharashtra", "TN": "Tamil Nadu", "TS": "Telangana"}
# (name, field, target per crop, True when higher is better). Targets are the ones set in the engineering dossier before this version.
TARGETS = (
    ("Macro-F1", "macro_f1", {"onion": 0.85, "tomato": 0.85, "potato": 0.75, "carrot": None}, True),
    ("Rings found (recall)", "critical_recall", {"onion": 0.80}, True),
    ("Flags that were rings (precision)", "critical_precision", {"onion": 0.90}, True),
    ("Balanced accuracy", "balanced_accuracy", {"onion": 0.85}, True),
    ("AUPRC", "auprc", {"onion": 0.95}, True),
    ("MCC", "mcc", {"onion": 0.70}, True),
    ("Calibration error (ECE)", "ece", {"onion": 0.03}, False),
    ("Brier", "brier", {"onion": 0.08}, False),
    ("Not sure (abstain rate)", "abstain_rate", {"onion": 0.15}, False),
    ("Real prices flagged", "real_flagged", {"onion": 0.08}, False),
    ("Worst shape left out of training", "worst_ring_left_out", {"onion": 0.40}, True),
    ("Worst state left out of training (AUPRC)", "worst_state_left_out_auprc", {"onion": 0.88}, True),
)


def reports() -> dict[str, dict[str, Any]]:
    multi = json.loads((MODEL_DIR / "multicrop_eval_report.json").read_text(encoding="utf-8"))["crops"]
    return {"onion": json.loads((ROOT / "eval_report.json").read_text(encoding="utf-8")), **{c: multi[c] for c in CROPS[1:]}}


def headline(r: dict[str, Any]) -> dict[str, Any]:
    h, ds = r["locked_holdout_2025_2026"], r["data_summary"]
    e = h["ensemble_calibrated"]
    return {k: e[k] for k in ("macro_f1", "critical_recall", "critical_precision", "balanced_accuracy", "auprc", "mcc", "ece", "brier", "abstain_rate")} | {
        "real_flagged": h.get("holdout_real_fpr", (r.get("real_world") or {}).get("holdout_real_fpr")),
        "worst_ring_left_out": min(v["deployed_recall"] for v in r["leave_one_ring_type_out"].values()),
        "worst_state_left_out_auprc": min((v["auprc"] for v in r["leave_one_state_out"]), default=None),
        "train_windows": ds["train_blocks"], "test_windows": ds["holdout_blocks"],
        "hash": r.get("prediction_sha256_prefix") or r["deterministic_flags"]["prediction_sha256_prefix"]}


def record(now: dict[str, dict[str, Any]]) -> dict[str, Any]:
    kept = json.loads(VERSIONS.read_text(encoding="utf-8")) if VERSIONS.exists() else {}
    kept[str(now["onion"]["data_summary"]["evaluation_version"])] = {c: headline(r) for c, r in now.items()}
    VERSIONS.write_text(json.dumps(kept, indent=1) + "\n", encoding="utf-8", newline="\n")
    version = str(now["onion"]["data_summary"]["evaluation_version"])
    if not any(r["kind"] == "evaluation" and r["settings"] == {"version": version} and r["results"] == kept[version] for r in runs.read()):
        runs.add("evaluation", kept[version], {"version": version})
    return kept


def pct(v: float | None) -> str:
    return "-" if v is None else f"{100 * v:.1f}%"


def table(head: list[str], rows: list[list[str]]) -> list[str]:
    return ["| " + " | ".join(head) + " |", "|" + "|".join(["---"] + ["---:"] * (len(head) - 1)) + "|", *("| " + " | ".join(r) + " |" for r in rows), ""]


def card(now: dict[str, dict[str, Any]], versions: dict[str, Any], tried: dict[str, Any]) -> str:
    names = [c.capitalize() for c in CROPS]
    ver = str(now["onion"]["data_summary"]["evaluation_version"])
    new, old = versions[ver], versions[str(int(ver) - 1)]
    out = [f"# Model card: MandiScreen price screen, version {ver}", "",
           "Written by `pipeline/model_card.py` from the result files. No number here is typed by hand.", "",
           "## What it is for", "",
           "It reads the wholesale prices a market reports and says whether the last 25 reports look unusual enough for a person to check. "
           "It covers onion, tomato, potato and carrot in Andhra Pradesh, Karnataka, Kerala, Maharashtra, Tamil Nadu and Telangana.", "",
           "**It does not prove a cartel, name a trader or predict a price.** An ordinary cause (one large lot, a closed yard, a copied report) can look the same. "
           "Do not use it alone to act against anyone.", "",
           "## How it was tested", "",
           "No public list of proven rings exists, so planted ones are used: real prices are changed the way a buyers' ring would change them, and the screen has to find them. "
           "The AI learned from 2014-2024 prices. Prices of 2025 and 2026 were kept apart and scored after the settings were chosen. One decision came after that: leaving a rule switched off (see below).", ""]
    out += table(["", *names], [["Windows of 25 reports learned from", *(f"{new[c]['train_windows']:,}" for c in CROPS)], ["Windows tested (2025-2026)", *(f"{new[c]['test_windows']:,}" for c in CROPS)]])
    out += ["## Results on 2025-2026", "", "In brackets: 95% range from resampling whole markets.", ""]
    ci = {c: now[c]["statistics"]["holdout_ci95"] for c in CROPS}
    rows = []
    for name, key, _, _ in TARGETS:
        cells = []
        for c in CROPS:
            v = new[c][key]
            ranged = f" ({ci[c][key]['lo']:.3f}-{ci[c][key]['hi']:.3f})" if key in ci[c] else ""
            cells.append("-" if v is None else f"{v:.3f}{ranged}")
        rows.append([name, *cells])
    out += table(["Measure", *names], rows)
    out += ["## Targets", "", "Set in the engineering dossier before this version. A missed target is printed as missed.", ""]
    rows = []
    for name, key, goals, up in TARGETS:
        for c, goal in goals.items():
            if goal is None:
                continue
            v = new[c][key]
            met = v >= goal if up else v <= goal
            rows.append([f"{name}, {c}", f"{'at least' if up else 'at most'} {goal}", f"{v:.3f}", "met" if met else "**missed**"])
    out += table(["Target", "Goal", "Result", ""], rows)
    out += ["## Shapes it never learned", "",
            "Each planted shape is left out of training once, then looked for. The last three rows are shapes no version was trained on.", ""]
    rows = [[f"{ring} left out", *(pct(now[c]["leave_one_ring_type_out"][ring]["deployed_recall"]) for c in CROPS)] for ring in ("ring1", "ring2", "ring3", "ring4")]
    rows += [[f"{ring}{'' if ring != 'ring6' else ' (it shaped one input, so not a blind test)'}", *(pct(now[c]["unseen_pattern_suite"][ring]["deployed_recall"]) for c in CROPS)] for ring in ("ring5", "ring6", "ring7")]
    out += table(["Shape", *names], rows)
    out += ["ring1 follows nearby markets at a discount, ring2 holds one price, ring3 sets a ceiling, ring4 follows slowly, ring5 rotates the leader, ring6 copies prices late, ring7 moves in steps.", "",
            "## By state", "", "Share of untouched 2025-2026 windows flagged. They should stay quiet; under 6% was the aim.", ""]
    real = {c: now[c]["real_world"]["holdout_real_fpr_by_state_ci"] for c in CROPS}
    out += table(["State", *names], [[full, *(f"{pct(real[c][st]['v'])} of {real[c][st]['windows']:,}" if st in real[c] else "no AI here" for c in CROPS)] for st, full in STATES.items()])
    over = [f"{c} in {STATES[st]} ({pct(v['v'])} of {v['windows']:,})" for c in CROPS for st, v in real[c].items() if v["v"] > 0.06]
    out += [f"Over 6%: {', '.join(over)}." if over else "No state is over 6%.", "", "Macro-F1 in each state:", ""]
    state = {c: now[c].get("by_state") or now[c]["error_analysis"]["by_state"] for c in CROPS}
    out += table(["State", *names], [[full, *(f"{state[c][st]['macro_f1']:.3f}" if st in state[c] else "-" for c in CROPS)] for st, full in STATES.items()])
    thin = {c: now[c]["data_summary"].get("thin_states_abstained") or [] for c in CROPS}
    out += ["Where a state has too few wholesale markets, the app says \"not sure\" instead of using the AI: "
            + "; ".join(f"{c}: {', '.join(STATES[s] for s in v)}" for c, v in thin.items() if v) + ". Tamil Nadu's onion markets are farmers' markets and get the board check.", "",
            "## What changed since the version before", "", f"Earlier versions were scored on these years too; `artifacts/reports/evaluation_versions.json` keeps the results from version 4 on. Version {int(ver) - 1} used less onion history and mixed two pairs of markets, "
            "so part of the difference is the data, not the model.", ""]
    out += table(["Measure", *names], [[name, *(("-" if old[c].get(key) is None else f"{old[c][key]:.3f}") + " → " + ("-" if new[c][key] is None else f"{new[c][key]:.3f}") for c in CROPS)] for name, key, _, _ in TARGETS]
                 + [["Windows tested", *(f"{old[c]['test_windows']:,} → {new[c]['test_windows']:,}" for c in CROPS)]])
    before = {t["setting"]: t for t in tried["settings"]}
    earlier = before[tried["chosen"]]
    rule = {c: now[c]["still_gap_rule"] for c in CROPS}
    ring1 = {c: now[c]["leave_one_ring_type_out"]["ring1"] for c in CROPS}
    out += ["Chosen on 2014-2024 prices only (`pipeline/experiments.py`, `artifacts/reports/experiments.json`):", "",
            "- **Limits** come from the untouched windows of 2023 and 2024 instead of the last 6 or 12 months.",
            "- **Tried and dropped:** potato storage-season inputs. They did not improve the result.", "",
            "### A rule we tried and did not switch on", "",
            "The rule flags a market when its gap to nearby markets stops moving. It learns nothing from planted rings. The condition for using it was set beforehand: real prices flagged under 6% in every state. "
            f"On 2019-2024 it passed (at most {pct(earlier['most_real_flagged_in_a_state'])}). On 2025-2026 it did not, so the app does not use it.", ""]
    out += table(["With the rule", *names], [
        ["Most real prices flagged in a state, without it", *(pct(max(v["v"] for v in real[c].values())) for c in CROPS)],
        ["Most real prices flagged in a state, with it", *(pct(max(v["v"] for v in rule[c]["holdout_real_fpr_by_state_ci"].values())) for c in CROPS)],
        ["ring1 found when left out of training, without it", *(pct(ring1[c]["deployed_recall"]) for c in CROPS)],
        ["ring1 found when left out of training, with it", *(pct(ring1[c]["with_still_gap_rule_recall"]) for c in CROPS)]])
    out += ["The test years were scored with the rule on and with it off, so they were looked at more than once in this version. No other choice was made from them.", "",
            "## Known limits", "",
            "- Planted rings are not real rings. The result says how well known shapes are found, not how many cartels exist.",
            "- A ring that kept prices low for years becomes the market's own normal. Kurnool in 2021 is not flagged.",
            "- Potatoes from cold storage move slowly anyway, so a quiet ring looks like an ordinary month there.",
            "- Prices come from the government feed. Karnataka's board does not answer GitHub's machines, so its arrivals can be days older than its prices.", "",
            "## Repeat it", "", "Seed 42, one thread, no shuffled splits, and the same processor instructions on every machine. `gh workflow run train.yml -f what=train` retrains all four crops on GitHub. The same code and data give the same prediction hash:", ""]
    out += table(["", *names], [["Prediction hash", *(f"`{new[c]['hash']}`" for c in CROPS)]])
    return "\n".join(out).rstrip() + "\n"


def main() -> None:
    now = reports()
    tried = json.loads((REPORTS_DIR / "experiments.json").read_text(encoding="utf-8"))
    (DOCS_DIR / "MODEL_CARD.md").write_text(card(now, record(now), tried), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
