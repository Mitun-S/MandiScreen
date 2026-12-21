# MandiScreen v4 evaluation (SEED = 42)

Prediction hash `a27c7201f54b13ec`. Labels are planted rings in real prices; see `label_provenance`.

## Locked 2025-2026 holdout (per-state conformal limits)

| Metric | Value | 95% CI (market bootstrap) |
|---|---:|---|
| Macro-F1 | 0.854 | 0.8385 to 0.8684 |
| Weighted-F1 | 0.8652 | 0.8499 to 0.8794 |
| Critical recall | 0.82 | 0.7931 to 0.8445 |
| Critical precision | 0.9678 | 0.9587 to 0.9764 |
| Accuracy | 0.8618 | 0.8458 to 0.8766 |
| MCC | 0.7278 | 0.7032 to 0.7518 |
| AUPRC | 0.9769 | 0.9726 to 0.9811 |
| ROC-AUC | 0.9606 | 0.9537 to 0.9673 |
| Brier | 0.0706 | 0.0642 to 0.0769 |
| ECE | 0.02177 | |
| Abstain (borderline) rate | 0.0754 | |

Out-of-fold with nested selection: Macro-F1 0.8028, critical recall 0.6184 (selection optimism 0.0).

## Against simpler screens (paired)

| Baseline | Its AUPRC | AUPRC gain (95% CI) | McNemar p |
|---|---:|---|---:|
| lightgbm_only | 0.9785 | -0.0016 (-0.0029 to -0.0003) | 0.0 |
| logistic_screens | 0.9506 | 0.0264 (0.0196 to 0.0331) | 0.926381 |
| isolation_forest_novelty | 0.8764 | 0.1005 (0.0868 to 0.1127) | 0.0 |
| isolation_forest_unsupervised | 0.8224 | 0.1545 (0.1367 to 0.1686) | 0.0 |
| variance_screen_old | 0.8494 | 0.1275 (0.1157 to 0.1376) | 0.0 |
| rule_screen | 0.9216 | 0.0553 (0.0485 to 0.0619) | 0.0 |
| ensemble_global_threshold_v3 | 0.9769 | 0.0 (0.0 to 0.0) | 0.0 |

## Unseen ring shapes

| Family | Recall at deployed limit | AUPRC |
|---|---:|---:|
| ring5 (never trained, blind) | 0.9877 | 0.9787 |
| ring6 (never trained; informed the lead-lag feature) | 0.358 | 0.5095 |
| ring7 (never trained, blind) | 0.9897 | 0.9708 |
| ring1 (left out of training) | 0.0871 | 0.5569 |
| ring2 (left out of training) | 0.845 | 0.8933 |
| ring3 (left out of training) | 0.8025 | 0.7888 |
| ring4 (left out of training) | 0.6461 | 0.5148 |

## Real-world checks

- Untouched 2025-2026 blocks flagged: 0.0556 (v3 single threshold: 0.0864).
- Kurnool 2021 (trained without AP): flagged False, peak prob 0.2675.
- Shift: adversarial AUC 0.9777. The fixed-recipe holdout plants every ring at full length (start day 0) with a 5% discount and has no 'calm' look-alikes, while training draws 2-10% discounts, 40% late starts and calm look-alikes. Scoring the same holdout markets with the training recipe gives Macro-F1 0.8398 and critical recall 0.7027 versus 0.854 / 0.82 on the fixed recipe and 0.8028 / 0.6184 out-of-fold; the rest of the gap is era shift in untouched prices (adversarial AUC 0.9777 with era-coded controls such as season and policy period, 0.7164 on price-behaviour features only).

## Failure cases

1. **Kurnool APMC (Aug 2021): chronic low price not flagged**: peak prob 0.2675, flagged False. A ring that keeps prices low for years becomes the market's own baseline; without auction bids the level screen cannot separate it from quality or transport discounts.
2. **Weak follow-and-discount ring missed (ka-davangere)**: calibrated prob 0.007, label normal. Halving the market's own swings stays inside normal day-to-day noise of thin markets with few peers.
3. **Highest-scoring untouched block (mh-lasalgaon-vinchur, 2026-09-08)**: calibrated prob 0.997, label look. Flat prices during closures, festivals or a single dominant lot look like rigidity; field review decides.

- India has no statutory MSP for onion; DGFT/MoF export-duty, MEP and ban periods are used as controls instead.
- eNAM status stays unknown until the official eNAM mandi list is provided.

## Multi-Crop Verified Evaluation (trained 2014–2024 → locked 2025–2026 holdout; full government-feed history for every crop)

| Crop | Markets (Judged) | Holdout Macro-F1 | Weighted-F1 | Critical Recall | AUPRC | MCC | ECE ↓ | Silhouette | ONNX Parity |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **Tomato** | 553 (366) | 0.8822 | 0.8926 | 0.8649 | 0.9819 | 0.7746 | 0.01353 | 0.2417 | `True` |
| **Potato** | 469 (294) | 0.7200 | 0.7267 | 0.5944 | 0.9681 | 0.5475 | 0.02961 | 0.2251 | `True` |
| **Carrot** | 425 (277) | 0.8561 | 0.8670 | 0.8173 | 0.9819 | 0.7341 | 0.01140 | 0.2253 | `True` |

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
