# Model card: MandiScreen price screen, version 5

Written by `pipeline/model_card.py` from the result files. No number here is typed by hand.

## What it is for

It reads the wholesale prices a market reports and says whether the last 25 reports look unusual enough for a person to check. It covers onion, tomato, potato and carrot in Andhra Pradesh, Karnataka, Kerala, Maharashtra, Tamil Nadu and Telangana.

**It does not prove a cartel, name a trader or predict a price.** An ordinary cause (one large lot, a closed yard, a copied report) can look the same. Do not use it alone to act against anyone.

## How it was tested

No public list of proven rings exists, so planted ones are used: real prices are changed the way a buyers' ring would change them, and the screen has to find them. The AI learned from 2014-2024 prices. Prices of 2025 and 2026 were kept apart and scored after the settings were chosen. One decision came after that: leaving a rule switched off (see below).

|  | Onion | Tomato | Potato | Carrot |
|---|---:|---:|---:|---:|
| Windows of 25 reports learned from | 10,734 | 12,149 | 7,656 | 7,495 |
| Windows tested (2025-2026) | 2,642 | 2,836 | 1,983 | 2,072 |

## Results on 2025-2026

In brackets: 95% range from resampling whole markets.

| Measure | Onion | Tomato | Potato | Carrot |
|---|---:|---:|---:|---:|
| Macro-F1 | 0.853 (0.846-0.861) | 0.880 (0.871-0.888) | 0.764 (0.754-0.775) | 0.856 (0.846-0.866) |
| Rings found (recall) | 0.819 (0.808-0.830) | 0.860 (0.847-0.871) | 0.673 (0.656-0.690) | 0.817 (0.802-0.831) |
| Flags that were rings (precision) | 0.967 (0.962-0.972) | 0.969 (0.964-0.974) | 0.971 (0.965-0.976) | 0.974 (0.969-0.980) |
| Balanced accuracy | 0.882 | 0.902 | 0.816 | 0.887 |
| AUPRC | 0.978 (0.976-0.981) | 0.983 (0.979-0.986) | 0.967 (0.964-0.971) | 0.982 (0.979-0.985) |
| MCC | 0.726 (0.714-0.739) | 0.771 (0.756-0.787) | 0.598 (0.583-0.613) | 0.735 (0.717-0.751) |
| Calibration error (ECE) | 0.022 | 0.011 | 0.032 | 0.013 |
| Brier | 0.072 (0.068-0.075) | 0.061 (0.057-0.066) | 0.091 (0.086-0.095) | 0.068 (0.063-0.073) |
| Not sure (abstain rate) | 0.069 | 0.065 | 0.100 | 0.071 |
| Real prices flagged | 0.067 | 0.066 | 0.051 | 0.053 |
| Worst shape left out of training | 0.129 | 0.323 | 0.190 | 0.436 |
| Worst state left out of training (AUPRC) | 0.924 | 0.941 | 0.911 | 0.913 |

## Targets

Set in the engineering dossier before this version. A missed target is printed as missed.

| Target | Goal | Result |  |
|---|---:|---:|---:|
| Macro-F1, onion | at least 0.85 | 0.853 | met |
| Macro-F1, tomato | at least 0.85 | 0.880 | met |
| Macro-F1, potato | at least 0.75 | 0.764 | met |
| Rings found (recall), onion | at least 0.8 | 0.819 | met |
| Flags that were rings (precision), onion | at least 0.9 | 0.967 | met |
| Balanced accuracy, onion | at least 0.85 | 0.882 | met |
| AUPRC, onion | at least 0.95 | 0.978 | met |
| MCC, onion | at least 0.7 | 0.726 | met |
| Calibration error (ECE), onion | at most 0.03 | 0.022 | met |
| Brier, onion | at most 0.08 | 0.072 | met |
| Not sure (abstain rate), onion | at most 0.15 | 0.069 | met |
| Real prices flagged, onion | at most 0.08 | 0.067 | met |
| Worst shape left out of training, onion | at least 0.4 | 0.129 | **missed** |
| Worst state left out of training (AUPRC), onion | at least 0.88 | 0.924 | met |

## Shapes it never learned

Each planted shape is left out of training once, then looked for. The last three rows are shapes no version was trained on.

| Shape | Onion | Tomato | Potato | Carrot |
|---|---:|---:|---:|---:|
| ring1 left out | 12.9% | 32.3% | 19.0% | 43.6% |
| ring2 left out | 84.0% | 85.3% | 67.6% | 78.8% |
| ring3 left out | 81.5% | 82.5% | 56.9% | 57.5% |
| ring4 left out | 62.6% | 79.7% | 46.8% | 71.0% |
| ring5 | 96.8% | 99.7% | 99.1% | 99.8% |
| ring6 (it shaped one input, so not a blind test) | 37.7% | 47.4% | 18.6% | 45.6% |
| ring7 | 96.4% | 100.0% | 99.5% | 99.1% |

ring1 follows nearby markets at a discount, ring2 holds one price, ring3 sets a ceiling, ring4 follows slowly, ring5 rotates the leader, ring6 copies prices late, ring7 moves in steps.

## By state

Share of untouched 2025-2026 windows flagged. They should stay quiet; under 6% was the aim.

| State | Onion | Tomato | Potato | Carrot |
|---|---:|---:|---:|---:|
| Andhra Pradesh | 6.2% of 16 | 9.9% of 171 | 0.0% of 22 | no AI here |
| Karnataka | 8.9% of 203 | 6.7% of 387 | 5.1% of 216 | 4.3% of 256 |
| Kerala | 7.2% of 1,214 | 7.3% of 1,238 | 4.8% of 1,074 | 5.5% of 1,246 |
| Maharashtra | 6.1% of 1,133 | 4.5% of 815 | 5.8% of 554 | 5.6% of 432 |
| Tamil Nadu | no AI here | no AI here | no AI here | no AI here |
| Telangana | 2.6% of 76 | 7.6% of 225 | 6.8% of 117 | 5.1% of 138 |

Over 6%: onion in Andhra Pradesh (6.2% of 16), onion in Karnataka (8.9% of 203), onion in Kerala (7.2% of 1,214), onion in Maharashtra (6.1% of 1,133), tomato in Andhra Pradesh (9.9% of 171), tomato in Karnataka (6.7% of 387), tomato in Kerala (7.3% of 1,238), tomato in Telangana (7.6% of 225), potato in Telangana (6.8% of 117).

Macro-F1 in each state:

| State | Onion | Tomato | Potato | Carrot |
|---|---:|---:|---:|---:|
| Andhra Pradesh | 0.884 | 0.906 | 0.703 | - |
| Karnataka | 0.837 | 0.886 | 0.756 | 0.856 |
| Kerala | 0.839 | 0.859 | 0.769 | 0.839 |
| Maharashtra | 0.873 | 0.910 | 0.756 | 0.888 |
| Tamil Nadu | - | - | - | - |
| Telangana | 0.823 | 0.859 | 0.789 | 0.915 |

Where a state has too few wholesale markets, the app says "not sure" instead of using the AI: tomato: Tamil Nadu; potato: Andhra Pradesh, Tamil Nadu; carrot: Andhra Pradesh, Tamil Nadu. Tamil Nadu's onion markets are farmers' markets and get the board check.

## What changed since the version before

Earlier versions were scored on these years too; `artifacts/reports/evaluation_versions.json` keeps the results from version 4 on. Version 4 used less onion history and mixed two pairs of markets, so part of the difference is the data, not the model.

| Measure | Onion | Tomato | Potato | Carrot |
|---|---:|---:|---:|---:|
| Macro-F1 | 0.854 → 0.853 | 0.882 → 0.880 | 0.720 → 0.764 | 0.856 → 0.856 |
| Rings found (recall) | 0.820 → 0.819 | 0.865 → 0.860 | 0.594 → 0.673 | 0.817 → 0.817 |
| Flags that were rings (precision) | 0.968 → 0.967 | 0.967 → 0.969 | 0.980 → 0.971 | 0.974 → 0.974 |
| Balanced accuracy | 0.883 → 0.882 | 0.903 → 0.902 | 0.785 → 0.816 | 0.887 → 0.887 |
| AUPRC | 0.977 → 0.978 | 0.982 → 0.983 | 0.968 → 0.967 | 0.982 → 0.982 |
| MCC | 0.728 → 0.726 | 0.775 → 0.771 | 0.547 → 0.598 | 0.734 → 0.735 |
| Calibration error (ECE) | 0.022 → 0.022 | 0.014 → 0.011 | 0.030 → 0.032 | 0.011 → 0.013 |
| Brier | 0.071 → 0.072 | 0.062 → 0.061 | 0.089 → 0.091 | 0.067 → 0.068 |
| Not sure (abstain rate) | 0.075 → 0.069 | 0.067 → 0.065 | 0.124 → 0.100 | 0.054 → 0.071 |
| Real prices flagged | 0.056 → 0.067 | 0.068 → 0.066 | 0.027 → 0.051 | 0.053 → 0.053 |
| Worst shape left out of training | 0.087 → 0.129 | 0.370 → 0.323 | 0.164 → 0.190 | 0.519 → 0.436 |
| Worst state left out of training (AUPRC) | 0.919 → 0.924 | 0.942 → 0.941 | 0.903 → 0.911 | 0.930 → 0.913 |
| Windows tested | 486 → 2,642 | 2,894 → 2,836 | 2,031 → 1,983 | 2,126 → 2,072 |

Chosen on 2014-2024 prices only (`pipeline/experiments.py`, `artifacts/reports/experiments.json`):

- **Limits** come from the untouched windows of 2023 and 2024 instead of the last 6 or 12 months.
- **Tried and dropped:** potato storage-season inputs. They did not improve the result.

### A rule we tried and did not switch on

The rule flags a market when its gap to nearby markets stops moving. It learns nothing from planted rings. The condition for using it was set beforehand: real prices flagged under 6% in every state. On 2019-2024 it passed (at most 5.9%). On 2025-2026 it did not, so the app does not use it.

| With the rule | Onion | Tomato | Potato | Carrot |
|---|---:|---:|---:|---:|
| Most real prices flagged in a state, without it | 8.9% | 9.9% | 6.8% | 5.6% |
| Most real prices flagged in a state, with it | 9.4% | 11.7% | 6.8% | 7.0% |
| ring1 found when left out of training, without it | 12.9% | 32.3% | 19.0% | 43.6% |
| ring1 found when left out of training, with it | 52.3% | 80.4% | 49.8% | 78.9% |

The test years were scored with the rule on and with it off, so they were looked at more than once in this version. No other choice was made from them.

## Known limits

- Planted rings are not real rings. The result says how well known shapes are found, not how many cartels exist.
- A ring that kept prices low for years becomes the market's own normal. Kurnool in 2021 is not flagged.
- Potatoes from cold storage move slowly anyway, so a quiet ring looks like an ordinary month there.
- Prices come from the government feed. Karnataka's board does not answer GitHub's machines, so its arrivals can be days older than its prices.

## Repeat it

Seed 42, one thread, no shuffled splits, and the same processor instructions on every machine. `gh workflow run train.yml -f what=train` retrains all four crops on GitHub. The same code and data give the same prediction hash:

|  | Onion | Tomato | Potato | Carrot |
|---|---:|---:|---:|---:|
| Prediction hash | `6f5657f2eab5e6e3` | `7ee3a8717cfc0164` | `98846127dc880900` | `7d87cac969a982f3` |
