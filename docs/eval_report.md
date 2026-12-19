# MandiScreen v3 — Deterministic Evaluation Report (`SEED = 42`)

- **Prediction SHA-256 prefix:** `2265edfc2e4e0b26`
- **Splits:** `GroupKFold(market)` + `TimeSeriesSplit` + `LeaveOneGroupOut(state)` — **locked 2025–2026 holdout untouched until final table**
- **Causal Baseline:** Strictly trailing past blocks only (zero future look-ahead)
- **Optuna Best GroupKFold AUPRC:** `0.9308` (24 trials, `TPESampler(seed=42)` + `MedianPruner`)

## Mandatory Metrics Table — Locked Holdout (2025–2026)

| Metric | Ensemble (Calibrated) | Ensemble (Raw) | LightGBM Only | IsolationForest (Unsupervised) |
|---|---:|---:|---:|---:|
| **@Recall (Macro)** | 0.8807 | 0.8687 | 0.8751 | 0.7108 |
| **@Recall (Critical / Ring)** | 0.8395 | 0.7945 | 0.8305 | 0.8125 |
| **@Precision (Macro)** | 0.8486 | 0.8309 | 0.8423 | 0.7125 |
| **@Precision (Critical / Ring)** | 0.9555 | 0.9653 | 0.9539 | 0.8061 |
| **@Macro-F1** | 0.8579 | 0.8364 | 0.8512 | 0.7116 |
| **@Weighted-F1** | 0.8698 | 0.8481 | 0.8634 | 0.7442 |
| **@Accuracy** | 0.8669 | 0.8440 | 0.8603 | 0.7447 |
| **@Balanced (Weighted) Accuracy** | 0.8807 | 0.8687 | 0.8751 | 0.7108 |
| **@MCC** | 0.7286 | 0.6985 | 0.7167 | 0.4233 |
| **@AUPRC** | 0.9739 | 0.9752 | 0.9745 | 0.8616 |
| **@ECE (Calibration Error ↓)** | 0.02477 | 0.06419 | 0.01950 | 0.08077 |
| **Silhouette Score (KMeans k=2)** | **0.2177** | — | — | DB=1.6267 |
| **CPU Latency (Python, ms/item)** | 0.3864 | — | ONNX: `712.4 KB` | parity `1e-07` |
| **RAM Peak (MB)** | 254.2 (py) / 540.1 (RSS) | — | — | — |

## Leave-One-Ring-Type-Out (Unseen Collusion Shapes)

| Unseen Ring | LightGBM-Only Recall | Hybrid (+ IsolationForest) Recall | AUPRC |
|---|---:|---:|---:|
| `ring1` | 0.2435 | **0.3128** | 0.6399 |
| `ring2` | 0.8861 | **0.9060** | 0.9108 |
| `ring3` | 0.8086 | **0.8498** | 0.7834 |
| `ring4` | 0.6934 | **0.6934** | 0.5391 |

## Leave-One-State-Out (`LeaveOneGroupOut`)

| State | Rows | Macro-F1 | Balanced Acc | AUPRC | MCC |
|---|---:|---:|---:|---:|---:|
| AP | 1197 | 0.8032 | 0.7976 | 0.9182 | 0.6413 |
| KA | 6057 | 0.7971 | 0.7919 | 0.9060 | 0.6243 |
| KL | 25731 | 0.8060 | 0.8006 | 0.9094 | 0.6384 |
| MH | 21978 | 0.8127 | 0.8064 | 0.9403 | 0.6667 |
| TS | 3150 | 0.8052 | 0.7994 | 0.9314 | 0.6541 |

## Top SHAP Feature Groups

- **variance_compression:** `53.4%`
- **shape_rigidity:** `27.9%`
- **comovement:** `3.6%`
- **persistent_level:** `9.0%`
- **controls:** `6.0%`

## 3 Explicit Failure Cases

1. **Kurnool APMC (Aug 2021 — Chronic Low-Price Blind Spot)** (`ap-kurnool`, `2021-06 to 2021-10`): peak_prob=0.3328, flagged=False — *When traders collude persistently over years, a market's own trailing baseline already reflects suppressed dynamics. Cross-market persistent_gap_mean partially surfaces it, but without trade-lot auction bids, chronic level suppression remains hard to separate from quality/transport discounts.*
2. **Weak Variance-Compression Miss (ka-davangere, 2025-26 Holdout)** (`ka-davangere`, `50% damping, 5% discount (ring1_weak)`): calibrated_prob=0.006 < threshold=0.785 (FN) — *Subtle 50% variance compression stays within normal day-to-day volatility of thin wholesale mandis with small peer sets; raising sensitivity further creates excessive false alarms on normal markets.*
3. **Possible Variety/Grade Mismatch (Anchal, KL)** (`kl-anchal-small`, `2026-12-14`): price=₹9800/qtl, variety_mismatch=True — *Kerala Agmarknet feeds often label both shallots and medium onions ambiguously as 'Onion'. Without variety-grade standardization at mandi entry, cross-market gap checks can mistake product differences for suspicious discounting — now explicitly tagged with a variety_mismatch guard.*

## Data Honesty Notes
- India has no statutory MSP for onion; verified DGFT/MoF export-duty/MEP/ban policy regimes used instead.
- eNAM status left NULL/unverified until linked to official eNAM mandi directory.

## Multi-Crop Verified Evaluation (2023–2024 Train → Locked 2025–2026 Holdout)

| Crop | Markets (Judged) | Holdout Macro-F1 | Weighted-F1 | Critical Recall | AUPRC | MCC | ECE ↓ | Silhouette | ONNX Parity |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **Tomato** | 491 (383) | 0.8750 | 0.8860 | 0.8604 | 0.9749 | 0.7598 | 0.02048 | 0.2375 | `True` |
| **Potato** | 407 (304) | 0.7175 | 0.7250 | 0.5994 | 0.9563 | 0.5346 | 0.05601 | 0.2156 | `True` |

### Carrot — Verified State-Level Daily Panel (`state_aggregate`, NOT individual mandis)
- **Source:** Kaggle CC BY 4.0 (manishchopraa/indian-agriculture-dataset-2022-2026)
- **Rows:** `6693` state-days across **6 states** (`2022-01-01` → `2026-07-02`), 100% arrivals & modal price.
- **Median cross-state price spread:** `115.4%`

| State | Days | Median Price (₹/qtl) | Latest Price | Mean Arrivals (MT) | Price CV | Log Arr–Price Corr | 3σ Anomaly Days |
|---|---:|---:|---:|---:|---:|---:|---:|
| AP (Andhra Pradesh) | 30 | ₹4000 | ₹2500 | 0.6 | 0.2516 | 0.2815 | 0 |
| KA (Karnataka) | 1498 | ₹3269 | ₹4417 | 78.1 | 0.3479 | 0.1502 | 25 |
| KL (Kerala) | 1521 | ₹5606 | ₹6886 | 263.7 | 0.7963 | 0.1102 | 36 |
| MH (Maharashtra) | 1510 | ₹2044 | ₹2197 | 300.7 | 0.2775 | -0.263 | 31 |
| TN (Tamil Nadu) | 614 | ₹5550 | ₹6408 | 32.8 | 0.3367 | 0.5194 | 20 |
| TS (Telangana) | 1520 | ₹2327 | ₹2587 | 256.4 | 0.4277 | -0.2856 | 42 |
