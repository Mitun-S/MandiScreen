# How MandiScreen was tested

Written by `pipeline/readme_numbers.py` from the result files. No number here is typed by hand. Every measure for every crop and state is in the [model card](MODEL_CARD.md).

## The test

Nobody publishes a list of markets with proven rings. So we hid rings in real prices, the way a burglar alarm is tested with a staged break-in. **We planted these rings ourselves. This shows what MandiScreen can notice. It does not show that any real market is cheating.**

- The onion AI learned from 2014 to 2024 prices: 10,734 stretches of 25 reports from 227 markets.
- It was tested on 2025 and 2026 prices it had never seen: 2,642 stretches from 193 markets.
- A planted ring cuts price movement by 70% and shifts the price by 5%. Every planted price is rounded exactly like the real price it replaces.
- Numbers in brackets are 95% ranges, found by resampling whole markets.
- "Found" counts only "Worth a closer look". "Price not updated" is a separate label and is never counted as a find.

## Against simpler methods (onion)

| Method | Finds a ring that copies the market and pays less | Finds a ring that holds one price | Harmless changes wrongly flagged | Real prices flagged |
|---|---:|---:|---:|---:|
| Old method: only how much a price swings | 5% (4-6) | 20% (17-24) | 2% (1-2) | 2% (1-2) |
| First version: three fixed rules | 70% (68-73) | 45% (42-48) | 9% (8-11) | 5% (4-6) |
| **MandiScreen AI** | 95% (93-96) | 82% (80-85) | 5% (4-6) | 7% (5-8) |

Harmless changes are the same prices sent again (flagged 4%), a sudden drop (10%) and a rain shock (2%).

## All four crops

Each crop has its own AI, trained and tested on its own prices.

| Crop | Stretches tested | Rings found | Flags that were rings | Real prices flagged | Macro-F1 |
|---|---:|---:|---:|---:|---:|
| Onion | 2,642 | 82% (81-83) | 97% (96-97) | 7% | 0.85 |
| Tomato | 2,836 | 86% (85-87) | 97% (96-97) | 7% | 0.88 |
| Potato | 1,983 | 67% (66-69) | 97% (97-98) | 5% | 0.76 |
| Carrot | 2,072 | 82% (80-83) | 97% (97-98) | 5% | 0.86 |

Potato is the weakest. Cold-stored potato prices move slowly anyway, so a quiet ring looks much like an ordinary month.

## Weak, medium and strong rings (onion)

| Price movement cut by | Copies the market and pays less | Holds one price |
|---|---:|---:|
| 50% | 67% (64-70) | 52% (49-55) |
| 70% | 95% (93-96) | 82% (80-85) |
| 90% | 100% (99-100) | 95% (94-97) |

## A state it never saw (onion)

The AI was trained without one state, then tested on it.

| State | Stretches tested | Rings found | Flags that were rings | Macro-F1 |
|---|---:|---:|---:|---:|
| Andhra Pradesh | 1,998 | 65% | 94% | 0.81 |
| Karnataka | 9,945 | 74% | 90% | 0.84 |
| Kerala | 44,964 | 71% | 91% | 0.83 |
| Maharashtra | 36,027 | 77% | 91% | 0.86 |
| Telangana | 3,672 | 69% | 93% | 0.83 |

Tamil Nadu is not in this table. All its onion markets in the feed are farmers' markets, so they get the board check.

## A ring shape it never saw

One shape is left out of training, then looked for. The last three were never used for training at all.

| Shape | Onion | Tomato | Potato | Carrot |
|---|---:|---:|---:|---:|
| Copies the market and pays less | 13% | 32% | 19% | 44% |
| Holds one price | 84% | 85% | 68% | 79% |
| Sets a ceiling | 81% | 83% | 57% | 58% |
| Follows the market slowly | 63% | 80% | 47% | 71% |
| Buyers take turns to lead | 97% | 100% | 99% | 100% |
| Copies the neighbours days late | 38% | 47% | 19% | 46% |
| Moves only in fixed steps | 96% | 100% | 100% | 99% |

The first row is the biggest weakness: when the AI is not shown a ring that copies the market, it misses most of them. Copying days late is no longer a blind test, because its miss led us to add an input for it. A rule that would find more of the copying rings flagged too many real prices in some states, so it is switched off ([model card](MODEL_CARD.md)).

## Real prices, with nothing planted

How often the AI flags real onion prices, 2014 to 2026, in ordinary times and when there was an innocent reason to look odd:

| What was happening | Stretches | Flagged |
|---|---:|---:|
| Nothing special | 12,412 | 6% (5-7) |
| Far more onions than usual | 592 | 5% (4-7) |
| Far fewer onions than usual | 203 | 5% (2-9) |
| Heavy rain | 169 | 8% (4-12) |

The aim was under 6% in every state and crop. It was missed in 9 of them, most of all tomato in Andhra Pradesh (10%).

## Kurnool, 2021

On 11 August 2021 the secretary of Kurnool's market yard told [Deccan Chronicle](https://www.deccanchronicle.com/nation/in-other-news/100821/onion-traders-make-farmers-cry-in-kurnool.html) that traders usually collude to keep onion prices low. We retrained the AI without any Andhra Pradesh market and asked it about Kurnool. It did **not** flag Kurnool: the stretch covering that date scored 8 of 100 on the quiet meter, and a flag needs 95 (calibrated chance 0.01). Each market is compared with its own past, so a long-standing habit leaves little mark. That is why a flag means "ask first", and no flag does not mean "all clear".

## Farmers' market boards

A board counts as out of date when its price stood still for 4 reports or more while nearby boards moved 8% or more and left it behind. In 1,444 past cases, its next change went the way the others had gone 77% (74-79) of the time. For ordinary changes it is 58%.

## Sell today or wait

After an unusually low onion price, the price was higher 3 to 10 days later in 58% of 12,480 cases, against 28% on ordinary days. After an unusually high one, it was lower in 54% of 13,204 cases, against 28%. This is the past, not a forecast.

## Are the prices right?

We compared 1,816 onion prices with a second official source, the state market boards. 98.7% were the same.

| State | Compared | Same |
|---|---:|---:|
| Karnataka | 1,231 | 99.9% |
| Maharashtra | 412 | 96.8% |
| Telangana | 173 | 94.2% |

## What testing taught us

- **Our first test was too kind to us.** The planted prices were rounder than real ones, so they gave themselves away. Now they are rounded like the price they replace.
- **Names change.** `Yeola`, `Yeola APMC` and `APMC Yeola ` are one market. Joining raw names cuts histories into pieces.
- **Villages share names.** A map search put Sattur 420 km from where it is. Tamil Nadu positions now come from the [state's register](https://agrimark.tn.gov.in), checked against Wikipedia and GeoNames.
- **Small onions are a different product.** In Kerala they cost about three times as much as big ones, so they are never mixed.
- **Some "most common" prices are calculated.** At Pune the figure is exactly halfway between the lowest and highest price on nearly every day. We show those prices but don't judge them.

## Repeat it

`python pipeline/train_eval.py` (onion) and `python pipeline/train_multicrop.py` (the others) train and test again, with seed 42. The same code and data give the same prediction hash, printed in the model card. The settings were chosen on 2014 to 2024 prices only.
