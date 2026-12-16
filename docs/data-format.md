# Data format

The pipeline writes these files to `web/public/data`. The website only reads them.

## index.json

```jsonc
{
  "asOf": "2026-12-12",
  "totals": { "rows": 79311, "names": 718, "markets": 386, "firstDate": "2008-05-14", "lastDate": "2026-12-12", "rejected": 67 },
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
| `price`, `low`, `high`, `date`, `daysOld` | Latest price, rupees per 100 kg |
| `near`, `nearCount`, `nearKm` | Middle price of the nearest markets of the same kind that day, how many, and how far the farthest is |
| `gapPct`, `usualGapPct` | Today's gap to `near`, and this market's usual gap, in percent |
| `rank` | Share of earlier days when this market's gap was HIGHER than today. 0.95 = low for this market, 0.05 = high |
| `flag` | Wholesale: `look`, `repeat` (price not being updated), `normal`, `weak`. Farmers' markets: `stale`, `normal`, `weak` |
| `quiet` | Wholesale only. 0-100: quieter than this many out of 100 normal periods |
| `sameFor`, `drift` | Farmers' markets only. Reports in a row with the same price, and how far nearby prices have moved since, in percent. No `drift` when the board changed within its last 3 reports |
| `why` | Reason keys, strongest first. `steady` `still` `low` `high` `normal` `repeat` for wholesale, `same` `up` `down` `updated` for boards, `days` `middle` `stopped` when weak |
| `repeats` | How many of the last 25 prices equal the one before |
| `rain14` | Rain in mm over the 14 days up to the latest price (may be missing) |
| `arrivals` | `{t, date, usual}`: official arrivals that day in tonnes, and the usual for this month in 2014-2024. Only where a state publishes them |
| `need` | On weak markets: days of prices needed before we judge |
| `days`, `first` | Days of prices we hold, and the first day |
| `block` | `{from, to}` of the 25 prices that were judged (missing when weak) |
| `past` | Earlier quiet periods: `[{from, to}]` |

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

See `pipeline/model.py`.

Every rate is `{ "v": 0.93, "lo": 0.89, "hi": 0.97 }` (0-1, with the 95% range).

```jsonc
{
  "blocks": 1011, "markets": 133, "states": 5, "limit": 95,
  // ring1 copies the market at a discount, ring2 holds one price. innocent = harmless look-alikes wrongly marked "look". real = untouched real periods marked "look".
  "methods": [ { "id": "old" | "rule" | "ai", "ring1": Rate, "ring2": Rate, "innocent": Rate, "real": Rate } ],
  // the AI trained WITHOUT this state, then tested on it
  "byState": [ { "state": "KL", "blocks": 3318, "markets": 72, "ring1": Rate, "ring2": Rate, "innocent": Rate } ],
  // rings that cut price movement by 50%, 70% and 90%
  "strength": { "weak": { "ring1": Rate, "ring2": Rate }, "medium": {...}, "strong": {...} },
  // each kind of ring, spotted by an AI that was NOT trained on that kind. ring3 = a ceiling, ring4 = follows the market slowly
  "newRing": { "ring1": Rate, "ring2": Rate, "ring3": Rate, "ring4": Rate },
  // farmers' markets: when a board fell out of date, how often its next change went the way nearby boards had gone
  // ordinary = the same share for changes that followed no warning
  "boards": { "markets": 182, "reports": 35133, "episodes": 474, "right": Rate, "ordinary": 0.59 },
  // our prices against a second official source
  "crossCheck": { "compared": 1696, "same": 0.985, "markets": 99, "sources": [...] },
  // what the AI relies on, shares add to 1
  "clues": [ { "k": "steady" | "still" | "low" | "follow" | "other", "share": 0.38 } ]
}
```

## crops/&lt;crop&gt;.json and crops/available.json

Tomato, potato and carrot, written by `pipeline/crops.py build`. Each file has the same shape as index.json, plus `"crop"`.
Market ids start with the crop (`tomato-tn-kurichi`), `onion` holds the crop's name, and every market is `flag: "weak"`
with `why: ["days"]`: these crops have only a few days of prices, so only the price, the nearby price and the history are shown.
Their price series are `series/<crop>-<place>.json`. `available.json` lists the crops that have a file:
`{ "crops": [ { "id": "tomato", "markets": 260, "rows": 1097, "asOf": "2026-12-15" } ] }`.

## states.json

State outlines from Natural Earth (public domain): `{ "states": [ { "id": "TN", "name": "Tamil Nadu", "rings": [ [[lon, lat], ...] ] } ] }`
