# MandiScreen

**Is today's price fair?** Pick any of 376 onion, 378 tomato, 309 potato or 291 carrot markets that sent a price in the last 30 days, in six Indian states. MandiScreen tells you if the price is low, if it can be trusted, and where it is better. In seven languages, on any phone, without a login.

**Live (this repository):** https://mitunsivakumar-mandiscreen.static.hf.space, a free Hugging Face static Space with onion, tomato, potato and carrot, each with its full price history and its own AI, plus today's price from data.gov.in where a market has reported one. GitHub Actions rebuilds it at 12:00 and 17:00 India time ([docs/DEPLOY_FREE.md](docs/DEPLOY_FREE.md)).

**The original team's version:** https://mandiscreen.pages.dev (mirror: https://mandiscreen.vercel.app). It still shows prices up to 16 December 2026 and the earlier tomato, potato and carrot pages with only a few days of prices.

**Demo video:** https://mandiscreen.pages.dev/demo.mp4

![Kangayam, a Tamil Nadu farmers' market, in MandiScreen: low today, what happened the last times it was this low, and better markets nearby](docs/screenshot.png)

Built for Rack It Up 2026 by CodersNextDoor. Theme: Local Business & Commerce.

## The problem

In the month to 4 December 2026, India's average onion price [fell about 41%](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2345576), from ₹4,656 to ₹2,745 for 100 kg. A farmer who is offered a price that morning sees one number. That number can be:

- **low**, and nobody says so
- **old**, because the board was not changed
- **fixed**, because a few buyers agreed. In 2021 the secretary of Kurnool's market yard [told a newspaper](https://www.deccanchronicle.com/nation/in-other-news/100821/onion-traders-make-farmers-cry-in-kurnool.html) that traders and agents usually collude to fix low prices

Price apps show the number. They don't say whether it is fair.

## Who it's for

- **Onion farmers and farmer groups**, before they load the truck
- **Small shops, kirana stores and vegetable vendors** who buy onions. One tap switches the app from selling to buying: is the price high, stock up or wait (tomatoes keep for days, onions for weeks), and where it is cheapest once transport is paid
- **Market officials and reporters** deciding which market to look at first

## What it does

1. **Is the price low?** Today's price next to the nearest markets of the same kind, and next to what is usual for this market.
2. **Can the price be trusted?** See the next section.
3. **Where is it better?** Nearby markets, after paying for transport.
4. **Sell today or wait?** What really happened the last times this market's price was this unusual.

**Why this answer** opens up every verdict: the numbers behind it, this market's usual, and why a quiet price was not flagged.

It also shows what else could explain the price (rain, supply, repeated reports), prices reported today, the price history, a map, a WhatsApp message, a one-page slip to print, and the free farmer helpline.

## New in round 2

| Feature | Why it matters |
|---|---|
| **Sell today or wait?** | At Kangayam on 22 December 2026 the price was 26% below nearby markets. The last 68 times it was this low, the price was higher 3 to 10 days later 42 times. Each market shows its own past, judged only with what was known on each day. |
| **Watch list for officials** | One tap on the map lists the markets to check today: boards out of date, repeated prices, quiet prices. Another tap shares the list on WhatsApp. |
| **Works offline, installs like an app** | Rural signal drops. After one visit the app opens without a connection, with the last prices it showed, and the site can be added to the home screen. Tested in Chrome with the server switched off. |
| **Prices up to 22-12-2026** | Prices, verdicts and charts of all four crops are renewed every evening on GitHub (`pipeline/ingest_daily.py`), and today's prices twice more a day. If the feed fails, the last good site stays. The page always says up to which day its prices go. |
| **Tomato, potato and carrot** | Every tomato, potato and carrot price the government feed holds for the six states, from 2001 to December 2026: 1.83 million reports (tomato 770,237, potato 543,945, carrot 516,810), downloaded page by page with each state's count checked against the feed's own total. Each crop has its own AI, trained on 2014 to 2024 and tested on 2025 and 2026: tomato judges 351 markets, potato 287, carrot 270. Markets that stopped reporting (132, 126 and 103) are kept out of the lists and the map; searching for one shows when it stopped and the nearest markets that still report. The pages are rescored with the saved models on every refresh, without retraining. The onion AI is never reused for other crops. |
| **Map for every crop** | The map has its own Onion, Tomato, Potato and Carrot switch, and lists the cheapest markets first for the new crops. |
| **Was this useful?** | Two buttons on every market. Each answer is stored as an anonymous yes or no with the market, and nothing about the person. The "How it works" page shows the share once at least 10 people have answered. |
| **Realistic loads** | Farmers at an Uzhavar Sandhai bring small loads, so "extra after transport" starts at 200 kg there, and 1,000 kg at wholesale markets. Both can be changed. |

**Does "Sell today or wait?" mean anything?** Across all markets, after an unusually low price, the price was higher 3 to 10 days later **58%** of the time (12,480 cases). On ordinary days it is 28%. This is the past, not a forecast: stored onions lose weight, and the app says so.

**How are the other crops kept up to date?** `pipeline/crops.py history` downloads a crop's whole history once; `pipeline/ingest_daily.py` adds each new day to the same tables. Tomato rots in days, so "wait" means something else there, and the app says which checks a crop does not have.

## Two kinds of market, two fair checks

| | Wholesale market | Farmers' market (Uzhavar Sandhai, Rythu Bazar) |
|---|---|---|
| In MandiScreen (onion) | 191 | 185 |
| How the price is made | Buyers bid | Officials and farmers [post a price each morning](https://agritech.tnau.ac.in/agricultural_marketing/agrimark_Farmers%20market.html), worked out from the wholesale rate |
| What can go wrong | A few buyers secretly agree | The board is not changed |
| What we check | Has the price gone **quiet**? (AI) | Is the board **up to date**? |

Looking for a buyers' ring where nobody bids would be wrong, so we don't.

**The idea behind the AI:** when a ring fixes a price, the price stops moving with the market. Economists call this a [variance screen](https://www.ftc.gov/reports/variance-screen-collusion). It was used for fish, petrol and public tenders. We found no public project that does it for Indian markets.

## How it works

| Step | What happens | File |
|---|---|---|
| Collect | 340,662 onion price reports since 2023 from data.gov.in. Arrivals from three state market boards. Rain from Open-Meteo | `fetch.py` `arrivals.py` `rain.py` |
| Clean | 1,134 spellings joined into 473 onion markets. Big and small onions kept apart. 2,250 impossible rows removed | `clean.py` `names.py` `places.py` |
| Compare | Each price against the 15 nearest markets of the same kind, inside the same state when it has enough of them | `screen.py` |
| Rule out | Rain, unusual supply, and the same price sent again | `screen.py` `score.py` |
| Judge | The ensemble for wholesale markets (trained by `train_eval.py`, applied by `score_markets.py`). The board check for farmers' markets | `stack.py` `score_markets.py` `boards.py` |
| Explain | Plain sentences in English, Tamil, Hindi, Marathi, Telugu, Kannada and Malayalam | `web/` |

The AI is a small ensemble: gradient-boosted trees (LightGBM) carry 70% of the vote, with extra-randomised trees, a logistic model and an isolation forest for the rest. It reads 37 measurements of the last 25 price reports, including whether its moves trail its neighbours' moves by a few reports, and each market is compared with its own past. Its answer is calibrated, and the line for "Worth a closer look" is set per state from recent untouched prices, so each state keeps about 5% of ordinary stretches over the line. Stretches just under it are shown as borderline rather than called normal.

## Does it work?

Nobody publishes a list of markets with proven rings. So we hid rings in real prices, the way a burglar alarm is tested with a staged break-in.

The AI learned from **2014 to 2024** prices (10,734 stretches of 25 reports, 227 markets). We tested it on **2025 and 2026** prices it had never seen (2,642 stretches, 193 markets). Ranges in brackets are 95% intervals from resampling whole markets.

| Method | Finds a ring that copies the market and pays less | Finds a ring that holds one price | Harmless changes wrongly flagged | Real prices flagged |
|---|---|---|---|---|
| Old method: only how much a price swings | 5% | 20% | 2% | 2% |
| Our first version: three fixed rules | 70% | 45% | 9% | 5% |
| **MandiScreen AI** | **95%** (93–96) | **82%** (80–85) | **5%** (4–6) | **7%** (5–8) |

Harmless changes are old prices sent again, a sudden drop, and a rain shock. The rings cut price movement by 70% and shift the price by 5%.

"Finds" counts only "Worth a closer look". "Price not updated" is a separate label and is not counted as a find.

**Trained without a state, then tested on it** (planted rings found, and how often a "look" was right):

| State | Stretches tested | Rings found | Flags that were rings | Macro-F1 |
|---|---|---|---|---|
| Andhra Pradesh | 1,998 | 65% | 94% | 0.81 |
| Karnataka | 9,945 | 74% | 90% | 0.84 |
| Kerala | 44,964 | 71% | 91% | 0.83 |
| Maharashtra | 36,027 | 77% | 91% | 0.86 |
| Telangana | 3,672 | 69% | 93% | 0.83 |

Tamil Nadu is not in this table. All its onion markets in the feed are farmers' markets, so they get the board check.

**The other crops, each with its own AI** (trained on 2014 to 2024, tested on 2025 and 2026 prices it had never seen):

| Crop | Markets judged | Stretches tested | Rings found | Flags that were rings | Macro-F1 | Real prices flagged |
|---|---|---|---|---|---|---|
| Tomato | 351 | 2,836 | 86% | 97% | 0.88 | 7% |
| Carrot | 270 | 2,072 | 82% | 97% | 0.86 | 5% |
| Potato | 287 | 1,983 | 67% | 97% | 0.76 | 5% |

Potato is the weakest: cold-stored potato prices move slowly anyway, so a quiet ring looks much like an ordinary month. Where a state has too few wholesale markets to set its own limit (Tamil Nadu for all three, Andhra Pradesh for potato and carrot), the AI says "not sure" instead of guessing.

**The board check:** a board is out of date when its price stood still for 4 reports or more while nearby boards moved 8% or more and left it behind. In 1,444 past cases, its next change went the way the others had gone **77%** of the time. For ordinary changes it is 58%.

**Are the prices right?** We compared 1,816 of them with a second official source, the state market boards of Karnataka, Maharashtra and Telangana. **98.7%** were the same.

The [model card](docs/MODEL_CARD.md) has every measure for all four crops, state by state, with the targets met and missed. In several states more than 6% of ordinary stretches are still flagged, most of all tomato in Andhra Pradesh (10%).

**We planted these rings ourselves. This shows what MandiScreen can notice. It does not show that any real market is cheating.**

**A real-world test.** On 11 August 2021 the secretary of Kurnool's market yard told [Deccan Chronicle](https://www.deccanchronicle.com/nation/in-other-news/100821/onion-traders-make-farmers-cry-in-kurnool.html) that traders usually collude to keep onion prices low. We retrained the AI without any Andhra Pradesh market and asked it about Kurnool. It did **not** flag Kurnool then: the stretch covering that date scored 8 of 100 on the quiet meter, far from the 95 needed for a flag (calibrated chance 0.01). Each market is compared with its own past, so a long-standing habit leaves little mark. That is why a flag means "ask first", and no flag does not mean "all clear". Computed in `pipeline/train_eval.py` (`real_world.kurnool_2021` in the evaluation report).

## What it can't do

- **Prove anything.** A flag means "ask first".
- **Catch every kind of ring.** When one kind is left out of training, the AI still finds 84% of rings that hold a price, 81% of price ceilings and 63% of those that follow the market slowly, but only 13% of rings that copy the market and pay less. Of two ring shapes it never saw and that shaped none of its design, it finds 97% of a rotating leader and 96% of a price that moves only in fixed steps. A third shape, copying the neighbours a few days late, is found 38% of the time; it is not a blind test any more, because its miss led us to add the lead-lag measurement. We tried a rule that would find more of the copying rings, but it flagged too many real prices in some states, so it is not switched on ([model card](docs/MODEL_CARD.md)).
- **Catch weak rings well.** When a ring cuts price movement by only half, the AI finds 67% of those that copy the market and 52% of those that hold a price.
- **See a ring that covers a whole region or never stops.** There is nothing normal to compare it with.
- **Judge every market.** 47 of 395 onion price series are too short, too patchy or carry a calculated price, and the app says so.
- **Know the supply everywhere.** We found no open daily arrivals for Tamil Nadu, Kerala or Andhra Pradesh.

## Where it works

Markets that sent a price in the last 30 days / markets with a verdict. The app says why for each market without one.

| State | Onion | Tomato | Potato | Carrot |
|---|---|---|---|---|
| Tamil Nadu | 175 / 174 | 187 / 186 | 162 / 160 | 147 / 147 |
| Kerala | 79 / 75 | 73 / 69 | 62 / 62 | 64 / 64 |
| Karnataka | 30 / 17 | 33 / 27 | 26 / 20 | 27 / 21 |
| Andhra Pradesh | 2 / 2 | 11 / 10 | 1 / 1 | 0 / 0 |
| Telangana | 18 / 13 | 28 / 27 | 22 / 19 | 20 / 16 |
| Maharashtra | 91 / 67 | 46 / 32 | 36 / 25 | 33 / 22 |
| **All** | **395 / 348** | **378 / 351** | **309 / 287** | **291 / 270** |

A market that sells big and small onion counts once for each. Andhra Pradesh is nearly empty in the government feed itself; there the app shows the nearest markets across the border. Other official sources were tried and could not be used ([why](docs/DATA_DOWNLOAD_GUIDE.md)). The onion history is complete: 830,549 reports since 2001, equal to the feed's own total in every state (`artifacts/reports/onion_history.json`).

## What we learned about the data

- **Names change.** `Yeola`, `Yeola APMC` and `APMC Yeola ` are one market. Kerala became Keralam. Joining raw names cuts histories into pieces.
- **Villages share names.** A map search put Sattur 420 km from where it is. Tamil Nadu positions now come from the [state's register of Uzhavar Sandhais](https://agrimark.tn.gov.in), checked against Wikipedia and GeoNames.
- **Small onions are a different product.** In Kerala they cost about three times as much as big ones.
- **Some "most common" prices are calculated.** At Pune the figure is exactly halfway between the lowest and highest price on nearly every day. We show those prices but don't judge them, for any crop.
- **Our first test was too kind to us.** The planted prices were rounder than the real ones, so they gave themselves away. Now every planted price is rounded exactly like the real price it replaces.

When a market reports several big-onion varieties on one day, we use the middle of their prices.

## Run it yourself

You need Python 3.12 or newer and Node 22 or newer. All data is in the repository, so no key is needed.

```bash
python -m venv .venv
.venv/Scripts/activate          # on Linux or Mac: source .venv/bin/activate
pip install -r requirements.txt

python pipeline/refresh.py               # tidy prices, rebuild the database, score markets, write the app data, run tests
python pipeline/train_eval.py            # retrain and evaluate the onion ensemble, about 17 minutes on GitHub
python pipeline/crops.py history         # optional: download the full tomato, potato and carrot history (about 3 hours)
python pipeline/train_multicrop.py       # retrain the tomato, potato and carrot models

cd web
npm install
npm run dev
```

Tests:

```bash
python -m pytest -q tests
node --test tests/names.test.mjs tests/today.test.mjs tests/age.test.mjs tests/words.test.mjs
node --test tests/app.browser.mjs        # after "npm run build": every crop, state and language in the Chrome or Edge you have, keyboard only, and offline
```

To run the website as it runs on Render: build the app (`cd web; npm run build`), then `granian --interface asgi --port 8000 server.site:app` and open http://localhost:8000.

For the newest prices, run `python pipeline/ingest_daily.py`: it fetches every crop's newest days (`pipeline/newest.py`), rebuilds the database and the pages and records the run, and stops with status BLOCKED if no `DATA_GOV_KEY` is set (a free personal key from data.gov.in, kept in `.env`; there is no fallback to a shared key). For whole histories, `python pipeline/fetch.py`, then `python pipeline/refresh.py`, which rebuilds everything and runs the tests. `python pipeline/datasets.py` writes the dataset registry with licences, hashes and the code that uses each dataset.

## How it's built

```
data.gov.in ----> fetch, pack --> clean --> screen --+--> model  (AI, wholesale) ------+--> score --> JSON files --> React site
state boards ---> arrivals ---------------------------+--> boards (farmers' markets) --+                               ^
Open-Meteo -----> rain, places                                                                                         |
data.gov.in (today) --------------------------------------> today.json at build, or /api/live --------------------------+
```

- **Pipeline:** Python, pandas, NumPy, LightGBM
- **Website:** React, TypeScript, Vite. Charts and map are hand-written SVG
- **Hosting:** free, with no card: a Hugging Face static Space, refreshed three times a day by `.github/workflows/deploy-free.yml`. The evening run fetches the newest days, scores them with the saved models, checks the pages and keeps the grown data in a private GitHub Release (`pipeline/keep.py`); the two day runs add today's prices with your `DATA_GOV_KEY` at build time (`web/scripts/today.ts`; the key never reaches the browser). Each run builds the app and uploads it (`deploy/hf_static.py`). The same workflow can also publish to Cloudflare Pages, whose functions add today's price on request and the "Was this useful?" votes. The server version (`server/site.py`, `deploy/site.Dockerfile`) runs unchanged on hosts that need payment (Render web service, Hugging Face Docker Space). The app reads `/api/health` to see what a host has switched on and hides what it lacks. Everything else is saved files, so the site keeps working when the government API is down. The typed `/api/v1` server is planned in [docs/PHASE4_PLAN.md](docs/PHASE4_PLAN.md).
- **Data format:** [docs/data-format.md](docs/data-format.md)

## Data and licences

| Data | Source |
|---|---|
| Current prices | [Variety-wise Daily Market Prices](https://www.data.gov.in/resource/variety-wise-daily-market-prices-data-commodity), Ministry of Agriculture and Farmers Welfare, Government Open Data License - India |
| Training prices, 2014 to 2024 | The same government feed, whole history (`pipeline/onion_history.py`). Onion arrivals of those years: Shelar, Hajare and Mangarule, [Mendeley Data, doi:10.17632/ds9jmxp9zy.1](https://doi.org/10.17632/ds9jmxp9zy.1), CC BY 4.0 |
| Arrivals | [Krishi Marata Vahini](https://krama.karnataka.gov.in), [Maharashtra State Agricultural Marketing Board](https://www.msamb.com), Telangana Department of Agricultural Marketing. Exact addresses in `pipeline/arrivals.py` |
| eNAM markets | Ministry of Agriculture and Farmers Welfare on data.gov.in: e-NAM mandi names, September 2016 (resource `3b13a9de-bbcf-4408-8096-d93e8ab3e950`) and mandis per state as of 31 October 2024 (`a5803bc1-f194-48be-a916-74a0406de068`), Government Open Data License - India. Only Telangana and Andhra Pradesh markets are named; unlisted markets count as unknown (`pipeline/enam.py`) |
| Rain, town search | [Open-Meteo](https://open-meteo.com), CC BY 4.0, with GeoNames |
| Market names and positions | [Tamil Nadu Agricultural Marketing](https://agrimark.tn.gov.in), Wikipedia |
| State outlines | Natural Earth, public domain |

MandiScreen is not a government website.

## AI use

Built with AI-assisted development tools; data checks, model design and evaluation were reviewed by the team. The six translations were checked by translating them back; no native speaker has signed them off yet.
