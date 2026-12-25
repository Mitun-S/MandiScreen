"""Build docs/MandiScreen_v4_Engineering_Dossier.pdf.

Every number in the PDF is read from a report file at build time:
  eval_report.json, artifacts/reports/multicrop_eval_report.json, data/data_audit.json,
  artifacts/eval_manifest.json, artifacts/dataset_registry.json, artifacts/gates.json,
  artifacts/benchmarks.json, artifacts/fl_report.json (each optional).
A value that is missing is printed as "NOT RUN" with its target, never invented.

Run: python docs/dossier/build.py
"""
from __future__ import annotations

import datetime as dt
import json
import subprocess
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import typst

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
FIG = HERE / "fig"
OUT_PDF = ROOT / "docs" / "MandiScreen_v4_Engineering_Dossier.pdf"

INK, MUTED, ACCENT, GOOD, BAD = "#1f2937", "#6b7280", "#0f766e", "#15803d", "#b91c1c"


def load(rel: str) -> dict[str, Any]:
    p = ROOT / rel
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def pick(d: Any, path: str, default: Any = None) -> Any:
    cur = d
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return default
    return cur


def esc(x: Any) -> str:
    s = str(x)
    for ch in "\\#$*_@<>[]`~":
        s = s.replace(ch, "\\" + ch)
    return s


def fmt(v: Any, nd: int = 4) -> str:
    if v is None:
        return "NOT RUN"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        return f"{v:.{nd}f}"
    return str(v)


def cell(x: Any) -> str:
    return "[" + esc(x) + "]"


def table(headers: list[str], rows: list[list[Any]], widths: str | None = None, size: str = "7.5pt") -> str:
    cols = widths or f"({', '.join(['auto'] * len(headers))})"
    head = ", ".join("[*" + esc(h) + "*]" for h in headers)
    body = ",\n  ".join(", ".join(cell(c) for c in r) for r in rows) if rows else ""
    return (
        f"#text(size: {size})[#table(columns: {cols}, inset: 4pt, stroke: 0.4pt + luma(200),\n"
        f"  fill: (x, y) => if y == 0 {{ luma(235) }},\n  {head},\n  {body}\n)]\n"
    )


def git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


# ---------------------------------------------------------------- charts
def _save(fig: Any, name: str) -> str:
    FIG.mkdir(exist_ok=True)
    fig.tight_layout()
    fig.savefig(FIG / f"{name}.svg", bbox_inches="tight")
    fig.clf()
    plt.close(fig)
    return f"fig/{name}.svg"


def chart_bars(name: str, labels: list[str], values: list[float], title: str, ylabel: str, ylim: tuple[float, float] = (0, 1)) -> str | None:
    vals = [v for v in values if v is not None]
    if not vals:
        return None
    fig, ax = plt.subplots(figsize=(6.2, 2.4))
    ax.bar(labels, [v if v is not None else 0 for v in values], color=ACCENT)
    for i, v in enumerate(values):
        if v is not None:
            ax.text(i, v + 0.01 * (ylim[1] - ylim[0]), f"{v:.3f}", ha="center", fontsize=7, color=INK)
    ax.set_ylim(*ylim)
    ax.set_title(title, fontsize=9)
    ax.set_ylabel(ylabel, fontsize=8)
    ax.tick_params(labelsize=7)
    ax.spines[["top", "right"]].set_visible(False)
    return _save(fig, name)


def chart_grouped(name: str, groups: list[str], series: dict[str, list[float | None]], title: str) -> str | None:
    if not any(v is not None for vs in series.values() for v in vs):
        return None
    fig, ax = plt.subplots(figsize=(6.4, 2.6))
    n = len(series)
    w = 0.8 / max(n, 1)
    palette = ["#0f766e", "#2563eb", "#d97706", "#7c3aed", "#6b7280"]
    for i, (label, vals) in enumerate(series.items()):
        xs = [g + (i - (n - 1) / 2) * w for g in range(len(groups))]
        ax.bar(xs, [v or 0 for v in vals], width=w, label=label, color=palette[i % len(palette)])
    ax.set_xticks(range(len(groups)), groups)
    ax.set_ylim(0, 1)
    ax.set_title(title, fontsize=9)
    ax.legend(fontsize=7, frameon=False, ncols=min(n, 4))
    ax.tick_params(labelsize=7)
    ax.spines[["top", "right"]].set_visible(False)
    return _save(fig, name)


def chart_reliability(name: str, bins: list[dict[str, float]]) -> str | None:
    if not bins:
        return None
    fig, ax = plt.subplots(figsize=(3.2, 3.0))
    ax.plot([0, 1], [0, 1], ls="--", color=MUTED, lw=0.8)
    ax.plot([b.get("mean_prob", b.get("mean_pred")) for b in bins], [b.get("observed", b.get("frac_pos")) for b in bins], marker="o", color=ACCENT, lw=1.2)
    ax.set_xlabel("mean predicted probability", fontsize=7)
    ax.set_ylabel("observed positive rate", fontsize=7)
    ax.set_title("Reliability (holdout, 10 equal-width bins)", fontsize=8)
    ax.tick_params(labelsize=7)
    return _save(fig, name)


def chart_line(name: str, xs: list[Any], series: dict[str, list[float]], title: str, xlabel: str) -> str | None:
    if not xs:
        return None
    fig, ax = plt.subplots(figsize=(3.4, 2.6))
    for label, ys in series.items():
        ax.plot(xs, ys, marker="o", lw=1.2, label=label)
    ax.set_title(title, fontsize=8)
    ax.set_xlabel(xlabel, fontsize=7)
    ax.legend(fontsize=6, frameon=False)
    ax.tick_params(labelsize=7)
    ax.spines[["top", "right"]].set_visible(False)
    return _save(fig, name)


def chart_pr(name: str, curves: dict[str, dict[str, list[float]]]) -> str | None:
    if not curves:
        return None
    fig, ax = plt.subplots(figsize=(3.2, 3.0))
    for label, c in curves.items():
        ax.plot(c["recall"], c["precision"], lw=1.2, label=label)
    ax.set_xlabel("recall", fontsize=7)
    ax.set_ylabel("precision", fontsize=7)
    ax.set_title("Precision-recall (holdout)", fontsize=8)
    ax.legend(fontsize=6, frameon=False)
    ax.tick_params(labelsize=7)
    return _save(fig, name)


def fig_block(path: str | None, caption: str, width: str = "85%") -> str:
    if not path:
        return f"#text(fill: rgb(\"{MUTED}\"))[_Chart not available: {esc(caption)} (NOT RUN)._]\n"
    return f"#figure(image(\"{path}\", width: {width}), caption: [{esc(caption)}])\n"


def best_k_ari(ev: dict[str, Any]) -> Any:
    ks = pick(ev, "unsupervised_clustering.k_sweep", []) or []
    best = pick(ev, "unsupervised_clustering.best_k_by_silhouette")
    row = next((r for r in ks if r.get("k") == best), None)
    return f"{fmt(row['ari_vs_labels'])} / {fmt(row['nmi_vs_labels'])} (k={best})" if row else None


def register(status: dict[str, Any], ev: dict[str, Any], crops: dict[str, Any], audit: dict[str, Any]) -> list[list[str]]:
    """The flaw register. Its {numbers} come from the result files, so a retraining cannot leave an old one behind."""
    share = lambda v: f"{100 * v:.0f}%"  # noqa: E731
    span = lambda e: f"{100 * e['v']:.1f}% ({100 * e['lo']:.1f}-{100 * e['hi']:.1f}%)"  # noqa: E731
    test = lambda crop: crops[crop]["locked_holdout_2025_2026"]["ensemble_calibrated"]  # noqa: E731
    slice_ = ev["real_world"]["enam_slice"]["all_crops"]
    now = {"fpr": f"{100 * ev['real_world']['holdout_real_fpr']:.1f}%", "carrot_f1": f"{test('carrot')['macro_f1']:.2f}", "potato_f1": f"{test('potato')['macro_f1']:.2f}",
           "potato_rings": share(test("potato")["critical_recall"]), "enam_rows": audit["enam_join"]["matched_markets"], "enam_on": span(slice_["listed_on_enam"]),
           "enam_off": span(slice_["not_listed"]), "ring1": share(min(v["deployed_recall"] for v in ev["leave_one_ring_type_out"].values() if isinstance(v, dict))),
           **{f"ring{n}": share(next(v["deployed_recall"] for k, v in ev["unseen_pattern_suite"].items() if k.startswith(f"ring{n}"))) for n in (5, 6, 7)}}
    return [[ident, flaw, phase, state.format(**now)] for ident, flaw, phase, state in status["flaws"]]


# ---------------------------------------------------------------- document
def build() -> Path:
    ev = load("eval_report.json")
    mc = load("artifacts/reports/multicrop_eval_report.json")
    audit = load("data/data_audit.json")
    today_checks = load("web/public/data/validation.json")  # what the app and the README show, newer than the copies in the training report
    checked = today_checks["crossCheck"]
    manifest = load("artifacts/eval_manifest.json")
    registry = load("artifacts/dataset_registry.json")
    gates = load("artifacts/gates.json")
    bench = load("artifacts/benchmarks.json")
    flr = load("artifacts/fl_report.json")
    status = load("docs/dossier/status.json")
    sha = git_sha()
    today = dt.date.today().isoformat()
    crops_mc = pick(mc, "crops", {}) or {}

    parts: list[str] = []
    add = parts.append

    add(f"""#set document(title: "MandiScreen v4 Engineering Dossier", author: "Team CodersNextDoor")
#set page(paper: "a4", margin: (x: 1.6cm, y: 1.6cm), numbering: "1 / 1",
  footer: context [#text(size: 7pt, fill: rgb("{MUTED}"))[MandiScreen v4 Engineering Dossier · build {sha} · {today} #h(1fr) #counter(page).display("1 / 1", both: true)]])
#set text(size: 9.5pt, fill: rgb("{INK}"))
#set par(justify: true, leading: 0.6em)
#set heading(numbering: "1.1")
#show heading.where(level: 1): it => [#pagebreak(weak: true) #text(size: 15pt, fill: rgb("{ACCENT}"))[#it]]
#show heading.where(level: 2): it => [#v(4pt) #text(size: 11pt)[#it]]
#let badge(t, c) = box(fill: rgb(c).lighten(80%), inset: (x: 3pt, y: 1pt), radius: 2pt)[#text(size: 7pt, fill: rgb(c))[#t]]
""")

    # ---- cover
    n_flaws = len(status.get("flaws", []))
    n_fixed = sum(f[3].startswith(("FIXED", "REPORTED")) for f in status.get("flaws", []))
    add(f"""#align(center)[
#v(2.2cm)
#text(size: 26pt, weight: "bold")[MandiScreen v4]
#v(2pt)
#text(size: 14pt, fill: rgb("{ACCENT}"))[Engineering dossier: analysis, plan, metrics and evidence]
#v(10pt)
#text(size: 10pt)[Collusion screening for Indian wholesale vegetable markets (mandis)\\ All four layers · 5 agentic capabilities · 6 production evaluation pillars]
#v(16pt)
#grid(columns: 4, gutter: 10pt,
  box(stroke: 0.5pt + luma(200), inset: 8pt, radius: 3pt)[#text(size: 18pt, weight: "bold")[{n_fixed}/{n_flaws}] \\ #text(size: 7pt)[flaws closed or reported]],
  box(stroke: 0.5pt + luma(200), inset: 8pt, radius: 3pt)[#text(size: 18pt, weight: "bold")[4/4] \\ #text(size: 7pt)[layers present]],
  box(stroke: 0.5pt + luma(200), inset: 8pt, radius: 3pt)[#text(size: 18pt, weight: "bold")[42] \\ #text(size: 7pt)[global seed]],
  box(stroke: 0.5pt + luma(200), inset: 8pt, radius: 3pt)[#text(size: 18pt, weight: "bold")[{esc(fmt(pick(ev, 'locked_holdout_2025_2026.ensemble_calibrated.macro_f1')))}] \\ #text(size: 7pt)[onion holdout Macro-F1 (synthetic labels)]],
)
#v(18pt)
#text(size: 8.5pt)[Build commit #raw("{sha}") · {today} · Team CodersNextDoor (Mitun, Arjhun V K, Darshan Seenivasakumar, Gururajan Giridharan)]
]
#v(1.2cm)
#block(fill: luma(245), inset: 10pt, radius: 3pt)[
*Integrity rule.* Every number below is read from a result file in the repository when this PDF is built; the
appendix names the commit that trained the models. A metric that has not been run prints as #badge("NOT RUN", "{BAD}") with its target. Badges:
#badge("MEASURED", "{GOOD}") read from a result file · #badge("TARGET", "{MUTED}") acceptance gate, not yet met or not yet run ·
#badge("N/A", "{MUTED}") mathematically inapplicable, with a reason. Collusion has no public ground truth in India; metrics on
injected (synthetic) patterns are labelled as such and never presented as real-world accuracy.
]
#v(14pt)
#text(size: 12pt, weight: "bold")[Contents]
#outline(title: none, depth: 1, indent: 1em)
""")

    # ---- 1 reality check
    add("= Executive reality check\n")
    add("""What the previous IDE session claimed versus what the repository contained, verified file by file before this
plan was written. The register below is the contract for the whole programme; its status column updates on every build.\n""")
    add(table(["ID", "Flaw (verified)", "Phase", "Status"], register(status, ev, crops_mc, audit), "(auto, 1fr, auto, 1.5fr)"))
    add("""== Lessons carried forward
- A phase is not done while its files are untracked or untested. The previous session wrote the backend and five UI
  components and reported success while they were never committed and the app still read static JSON. The useful parts were later rebuilt with tests.
- Synthetic-label metrics measure how well the model finds patterns we planted. They are reported separately from
  real-world checks (documented events, false alarms on real markets, named failure cases).
- Reports stay short and factual; every claim points at a file.
- Report after each phase, commit per phase, deploy only on the owner's command.
""")

    # ---- 2 problem
    add("= Problem, users and honest scope\n")
    add("""Indian farmers sell perishable crops at regulated mandis where a small group of licensed traders bids. Farmers
and officials have long alleged that traders coordinate bids. Collusion leaves statistical fingerprints: prices
that vary less than they should (variance compression), shapes that change (skewness, kurtosis), rigidity
(repeated prices, long flat runs), and persistent discounts versus comparable nearby markets. Competition
authorities elsewhere screen bid data for these fingerprints (Huber and Imhof, 2019, International Journal of
Industrial Organization). MandiScreen applies those screens to daily Agmarknet prices.

#table(columns: (auto, 1fr, 1fr), inset: 4pt, stroke: 0.4pt + luma(200),
 [*User*], [*Question answered*], [*Action enabled*],
 [Farmer selling], [Is today's price at my mandi normal, and is a nearby market better after transport?], [Sell, wait, or travel; follow the market and be told when its price jumps.],
 [Kirana / vendor buying], [Where is my weekly basket cheapest after transport, and should I stock up?], [Buy plan for onion, tomato, potato, carrot.],
 [APMC official / researcher], [Which wholesale markets show screen fingerprints worth a closer look?], [Ranked watch list with SHAP reasons and a PDF report, with a case for each flagged market.],
)

*Scope.* A screen is a reason to look, not proof of wrongdoing. Farmers' markets (Uzhavar Sandhai) have no auction,
so only the board-freshness check runs there. Onion has no statutory MSP; government export policy dates are used as
controls instead.
""")

    # ---- 3 datasets
    add("= Datasets, lineage and quality\n")
    counts = pick(audit, "counts", {}) or {}
    reg_rows = pick(registry, "datasets", []) or []
    if reg_rows:
        def size(r: dict[str, Any]) -> str:
            if r.get("rows") is not None:
                return f"{r['rows']:,} rows"
            return f"{r['bytes'] / 1024:,.0f} KB" if r.get("bytes") else "-"

        add(table(["Dataset", "Licence", "Size", "Status", "Consumed by", "sha256"],
                  [[r.get("id"), r.get("licence"), size(r), r.get("status", "-"), ", ".join(c.rsplit("/", 1)[-1] for c in r.get("consumers", [])), (r.get("sha256") or "-")[:12]] for r in reg_rows],
                  "(1.55fr, 1.3fr, auto, auto, 1.3fr, auto)"))
    else:
        add(table(["Dataset", "Licence / source", "Key count (from data_audit.json)"], [
            ["Agmarknet daily prices (data.gov.in API)", "Government Open Data Licence India", f"onion daily rows {fmt(counts.get('onion_daily_rows'))}"],
            ["Onion history 2014-2024 (Mendeley)", "CC BY 4.0", f"rows {fmt(counts.get('onion_history_rows'))}"],
            ["Agmarknet market panel 2023-2026 (Kaggle)", "see registry", f"crop daily rows {fmt(counts.get('crop_daily_rows'))}"],
            ["State supply + carrot panel 2022-2026 (Kaggle)", "CC BY 4.0", "state-days in multicrop report"],
            ["Arrivals: KA, MH, TS state boards", "public board pages", f"source rows {fmt(pick(audit, 'arrivals_join.source_rows'))}"],
            ["Open-Meteo ERA5 rain and temperature", "CC BY 4.0", f"rain coverage {fmt(counts.get('onion_daily_rain_pct'))} %"],
            ["Onion export policy dates (DGFT / MoF)", "Government notifications", f"regimes {fmt(counts.get('policy_regime_rows'))}"],
            ["eNAM mandi lists (Ministry of Agriculture, data.gov.in)", "Government Open Data Licence", f"matched {fmt(pick(audit, 'enam_join.matched_markets'))} (file present: {fmt(pick(audit, 'enam_join.file_present'))})"],
        ], "(auto, auto, 1fr)"))
    cov = pick(audit, "crop_coverage_matrix", []) or []
    if cov:
        add("== Crop by state coverage\n")
        add(table(["Crop", "State", "Markets", "Wholesale", "Farmers'", "Judged", "Rows", "Status"],
                  [[c.get("crop"), c.get("state"), c.get("markets"), c.get("wholesale"), c.get("farmers"), c.get("judged"), c.get("total_rows"), c.get("status")] for c in cov]))
    qg = pick(audit, "quality_guards", {}) or {}
    add("== Quality guards\n")
    add(table(["Guard", "Count"], [[k.replace("_", " "), v if not isinstance(v, list) else len(v)] for k, v in qg.items() if not k.endswith("_count")], "(1fr, auto)"))
    add(f"Cross-check of Agmarknet against state boards: same price on {100 * checked['same']:.1f}% of {fmt(checked['compared'])} onion market-days.\n")

    # ---- 4 architecture
    add("= Four-layer architecture\n")
    add(f"""#align(center)[#grid(columns: 4, gutter: 6pt,
  ..(("L1 · UI and client", "React 19 + Vite PWA · hand-written SVG charts and map · service worker for offline use · 7 languages"),
     ("L2 · API and database", "Litestar on Granian · msgspec types · RFC 9457 errors · DuckDB (analytics) + SQLite WAL (writes)"),
     ("L3 · Core engine", "Causal Huber-Imhof screens · LightGBM + ExtraTrees + logistic · calibration · conformal limits per state · SHAP"),
     ("L4 · Agent, cloud, ops", "Case agent with verifier gate · storage/secret/scheduler adapters (local, Azure, AWS) · CI · federated simulation"))
  .map(((h, b)) => box(width: 100%, height: 3.4cm, fill: rgb("{ACCENT}").lighten(88%), stroke: 0.5pt + rgb("{ACCENT}"), inset: 6pt, radius: 3pt)[#text(weight: "bold", size: 8.5pt)[#h] \\ #text(size: 7.5pt)[#b]]))
]
""")
    add(table(["Layer", "Component", "Choice", "Why not the Layer-1 default"], [
        ["L1", "Client", "React 19 + Vite PWA (existing, 7 languages kept)", "A rewrite would discard tested i18n; offline cache covers rural networks"],
        ["L1", "Visuals", "Hand-written SVG charts and map", "Chart and map libraries were planned first; without them the app stays small, works offline and needs no map server"],
        ["L2", "API", "Litestar + Granian, msgspec structs", "Typed schemas let Schemathesis fuzz every route"],
        ["L2", "Analytics DB", "DuckDB over Parquet snapshots", "Window queries over 12 years of daily panels in milliseconds"],
        ["L2", "Transactional DB", "SQLite WAL with CHECK and UNIQUE constraints", "Crash-safe writes for votes, followed markets and the review log"],
        ["L3", "Model", "Ensemble + calibration + conformal abstention; saved without pickle, checked by sha256", "CPU-only, deterministic, explainable. The LightGBM part is also exported to ONNX as a check; the server does not use it"],
        ["L4", "Agent", "Detector, proposer, verifier, human escalation", "No free-form LLM decisions; numbers verified against data"],
        ["L4", "Cloud", "Free Hugging Face static site, renewed by GitHub Actions; the server runs in Docker; adapters for Azure and AWS", "Free hosting without a card allows no server, so the public site is plain files"],
    ], "(auto, auto, 1fr, 1fr)"))
    add("""== Database schema (SQLite WAL, transactional)
#raw(block: true, lang: "sql", "votes(day, useful, market)                       -- the answer, with nothing about the person
seen(key PRIMARY KEY, day)                       -- one vote per person, market and day: a salted hash, deleted after two days
salts(day PRIMARY KEY, salt)
alert_subscriptions(id PRIMARY KEY, market, endpoint, endpoint_hash, told, created_at, UNIQUE(market, endpoint_hash))
push_key(id PRIMARY KEY CHECK(id = 1), pem)
audit_log(id PRIMARY KEY, at, actor_hash, action, target, detail)")
DuckDB holds read-only analytics tables (market panels, features, scores, SHAP) rebuilt by `pipeline/db.py`.
""")

    # ---- 5 methodology
    add("= Methodology\n")
    add("""== Features (strictly causal)
Each block is 25 consecutive price reports of one market. Every baseline uses only blocks that ended before the
block starts, plus the same-day cross-section of peer markets. Five feature groups:
+ *Variance compression*: coefficient of variation, log std ratio to own past, variance ratio to peers, range to modal.
+ *Shape and rigidity* (Huber and Imhof): skewness, kurtosis, repeat share, unique-level ratio, longest flat run, KS distance to own past.
+ *Co-movement*: beta to peers, gap standard deviation, lag-1 autocorrelation.
+ *Persistent level*: 90/180-day residual versus comparable markets and the fraction of days below peers (for chronic suppression like Kurnool 2021).
+ *Controls*: rain and temperature anomalies (Open-Meteo), arrivals where published, season, onion export-policy regime.

== Labels and their limit
Positive labels are collusion patterns injected into real price series at known places and dates (ring types:
follow-with-discount, price holding, ceiling, slow tracking; plus unseen families used only for testing). Untouched
real blocks are treated as negatives. This measures detection of known shapes. Real-world validity is checked
separately (Section 7).

== Splits and tuning
Never a shuffled split. Train 2014-2024, locked holdout 2025-2026 evaluated once. Inside training: GroupKFold by
market, TimeSeriesSplit forward-only, LeaveOneGroupOut by state, leave-one-ring-type-out. Optuna TPESampler(seed=42)
with MedianPruner maximises AUPRC. Ensemble weights and calibrator are selected inside outer folds (nested).

== Calibration, thresholds and abstention
Isotonic versus Platt chosen by cross-validated ECE. The operating threshold caps the false-alarm rate on real
markets; a per-state split-conformal threshold with an abstain band replaces a single global cut-off.
""")

    # ---- 6 metrics catalogue
    add("= Metrics catalogue\n")
    ho = "locked_holdout_2025_2026.ensemble_calibrated"
    tom = pick(crops_mc, "tomato", {}) or {}
    pot = pick(crops_mc, "potato", {}) or {}

    def m(path: str, src: dict[str, Any] = ev) -> Any:
        return pick(src, path)

    rows = [
        ["Accuracy", "(TP+TN)/N", "Sanity only; misleading on imbalance", m(f"{ho}.accuracy"), "report only"],
        ["Balanced accuracy", "mean per-class recall", "Imbalance-robust accuracy", m(f"{ho}.balanced_accuracy"), ">= 0.85"],
        ["Precision (macro / critical)", "TP/(TP+FP)", "False alarms waste officials' time", f"{fmt(m(f'{ho}.macro_precision'))} / {fmt(m(f'{ho}.critical_precision'))}", "critical >= 0.90"],
        ["Recall (macro / critical)", "TP/(TP+FN)", "Missed patterns", f"{fmt(m(f'{ho}.macro_recall'))} / {fmt(m(f'{ho}.critical_recall'))}", "critical >= 0.80"],
        ["Macro-F1", "mean per-class F1", "Headline for imbalanced classes", m(f"{ho}.macro_f1"), ">= 0.85"],
        ["Weighted-F1", "support-weighted F1", "Population view", m(f"{ho}.weighted_f1"), "report only"],
        ["MCC", "corr(y, y_hat)", "Single balanced binary summary", m(f"{ho}.mcc"), ">= 0.70"],
        ["AUPRC", "area under P-R", "Ranking quality on rare positives", m(f"{ho}.auprc"), ">= 0.95"],
        ["ROC-AUC", "area under ROC", "Secondary; optimistic on imbalance", pick(ev, "statistics.holdout_ci95.roc_auc.v"), "report only"],
        ["Brier", "mean (p - y)^2", "Probability accuracy", m(f"{ho}.brier"), "<= 0.08"],
        ["ECE", "sum_b |B|/N |acc_b - conf_b|", "Is '80 %' really 80 %?", m(f"{ho}.ece"), "<= 0.03"],
        ["Real-market FPR", "flags on untouched real blocks", "Alert fatigue on live data", pick(ev, "real_world.holdout_real_fpr"), "<= 0.08"],
        ["Leave-one-ring-out recall (worst)", "recall on unseen ring type", "Generalisation to new shapes", min([v.get("deployed_recall", v.get("hybrid_with_unsupervised_recall", 1)) for v in (pick(ev, "leave_one_ring_type_out", {}) or {}).values() if isinstance(v, dict)] or [None]), ">= 0.40"],
        ["Leave-one-state-out AUPRC (worst)", "AUPRC on unseen state", "Geographic transfer", min([r.get("auprc", 1) for r in (pick(ev, "leave_one_state_out", []) or [])] or [None]), ">= 0.88"],
        ["Silhouette", "mean (b-a)/max(a,b)", "Separation of regimes in screen space", m("unsupervised_clustering.silhouette_score_kmeans"), "report with k-sweep"],
        ["Davies-Bouldin", "mean max (s_i+s_j)/d_ij", "Lower is better", m("unsupervised_clustering.davies_bouldin_index"), "report only"],
        ["ARI / NMI", "agreement of clusters with labels", "Do clusters mean anything?", best_k_ari(ev), "report only"],
        ["Conformal coverage", "share of negatives below threshold", "Guaranteed false-alarm bound", (None if pick(ev, "real_world.holdout_real_fpr") is None else round(1 - pick(ev, "real_world.holdout_real_fpr"), 4)), ">= 0.92"],
        ["Abstain rate", "share in abstain band", "Honest uncertainty", pick(ev, "locked_holdout_2025_2026.ensemble_calibrated.abstain_rate"), "<= 0.15"],
        ["Tomato Macro-F1 / Potato Macro-F1", "as above", "Multi-crop transfer", f"{fmt(pick(tom, 'locked_holdout_2025_2026.ensemble_calibrated.macro_f1'))} / {fmt(pick(pot, 'locked_holdout_2025_2026.ensemble_calibrated.macro_f1'))}", ">= 0.85 / >= 0.75"],
        ["ONNX parity", "max |p_py - p_onnx|", "Export correctness", m("system_benchmarks.onnx.max_abs_diff"), "< 1e-4"],
        ["Inference latency", "ms per block (Python)", "Cost and speed", m("system_benchmarks.python_inference_ms_per_item"), "< 5 ms"],
        ["API /screen p95", bench.get("screen_p95_is", "load test"), "User-visible speed", pick(bench, "screen_p95_ms"), "< 150 ms"],
        ["Server memory, MB", "highest during the load test", "Fits a small machine", pick(bench, "server_peak_mb"), "< 512"],
        ["Cost per 1,000 requests", "hosting cost / requests", "Affordability", pick(bench, "inr_per_1000_requests"), "0 (free plan)"],
    ]
    out_rows = []
    for name, formula, why, val, target in rows:
        prov = "MEASURED" if (val is not None and val != "NOT RUN / NOT RUN") and "NOT RUN" not in str(fmt(val)) else "TARGET · NOT RUN"
        out_rows.append([name, formula, why, fmt(val), target, prov])
    add(table(["Metric", "Formula", "Why it matters", "Current", "Target", "Provenance"], out_rows, "(1.2fr, 1.2fr, 1.3fr, auto, auto, auto)", "7pt"))
    add("Metrics computed on injected patterns are marked in their table titles. Silhouette and ARI are diagnostic: low values mean screen space does not split cleanly into two regimes, which is expected because collusion is rare and varied.\n")

    # ---- 7 results
    add("= Results\n")
    add("== Onion: locked 2025-2026 holdout (injected-pattern labels)\n")
    variants = [("Ensemble, per-state limits (deployed)", "ensemble_calibrated"), ("Ensemble, v3 single threshold", "ensemble_calibrated_global_threshold_v3"), ("Ensemble raw", "ensemble_raw"),
                ("LightGBM only", "lightgbm_only"), ("IsolationForest (novelty)", "isolation_forest_unsupervised"), ("IsolationForest (no labels)", "isolation_forest_fully_unsupervised")]
    keys = ["threshold", "accuracy", "balanced_accuracy", "macro_precision", "critical_precision", "macro_recall", "critical_recall", "macro_f1", "weighted_f1", "mcc", "auprc", "brier", "ece"]
    rowsv = []
    for label, key in variants:
        blk = pick(ev, f"locked_holdout_2025_2026.{key}")
        if isinstance(blk, dict):
            rowsv.append([label] + [fmt(blk.get(k)) if k != "threshold" or isinstance(blk.get(k), (int, float)) else "state" for k in keys])
    short = {"threshold": "Thr", "accuracy": "Acc", "balanced_accuracy": "Bal.Acc", "macro_precision": "P macro", "critical_precision": "P crit", "macro_recall": "R macro", "critical_recall": "R crit", "macro_f1": "Macro-F1", "weighted_f1": "W-F1", "mcc": "MCC", "auprc": "AUPRC", "brier": "Brier", "ece": "ECE"}
    add(table(["Model"] + [short[k] for k in keys], rowsv, None, "6.5pt"))
    ci = pick(ev, "statistics.holdout_ci95", {}) or {}
    if ci:
        add("== Uncertainty: 95 % market-block bootstrap intervals\n")
        add(table(["Metric", "Point", "Lower", "Upper"], [[k, fmt(v.get("v")), fmt(v.get("lo")), fmt(v.get("hi"))] for k, v in ci.items() if isinstance(v, dict)]))
    nested = pick(ev, "cv_results.oof_nested_selection", {}) or {}
    if nested:
        add(f"Out-of-fold with weights and calibrator re-chosen without the scored fold (nested): Macro-F1 {fmt(nested.get('macro_f1'))}, critical recall {fmt(nested.get('critical_recall'))}; selection optimism {fmt(pick(ev, 'cv_results.selection_optimism_macro_f1'))} Macro-F1.\n")
    tests = pick(ev, "statistics.paired_tests_vs_baselines", {}) or {}
    if tests:
        add("== Paired comparisons against simpler screens (same holdout rows)\n")
        add(table(["Baseline", "Its AUPRC", "Ensemble gain", "95 % CI", "Bootstrap p", "McNemar p"],
                  [[name, fmt(t.get("baseline_auprc")), fmt(pick(t, "auprc.diff")), f"{fmt(pick(t, 'auprc.lo'))} to {fmt(pick(t, 'auprc.hi'))}", fmt(pick(t, "auprc.p_value")), fmt(pick(t, "mcnemar.p_value"))] for name, t in tests.items()]))
    lorto = pick(ev, "leave_one_ring_type_out", {}) or {}
    if lorto:
        names = list(lorto.keys())
        p = chart_grouped("lorto", names, {
            "LightGBM only": [pick(lorto, f"{n}.lgb_only_recall") for n in names],
            "Deployed limit": [pick(lorto, f"{n}.deployed_recall") for n in names],
            "AUPRC": [pick(lorto, f"{n}.auprc") for n in names]}, "Leave-one-ring-type-out: recall on a ring shape never seen in training")
        add(fig_block(p, "Generalisation to unseen injected shapes"))
    unseen = pick(ev, "unseen_pattern_suite", {}) or {}
    if unseen:
        add("== Unseen-pattern suite (families never used in training)\n")
        add(table(["Family", "Blind test", "Recall at deployed limit", "Borderline", "AUPRC vs real negatives", "n"],
                  [[k, fmt(v.get("blind_test", True)), fmt(v.get("deployed_recall")), fmt(v.get("borderline_rate")), fmt(v.get("auprc_vs_holdout_negatives")), v.get("n")]
                   for k, v in unseen.items() if isinstance(v, dict)]))
        add("A family is not a blind test once its result shaped a feature: ring6's miss in the first v4 run led to the lead-lag measurement.\n")
    loso = pick(ev, "leave_one_state_out", []) or []
    if loso:
        p = chart_bars("loso", [r["state"] for r in loso], [r.get("auprc") for r in loso], "Leave-one-state-out AUPRC", "AUPRC", (0.5, 1.0))
        add(fig_block(p, "Transfer to a state never seen in training"))
    rel = pick(ev, "calibration.reliability_bins", []) or []
    prc = pick(ev, "curves.pr", {}) or {}
    if isinstance(prc, list):
        prc = {"Ensemble": {"recall": [r["recall"] for r in prc], "precision": [r["precision"] for r in prc]}}
    p1, p2 = chart_reliability("reliability", rel), chart_pr("pr", prc)
    if p1 or p2:
        add(f"#grid(columns: 2, gutter: 8pt, [{fig_block(p1, 'Reliability diagram').strip()}], [{fig_block(p2, 'Precision-recall curves').strip()}])\n")
    ks = pick(ev, "unsupervised_clustering.k_sweep", []) or []
    if ks:
        p = chart_line("ksweep", [r["k"] for r in ks], {"silhouette": [r["silhouette"] for r in ks]}, "KMeans k-sweep", "k")
        add(fig_block(p, "Silhouette by number of clusters", "55%"))
        add(table(["k", "Silhouette", "Davies-Bouldin", "Calinski-Harabasz", "GMM BIC", "ARI", "NMI"],
                  [[r.get("k"), fmt(r.get("silhouette")), fmt(r.get("davies_bouldin")), fmt(r.get("calinski_harabasz"), 1), fmt(r.get("gmm_bic"), 1), fmt(r.get("ari_vs_labels")), fmt(r.get("nmi_vs_labels"))] for r in ks]))
        hd = pick(ev, "unsupervised_clustering.hdbscan", {}) or {}
        if hd:
            add(f"HDBSCAN: {hd.get('clusters')} clusters, noise fraction {fmt(hd.get('noise_fraction'))}, ARI on clustered rows {fmt(hd.get('ari_vs_labels'))}. {esc(pick(ev, 'unsupervised_clustering.reading', ''))}\n")
    shift = pick(ev, "shift_diagnosis", {}) or {}
    if shift:
        add("== Train versus holdout shift\n")
        add(f"Adversarial validation AUC (can a model tell 2014-2024 blocks from 2025-2026 blocks?): {fmt(shift.get('adversarial_auc_real_blocks', shift.get('adversarial_auc')))}. {esc(shift.get('explanation', ''))}\n")
        if shift.get("psi_top"):
            add(table(["Feature", "PSI"], [[r["feature"], fmt(r["psi"])] for r in shift["psi_top"]]))
    shap_g = pick(ev, "shap.by_group", {}) or {}
    if shap_g:
        p = chart_bars("shap", list(shap_g.keys()), list(shap_g.values()), "Mean |SHAP| share by feature group (onion)", "share", (0, 0.7))
        add(fig_block(p, "What the model relies on"))

    add("== Real-world checks (no synthetic labels)\n")
    rw = pick(ev, "real_world", {}) or {}
    k = pick(ev, "kurnool_2021_real_world_test", {}) or {}
    rwrows = [["Kurnool APMC, Aug 2021 (documented allegation)", f"trained without Andhra Pradesh; highest probability of the stretches around the date {fmt(k.get('peak_prob_around_claim'))}, flagged {fmt(k.get('any_flagged_around_claim'))}"]]
    for name, e in (rw.get("flag_rate_by_policy_regime") or {}).items():
        rwrows.append([f"Policy period: {name}", f"flag rate {fmt(e.get('v'))} ({fmt(e.get('lo'))} to {fmt(e.get('hi'))}) on {e.get('blocks')} untouched blocks"])
    for name, e in (rw.get("flag_rate_in_shocks") or {}).items():
        rwrows.append([f"Shock: {name.replace('_', ' ')}", f"flag rate {fmt(e.get('v'))} ({fmt(e.get('lo'))} to {fmt(e.get('hi'))}) on {e.get('blocks')} untouched blocks"])
    if isinstance(rw.get("precision_at_k"), dict):
        rwrows.append(["precision at k", f"{rw['precision_at_k'].get('status')}: {rw['precision_at_k'].get('reason')}"])
    es = rw.get("enam_slice") or {}
    if es.get("all_crops"):
        a, b = es["all_crops"]["listed_on_enam"], es["all_crops"]["not_listed"]
        rwrows.append(["eNAM slice, TS and AP, 2025-2026 (all crops)",
                       f"listed {fmt(a.get('v'))} ({fmt(a.get('lo'))} to {fmt(a.get('hi'))}, {a.get('markets')} markets) vs other "
                       f"{fmt(b.get('v'))} ({fmt(b.get('lo'))} to {fmt(b.get('hi'))}, {b.get('markets')} markets). {es.get('reading', '')} {es.get('caution', '')}"])
    elif es:
        rwrows.append(["eNAM slice", f"{es.get('status')}: {es.get('reason')}"])
    if rw.get("holdout_real_fpr") is not None:
        rwrows.append(["All untouched real 2025-2026 blocks", f"false-alarm rate {fmt(rw.get('holdout_real_fpr'))}"])
    add(table(["Check", "Result"], rwrows, "(1fr, 1.4fr)"))
    add("== Multi-crop (locked 2025-2026 holdout)\n")
    mrows = []
    for crop in ("tomato", "potato", "carrot"):
        c = pick(crops_mc, crop, {}) or {}
        h = pick(c, "locked_holdout_2025_2026.ensemble_calibrated", {}) or {}
        mrows.append([crop, pick(c, "data_summary.total_rows"), pick(c, "data_summary.judged_markets"), fmt(h.get("macro_f1")), fmt(h.get("weighted_f1")), fmt(h.get("critical_recall")), fmt(h.get("auprc")), fmt(h.get("mcc")), fmt(h.get("ece")), fmt(pick(c, "unsupervised_clustering.silhouette_score_kmeans"))])
    add(table(["Crop", "Rows", "Judged", "Macro-F1", "W-F1", "Crit. recall", "AUPRC", "MCC", "ECE", "Silhouette"], mrows))
    srows = []
    for crop in ("tomato", "potato", "carrot"):
        ea = pick(crops_mc, f"{crop}.error_analysis", {}) or {}
        thin = ea.get("thin_states_abstained") or []
        for st, v in sorted((k, v) for k, v in (ea.get("by_state") or {}).items() if k not in thin):
            srows.append([crop, st, v.get("train_markets"), fmt(v.get("critical_recall"))])
        for st in thin:
            srows.append([crop, st, "too few", "abstains"])
    if srows:
        add("Rings found by state on the locked holdout; a state with too few wholesale markets for its own limit abstains.\n")
        add(table(["Crop", "State", "Training markets", "Crit. recall"], srows, "(auto, auto, auto, auto)", "7pt"))
    hist = load("artifacts/reports/crop_history.json")
    if hist:
        add("== Market-level history from the government feed\n")
        hrows = []
        for crop, rec in sorted(hist.items()):
            dl = (rec.get("download") or {}).get("by_state") or {}
            ok = sum(1 for s in dl.values() if s.get("status") == "COMPLETE" and s.get("rows_saved") == s.get("reported_total"))
            hrows.append([crop, fmt(rec.get("raw_rows")), fmt(rec.get("clean_daily_rows")), f"{rec.get('date_min')} to {rec.get('date_max')}",
                          f"{ok} of {len(dl)} complete", ", ".join(f"{k} {v}" for k, v in sorted((rec.get("by_state") or {}).items()))])
        add(table(["Crop", "Feed rows", "Clean market-days", "Span", "State downloads", "Markets by state"], hrows,
                  "(auto, auto, auto, auto, auto, 1fr)", "7pt"))
        add("Each state was paged by date; the first and last day of every page were dropped and fetched again on their own, so row counts equal the feed's own total. Models train on 2014-2024 and are tested on locked 2025-2026 blocks.\n")
    add("== Non-ML checks\n")
    b, nx = today_checks["boards"], today_checks["next"]["low"]
    add(table(["Check", "Result"], [
        ["Farmers' market board freshness", f"right {fmt(pick(b, 'right.v'))} (95 % CI {fmt(pick(b, 'right.lo'))} to {fmt(pick(b, 'right.hi'))}) over {b.get('episodes')} episodes"],
        ["Sell or wait (low-price days)", f"{nx.get('better')} of {nx.get('n')} cases were higher 3-10 days later; median {fmt(nx.get('median'))} %; ordinary-day rate {fmt(nx.get('ordinary'))}"],
    ], "(auto, 1fr)"))
    add("== Named failure cases\n")
    fc = pick(ev, "explicit_failure_cases", []) or []
    add(table(["Case", "Observed", "Root cause"], [[f.get("case"), f.get("observed"), f.get("root_cause")] for f in fc], "(auto, auto, 1fr)", "7pt"))

    # ---- 8 agentic + pillars
    add("= Agentic capabilities and production evaluation pillars\n")
    add(table(["Capability", "How MandiScreen practises it", "Evidence in repo"], [
        ["Model selection", "Deterministic screens and gradient boosting for decisions; an LLM only for optional wording, off by default", "docs/MODEL_CARD.md, pipeline/agent.py"],
        ["Context engineering", "The agent sees compact facts of one market, capped at 800 tokens", "pipeline/agent.py, tests/test_agent.py"],
        ["Tool calling", "Only five read-only tools: get_market, get_peers, get_reasons, get_history, get_supply", "tests/test_agent.py"],
        ["Orchestration", "Facts, proposal, check of every number, hand-over to a person; at most 2 retries; each step logged", "pipeline/agent.py, server/reviews.py"],
        ["Evaluation", "Grouped and time splits, locked holdout, bootstrap CIs, unseen patterns, real events", "eval_report.json + artifacts/eval_manifest.json"],
    ], "(auto, 1fr, 1fr)"))
    add(table(["Pillar", "Check", "Pass evidence"], [
        ["Correctness", "Same predictions on a second run, leakage tests, unseen-pattern suite", "tests/, artifacts/eval_manifest.json"],
        ["Security", "No secrets in git, parameterised SQL, no pickle, limits per person, one vote a day, JSON only", "gitleaks over every commit in CI, tests/test_api.py"],
        ["Performance", "Middle and 95th percentile, memory, database time", "artifacts/benchmarks.json"],
        ["Reliability", "Works offline, RFC 9457 errors, the last good site stays when a refresh fails, abstains when unsure", "API fuzzing and browser tests in CI, artifacts/gates.json"],
        ["Cost", "Free hosting; the optional LLM is off", "artifacts/benchmarks.json"],
        ["Maintainability", "Typed code and API, pinned packages, one file to start", "mypy and ruff in CI, START_APP.bat, docs/ARCHITECTURE.md"],
    ], "(auto, 1fr, 1fr)"))
    if bench:
        add("== Speed under load\n")
        names = {"market": "One market", "explain": "Why this answer", "screen": "Check your own prices"}
        add(table(["Request", "People at once", "Middle, ms", "95th percentile, ms", "Per second"],
                  [[names[n], people, r["p50_ms"], r["p95_ms"], r["per_second"]] for n, by in bench["routes"].items() for people, r in by.items()], "(1fr, auto, auto, auto, auto)"))
        add(f"{bench['requests_each']} requests each, one server process, asked from the same computer, so an internet connection adds its own delay and the askers share the processor. {esc(bench['machine'])}. "
            f"Ready in {bench['ready_seconds']} s; highest memory {bench['server_peak_mb']:.0f} MB; middle time of a database question over the whole onion history {bench['duckdb_query_ms']} ms. {esc(bench['cost_is'])}\n")
    add("== Release gates\n")
    if gates:
        add(table(["Gate", "Test", "Result", "Evidence"], [[g["id"], g["test"], g["result"], g["evidence"]] for g in gates["gates"]], "(auto, 1fr, auto, 1.6fr)"))
        add(f"Run by `deploy/gates.py` on commit {gates['git'][:7]}. Still open: {esc(gates['open'])}.\n")
    else:
        add("NOT RUN. `python deploy/gates.py` runs all six.\n")

    # ---- 9 domains
    add("= Domain coverage\n")
    add(table(["Domain", "Layer", "What MandiScreen does", "Where"], [
        ["Full-stack web", "L1-L2", "Typed API serving a PWA; same origin; offline cache", "server/, web/"],
        ["Data engineering", "L2", "Idempotent ingestion, DuckDB + Parquet, dataset registry with hashes", "pipeline/db.py, pipeline/datasets.py"],
        ["AI / ML", "L3", "Ensemble, calibration, conformal limits, SHAP", "pipeline/train_eval.py"],
        ["Time-series econometrics", "L3", "Variance screens, persistent-level residuals, event windows", "pipeline/features.py"],
        ["Unsupervised learning", "L3", "IsolationForest, KMeans/GMM sweep, HDBSCAN", "pipeline/train_eval.py"],
        ["MLOps", "L4", "Seeded runs, eval manifest, experiment tracking, model hashes", "artifacts/runs.jsonl, pipeline/runs.py"],
        ["Federated learning", "L4", "Simulation of federated averaging on real prices split by state: five states, four for carrot (no user-sent prices exist yet)", "pipeline/fl_sim.py"],
        ["Agentic AI", "L4", "Bounded case agent with verifier gate", "pipeline/agent.py"],
        ["GIS", "L1", "SVG map, cheapest nearby market after transport", "web/src/MapPage.tsx"],
        ["Cloud / DevOps", "L4", "Hugging Face static site live; Azure (Blob, Key Vault, Functions) and AWS (S3, SSM, Lambda) adapters, tested against stand-ins only; Docker; CI", "server/cloud.py, deploy/"],
        ["Security", "L2-L4", "Secret scan, input checks, limits per person, no pickle", "server/guard.py, CI"],
        ["Testing / QA", "all", "pytest, Hypothesis, Schemathesis, Playwright, load test, gates", "tests/"],
        ["Accessibility / i18n", "L1", "7 Indian languages, keyboard and screen-reader labels", "web/src/i18n/"],
    ], "(auto, auto, 1fr, auto)"))
    if flr:
        add("== Federated simulation result\n")
        add(table(["Setting", "Macro-F1", "Worst-state recall"], [[r.get("setting"), fmt(r.get("macro_f1")), fmt(r.get("worst_state_recall"))] for r in flr.get("results", [])]))
        add(f"{esc(flr.get('note', ''))}\n")

    # ---- 10 roadmap
    add("= Roadmap, risks and limitations\n")
    add(table(["Phase", "Scope", "Status"], [[k, v["name"], v["status"]] for k, v in status.get("phases", {}).items()], "(auto, 1fr, auto)"))
    add("""== Waiting for the owner
- A licence for MandiScreen's own code.
- A native speaker's check of the six translations.
- Cloudflare's two secrets, if the free site should collect votes. Until then only the server version can.
- An Azure or AWS account, if a real cloud copy is wanted; the adapters are tested against stand-ins only.

== Limitations and ethics
- No public ground truth for mandi collusion exists; detection metrics come from injected patterns.
- Low prices can come from quality, variety, glut or transport; guards and peer comparisons reduce but do not remove this.
- The tool never names anyone as guilty; it ranks markets for a closer look and explains why.
- The translations were written with AI and are not yet checked by native speakers.
- Markets that stopped reporting to the government feed, and most of Andhra Pradesh's potato and carrot, cannot be shown: there is no newer official price.
- With one kind of ring left out of training, the worst case is found far less often than the target (see the metrics table).
""")
    if manifest:
        add("= Appendix: reproducibility manifest\n")
        add(table(["Field", "Value"], [[k, json.dumps(v)[:120] if not isinstance(v, str) else v] for k, v in manifest.items() if k != "datasets"], "(auto, 1fr)"))

    src = "\n".join(parts)
    main = HERE / "main.typ"
    main.write_text(src, encoding="utf-8", newline="\n")
    typst.compile(str(main), output=str(OUT_PDF), root=str(HERE))
    return OUT_PDF


if __name__ == "__main__":
    out = build()
    print(f"wrote {out.relative_to(ROOT)} ({out.stat().st_size / 1024:.0f} KB)")
