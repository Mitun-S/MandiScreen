# MandiScreen v4 evaluation (SEED = 42)

Prediction hash `2265edfc2e4e0b26`. Labels are planted rings in real prices; see `label_provenance`.

## Locked 2025-2026 holdout (per-state conformal limits)

| Metric | Value | 95% CI (market bootstrap) |
|---|---:|---|
| Macro-F1 | 0.8272 | 0.808 to 0.8445 |
| Weighted-F1 | 0.8395 | 0.82 to 0.8566 |
| Critical recall | 0.7858 | 0.7529 to 0.8156 |
| Critical precision | 0.9595 | 0.9486 to 0.9698 |
| Accuracy | 0.835 | 0.8148 to 0.8531 |
| MCC | 0.6811 | 0.651 to 0.7084 |
| AUPRC | 0.9739 | 0.969 to 0.9788 |
| ROC-AUC | 0.9555 | 0.9476 to 0.9631 |
| Brier | 0.0753 | 0.0686 to 0.0821 |
| ECE | 0.02477 | |
| Abstain (borderline) rate | 0.0957 | |

Out-of-fold with nested selection: Macro-F1 0.7772, critical recall 0.5705 (selection optimism 0.0003).

## Against simpler screens (paired)

| Baseline | Its AUPRC | AUPRC gain (95% CI) | McNemar p |
|---|---:|---|---:|
| lightgbm_only | 0.9745 | -0.0006 (-0.0019 to 0.0008) | 0.0 |
| logistic_screens | 0.9505 | 0.0235 (0.017 to 0.0304) | 1.2e-05 |
| isolation_forest_novelty | 0.8616 | 0.1123 (0.098 to 0.125) | 0.0 |
| isolation_forest_unsupervised | 0.8 | 0.1739 (0.1569 to 0.1886) | 0.0 |
| variance_screen_old | 0.8494 | 0.1245 (0.1133 to 0.1345) | 0.0 |
| rule_screen | 0.9216 | 0.0523 (0.0454 to 0.0594) | 0.0 |
| ensemble_global_threshold_v3 | 0.9739 | 0.0 (0.0 to 0.0) | 0.0 |

## Unseen ring shapes

| Family | Recall at deployed limit | AUPRC |
|---|---:|---:|
| ring5 (never trained) | 0.9753 | 0.9683 |
| ring6 (never trained) | 0.1111 | 0.3221 |
| ring1 (left out of training) | 0.2442 | 0.6399 |
| ring2 (left out of training) | 0.8834 | 0.9108 |
| ring3 (left out of training) | 0.786 | 0.7834 |
| ring4 (left out of training) | 0.716 | 0.5391 |

## Real-world checks

- Untouched 2025-2026 blocks flagged: 0.0905 (v3 single threshold: 0.107).
- Kurnool 2021 (trained without AP): flagged False, peak prob 0.3328.
- Shift: adversarial AUC 0.9773. The fixed-recipe holdout plants every ring at full length (start day 0) with a 5% discount and has no 'calm' look-alikes, while training draws 2-10% discounts, 40% late starts and calm look-alikes. Scoring the same holdout markets with the training recipe gives Macro-F1 0.8147 and critical recall 0.6667 versus 0.8272 / 0.7858 on the fixed recipe and 0.7775 / 0.5705 out-of-fold; the rest of the gap is era shift in untouched prices (adversarial AUC 0.9773 with era-coded controls such as season and policy period, 0.7161 on price-behaviour features only).

## Failure cases

1. **Kurnool APMC (Aug 2021): chronic low price not flagged**: peak prob 0.3328, flagged False. A ring that keeps prices low for years becomes the market's own baseline; without auction bids the level screen cannot separate it from quality or transport discounts.
2. **Weak follow-and-discount ring missed (ka-davangere)**: calibrated prob 0.006, label normal. Halving the market's own swings stays inside normal day-to-day noise of thin markets with few peers.
3. **Highest-scoring untouched block (mh-lasalgaon-vinchur, 2026-09-08)**: calibrated prob 0.993, label look. Flat prices during closures, festivals or a single dominant lot look like rigidity; field review decides.

- India has no statutory MSP for onion; DGFT/MoF export-duty, MEP and ban periods are used as controls instead.
- eNAM status stays unknown until the official eNAM mandi list is provided.

## Multi-Crop Verified Evaluation (2023–2024 Train → Locked 2025–2026 Holdout)

| Crop | Markets (Judged) | Holdout Macro-F1 | Weighted-F1 | Critical Recall | AUPRC | MCC | ECE ↓ | Silhouette | ONNX Parity |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **Tomato** | 491 (383) | 0.8587 | 0.8698 | 0.8269 | 0.9749 | 0.7357 | 0.02048 | 0.2375 | `True` |
| **Potato** | 407 (304) | 0.6818 | 0.6856 | 0.5381 | 0.9563 | 0.4970 | 0.05601 | 0.2156 | `True` |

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
