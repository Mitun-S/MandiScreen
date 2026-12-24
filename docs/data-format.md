# Data format

The pipeline writes these files to `web/public/data`. The website only reads them.

## index.json

```jsonc
{
  "asOf": "2026-12-12",
  "totals": { "rows": 79311, "names": 718, "markets": 386, "stopped": 9, "firstDate": "2008-05-14", "lastDate": "2026-12-12", "rejected": 67 },
  "states": [ { "id": "TN", "name": "Tamil Nadu", "lang": "ta", "markets": 178, "judged": 172, "thin": false } ],
  "quietLimit": 95,      // wholesale: the meter's limit, out of 100
  "boardLimit": 8,       // farmers' markets: percent nearby boards must have moved
  "needDays": 125,
  "markets": [ Market ]
}
```

## Market

One entry per market and onion type. A market that sells both big and small onions has two entries with the same `place`.

| Field | Meaning |
|---|---|
| `id` | `tn-vadavalli`, or `kl-palakkad-small` for small onion |
| `place` | id without the onion type, shared by both entries |
| `name`, `local` | English name, and the name in the state's own language (may be missing) |
| `state`, `district`, `districtLocal` | `TN` `KL` `KA` `AP` `TS` `MH`, the district, and the district in the state's own language |
| `kind` | `wholesale` or `farmers` (Uzhavar Sandhai, Rythu Bazar: officials set a price board) |
| `label` | What the market is called: `Uzhavar Sandhai`, `Rythu Bazar`, `Regulated market`, or missing |
| `onion` | `big` or `small` |
| `lat`, `lon`, `exact` | `exact: false` means the district town was used |
| `price`, `low`, `high`, `date`, `daysOld` | Latest price, rupees per 100 kg. `daysOld` counts from `asOf`; the app counts it again from today |
| `near`, `nearCount`, `nearKm` | Middle price of the nearest markets of the same kind that day, how many, and how far the farthest is |
| `gapPct`, `usualGapPct` | Today's gap to `near`, and this market's usual gap, in percent |
| `rank` | Share of earlier days when this market's gap was HIGHER than today. 0.95 = low for this market, 0.05 = high |
| `flag` | Wholesale: `look`, `repeat` (price not being updated), `normal`, `weak`. Farmers' markets: `stale`, `normal`, `weak` |
| `quiet` | Wholesale only. 0-100: quieter than this many out of 100 normal periods |
| `sameFor`, `drift` | Farmers' markets only. Reports in a row with the same price, and how far nearby prices have moved since, in percent. No `drift` when the board changed within its last 3 reports |
| `clues` | Wholesale, when judged: the numbers behind the verdict, each `[last 25 prices, usual here]`. `gap` (how much the gap to nearby prices moved, %), `moves` (its price changes when nearby ones are 100), `same` (reports equal to the one before, of 24), `level` (distance from nearby prices, %) |
| `borderline`, `guards` | `borderline: true`: close to the limit, no call either way. `guards`: why a quiet price was not flagged: `above_peers`, `thin_state`, `variety_mismatch` |
| `why` | Reason keys, strongest first. `steady` `still` `low` `high` `normal` `repeat` for wholesale, `same` `up` `down` `updated` for boards, when weak: `days` (not enough of its own prices yet), `alone` (too few nearby markets on the same days), `rare` (reports too rarely), `middle` (sends the middle of a wide range) |
| `repeats` | How many of the last 25 prices equal the one before |
| `rain14` | Rain in mm over the 14 days up to the latest price (may be missing) |
| `arrivals` | `{t, date, usual}`: official arrivals that day in tonnes, and the usual for this month in 2014-2024. Only where a state publishes them |
| `need` | On weak markets: days of prices needed before we judge |
| `days`, `first` | Days of prices we hold, and the first day |
| `block` | `{from, to}` of the 25 prices that were judged (missing when weak). When the market's newest price is over 60 days later, that verdict is out of date, so the market is weak with `rare` or `alone` |
| `past` | Earlier quiet periods: `[{from, to}]` |

Only markets with a price in the last 30 days are here. The rest are in `stopped/<crop>.json`.

## stopped/&lt;crop&gt;.json

`{ "asOf", "crop", "markets": [...] }`: markets with no price for over 30 days, with their last `price` and `date`, position and names, and no verdict. The app loads this file only when someone searches for such a market or opens an old link, says when it stopped, and shows the nearest markets that still report. They have no `series` file. A market that reports again returns to the main list at the next refresh (`pipeline/archive.py`).

## coverage.json

4 crops x 6 states, counted from the published pages by `pipeline/coverage.py`: `{ crop, state, live, fresh, judged, notYet: {reason: n}, stopped, newest }`.

## series/&lt;id&gt;.json

`{ "d": ["2026-06-13", ...], "p": [2400, ...], "n": [2500, null, ...] }`: dates, price, nearby price.

## example.json

The "plant a ring" demo. Real prices from one market, and the same prices after each change.

```jsonc
{ "market": "Lasalgaon", "state": "MH", "d": [...25 dates], "near": [...25],
  "cases": { "real": Case, "ring1": Case, "ring2": Case, "resent": Case }, "oldLimit": 95 }
// Case: { "p": [...25], "quiet": 41, "old": 22, "flag": "normal" }   quiet and old are both 0-100
```

## validation.json

Written by `pipeline/train_eval.py` (`_app_validation`). Only "Worth a closer look" counts as a find.

Every rate is `{ "v": 0.93, "lo": 0.89, "hi": 0.97 }` (0-1, with the 95% range).

```jsonc
{
  "blocks": 1011, "markets": 133, "states": 5, "limit": 95,
  // ring1 copies the market at a discount, ring2 holds one price. innocent = harmless look-alikes wrongly marked "look". real = untouched real periods marked "look".
  "methods": [ { "id": "old" | "rule" | "ai", "ring1": Rate, "ring2": Rate, "innocent": Rate, "real": Rate } ],
  // the 2025-2026 test windows, split by state
  "byState": [ { "state": "KL", "blocks": 3318, "markets": 72, "ring1": Rate, "ring2": Rate, "innocent": Rate } ],
  // the AI trained WITHOUT a state, then tested on it: lowest and highest over the states (from eval_report.json, leave_one_state_out)
  "newState": { "states": 5, "ringsFound": [0.65, 0.70], "flagsRight": [0.91, 0.95] },
  // rings that cut price movement by 50%, 70% and 90%
  "strength": { "weak": { "ring1": Rate, "ring2": Rate }, "medium": {...}, "strong": {...} },
  // each kind of ring, spotted by an AI that was NOT trained on that kind. ring3 = a ceiling, ring4 = follows the market slowly
  "newRing": { "ring1": Rate, "ring2": Rate, "ring3": Rate, "ring4": Rate },
  // farmers' markets: when a board fell out of date, how often its next change went the way nearby boards had gone
  // ordinary = the same share for changes that followed no warning
  "boards": { "markets": 182, "reports": 35133, "episodes": 474, "right": Rate, "ordinary": 0.59 },
  // the onion AI's results, in the same shape as `ai` in crops/available.json
  "ai": { "blocks": 2642, "ringsFound": Rate, "flagsRight": Rate, "macroF1": Rate, "byState": [...], "thin": [] },
  // our prices against a second official source
  "crossCheck": { "compared": 1696, "same": 0.985, "markets": 99, "sources": [...] },
  // what the AI relies on, shares add to 1
  "clues": [ { "k": "steady" | "still" | "low" | "follow" | "other", "share": 0.38 } ],
  // "Sell today or wait?": n unusual days; better = how often the first price 3-10 days later moved the expected way
  // (higher after a low day, lower after a high day); median = the median change in %; ordinary = that share on ordinary days
  "next": { "low": { "n": 2717, "better": 1727, "median": 7.5, "ordinary": 0.33 }, "high": {...}, "ahead": [3, 10] },
  // a real-world test (pipeline/train_eval.py, real_world.kurnool_2021): a public claim, and what the AI said about that market and time
  // when trained without the market's state. block = the 25-report stretch containing the claim date, score 0-100.
  "case": { "market": "Kurnool", "claim": { "date": "2021-08-11", "source": "Deccan Chronicle", "url": "..." },
            "trainedWithout": "AP", "flagged": false, "block": { "from": "2021-07-26", "to": "2021-09-14", "score": 48.3, "label": "normal" } }
}
```

## crops/&lt;crop&gt;.json and crops/available.json

Tomato, potato and carrot, written by `pipeline/crop_publish.py`: after training (`pipeline/train_multicrop.py`) and on every
refresh without training (`pipeline/publish_crops.py`, which uses the saved models in `data/model/<crop>/`). Each file has the
same shape as index.json, plus `"crop"`, `"source"` and `"needDays"`. Market ids start with the crop (`tomato-ka-kadur`) and
`onion` holds the crop's name. Each crop has its own model, trained on its own 2014-2024 prices; the onion model is never used.

- Wholesale markets: `flag`, `why`, `quiet`, `repeats` (copied prices in the judged 25), `block` and `past` (earlier flagged
  stretches) from the crop's model, exactly as for onion. `borderline: true` when the score sits between the 10% and 5% limits,
  and `guards` when a "look" was turned into "normal" (`above_peers`, or `thin_state`: the state has too few wholesale
  markets for its own limit, so the screen abstains there).
- `why: ["middle"]` with `flag: "weak"`: in the last year most of its prices were the exact middle of a wide range, so they are shown but not judged. The same rule holds for onion.
- Farmers' markets: the price-board check (`sameFor`, `drift`), or `why: ["days"]` with `need` until 40 reports.
- A market with no price for more than 30 days before the crop's newest price is not here but in `stopped/<crop>.json`.
- `next` ("Sell today or wait?") after 5 past cases; `rank` and `usualGapPct` after 30 earlier days.

Their price series are `series/<crop>-<place>.json`: the last year, or the last 180 reports when a market reports rarely.
`available.json` lists the crops the app offers. Each entry has `markets`, `judged`, `rows`, `asOf`, `first`, `check` (the crop's
own board and sell-or-wait validation) and `ai`, the crop model's results on locked 2025-2026 prices it never saw
(`ringsFound`, `flagsRight`, `macroF1` with 95% ranges, `realFlagged`, `byState`, `thin`), copied from
`data/model/multicrop_eval_report.json`.

## facts/&lt;crop&gt;.json

What the saved model saw for each judged market, so the server can explain a verdict without the raw data. `model` is the sha256 of
the model's `stack.json`, `features` the names, `thin` the states with a stricter limit, and `markets.<id>` holds `to` (last day
judged), `p` (the score), `top` (the strongest reasons as `[feature, weight]`), `x` (the numbers the model read) and `variety` when
the market sells another variety than its neighbours. The app does not load these files.

## alerts.json

What changed in the last 7 days, newest first, written by `pipeline/alerts.py`: `{"made", "days", "jump", "alerts": [...]}`. Each alert has
`market`, `crop`, `kind`, `date`, `price` and `found` (the day it was noticed). `kind` is `look` (now flagged), `cleared` (no longer flagged),
`jump` (30% or more within 7 days, with `was` and `change`) or `stopped`.

## cases.json

One case per flagged market, by `pipeline/agent.py`: `{"made", "cases": [...]}`. `checks` are the ordinary explanations looked at first: `old`
(old price), `side` (dearer than its neighbours), `rain`, `glut`, `around` (others in the state look the same). `found` is `explains`, `open` or
`unknown` (no data). `next` is `wait`, `receipts`, `ask` or `data`. `text` is for the owner; `writer` says what wrote it, `log` how.

## The typed API

`server/site.py` describes every route, request and reply of `/api/v1` at `/schema/openapi.json`. Errors are
`application/problem+json` with `title`, `status`, `detail`.

## /api/feedback

The anonymous "Was this useful?" answers (`web/functions/api/feedback.ts`, Cloudflare KV).
`POST {"market": "tn-kangayam", "useful": true}` stores one vote: only the day, yes or no, and the market. A market we do not
publish gets 404. One vote per person, market and day counts: a one-way hash of the address is kept for two days, then deleted.
`GET` answers `{"yes": 12, "no": 3, "markets": 9, "since": "2026-12-17"}`, kept for five minutes.

## Links

`#/` onion, `#/tomato` a crop, `#/market/<id>` a market, `#/map`, `#/map/tomato`, `#/how`. Links from before the markets were joined still open.

## states.json

State outlines from Natural Earth (public domain): `{ "states": [ { "id": "TN", "name": "Tamil Nadu", "rings": [ [[lon, lat], ...] ] } ] }`
