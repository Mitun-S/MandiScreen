# MandiScreen v4 evaluation (SEED = 42)

Prediction hash `6f5657f2eab5e6e3`. Labels are planted rings in real prices; see `label_provenance`.

## Locked 2025-2026 holdout (per-state conformal limits)

| Metric | Value | 95% CI (market bootstrap) |
|---|---:|---|
| Macro-F1 | 0.8529 | 0.8459 to 0.8606 |
| Weighted-F1 | 0.8643 | 0.8575 to 0.8715 |
| Critical recall | 0.8193 | 0.808 to 0.8303 |
| Critical precision | 0.9669 | 0.9619 to 0.9721 |
| Accuracy | 0.8608 | 0.8536 to 0.8684 |
| MCC | 0.7256 | 0.7136 to 0.7389 |
| AUPRC | 0.9782 | 0.976 to 0.9805 |
| ROC-AUC | 0.9609 | 0.9572 to 0.9646 |
| Brier | 0.0718 | 0.0683 to 0.0749 |
| ECE | 0.02219 | |
| Abstain (borderline) rate | 0.0691 | |

Out-of-fold with nested selection: Macro-F1 0.8401, critical recall 0.7048 (selection optimism 0.0).

## Against simpler screens (paired)

| Baseline | Its AUPRC | AUPRC gain (95% CI) | McNemar p |
|---|---:|---|---:|
| lightgbm_only | 0.9793 | -0.0011 (-0.0016 to -0.0007) | 0.011532 |
| logistic_screens | 0.946 | 0.0323 (0.0275 to 0.0373) | 0.100007 |
| isolation_forest_novelty | 0.8756 | 0.1027 (0.0935 to 0.1112) | 0.0 |
| isolation_forest_unsupervised | 0.8156 | 0.1626 (0.1512 to 0.173) | 0.0 |
| variance_screen_old | 0.8628 | 0.1154 (0.1096 to 0.1212) | 0.0 |
| rule_screen | 0.916 | 0.0622 (0.0572 to 0.0675) | 0.0 |
| ensemble_global_threshold_v3 | 0.9782 | 0.0 (0.0 to 0.0) | 0.126523 |

## Unseen ring shapes

| Family | Recall at deployed limit | AUPRC |
|---|---:|---:|
| ring5 (never trained, blind) | 0.9678 | 0.973 |
| ring6 (never trained; informed the lead-lag feature) | 0.3766 | 0.5192 |
| ring7 (never trained, blind) | 0.9644 | 0.9693 |
| ring1 (left out of training) | 0.1289 | 0.5592 |
| ring2 (left out of training) | 0.8395 | 0.9056 |
| ring3 (left out of training) | 0.8149 | 0.811 |
| ring4 (left out of training) | 0.6257 | 0.5629 |

## Real-world checks

- Untouched 2025-2026 blocks flagged: 0.067 (v3 single threshold: 0.0678).
- Kurnool 2021 (trained without AP): flagged False, peak prob 0.1024.
- Shift: adversarial AUC 0.8668. The fixed-recipe holdout plants every ring at full length (start day 0) with a 5% discount and has no 'calm' look-alikes, while training draws 2-10% discounts, 40% late starts and calm look-alikes. Scoring the same holdout markets with the training recipe gives Macro-F1 0.8386 and critical recall 0.7072 versus 0.8529 / 0.8193 on the fixed recipe and 0.8401 / 0.7048 out-of-fold; the rest of the gap is era shift in untouched prices (adversarial AUC 0.8668 with era-coded controls such as season, 0.6415 on price-behaviour features only).

## Failure cases

1. **Kurnool APMC (Aug 2021): chronic low price not flagged**: peak prob 0.1024, flagged False. A ring that keeps prices low for years becomes the market's own baseline; without auction bids the level screen cannot separate it from quality or transport discounts.
2. **Weak follow-and-discount ring missed (mh-mangal-wedha)**: calibrated prob 0.006, label normal. Halving the market's own swings stays inside normal day-to-day noise of thin markets with few peers.
3. **Highest-scoring untouched block (mh-lasalgaon-vinchur, 2026-09-17)**: calibrated prob 0.993, label look. Flat prices during closures, festivals or a single dominant lot look like rigidity; field review decides.

- India has no statutory MSP for onion; DGFT/MoF export-duty, MEP and ban periods are used as controls instead.
- eNAM status stays unknown until the official eNAM mandi list is provided.

## Multi-Crop Verified Evaluation (trained 2014–2024 → locked 2025–2026 holdout; full government-feed history for every crop)

| Crop | Markets (Judged) | Holdout Macro-F1 | Weighted-F1 | Critical Recall | AUPRC | MCC | ECE ↓ | Silhouette | ONNX Parity |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **Tomato** | 378 (366) | 0.8800 | 0.8904 | 0.8597 | 0.9825 | 0.7715 | 0.01085 | 0.2338 | `True` |
| **Potato** | 309 (293) | 0.7645 | 0.7747 | 0.6730 | 0.9673 | 0.5979 | 0.03226 | 0.2097 | `True` |
| **Carrot** | 291 (276) | 0.8563 | 0.8671 | 0.8169 | 0.9820 | 0.7348 | 0.01298 | 0.2247 | `True` |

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
