<h1 align="center">MandiScreen</h1>

<p align="center"><b>Is today's price fair?</b><br>
Pick any of 376 onion, 378 tomato, 309 potato or 291 carrot markets in six Indian states. MandiScreen says if the price is low, if it can be trusted, and where it is better. In seven languages, on any phone, without a login.</p>

<p align="center"><a href="https://mitunsivakumar-mandiscreen.static.hf.space"><b>Open MandiScreen</b></a> · <a href="docs/VALIDATION.md">How it was tested</a> · <a href="docs/MODEL_CARD.md">Model card</a> · <a href="docs/MandiScreen_v4_Engineering_Dossier.pdf">Engineering dossier</a> · <a href="docs/MandiScreen_Deck.pptx">Slides</a></p>

![The onion page: ₹12 per kilo at Akole is low today, the price moves normally, and three nearby markets pay more after transport](docs/img/home.png)

## The problem, in four lines

- In the month to 4 December 2026, India's average onion price [fell about **41%**](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2345576), from ₹4,656 to ₹2,745 for 100 kg.
- A farmer at the market sees **one number**. It can be low, and nobody says so.
- It can be **old**, because the price board was not changed.
- It can be **fixed**, because a few buyers agreed. In 2021 the secretary of Kurnool's market yard [told a newspaper](https://www.deccanchronicle.com/nation/in-other-news/100821/onion-traders-make-farmers-cry-in-kurnool.html) that traders usually do this.

Price apps show the number. MandiScreen says whether it looks fair.

It is for farmers and farmer groups before they load the truck, for small shops and vendors who buy, and for officials and reporters who must decide which market to look at first.

## Open MandiScreen

| How | What to do |
|---|---|
| **On the web** | Open https://mitunsivakumar-mandiscreen.static.hf.space |
| **On a phone, like an app** | Open the same link in Chrome, then menu → **Add to Home screen**. After one visit it also opens without a signal, with the last prices it showed |
| **On your own computer** | Windows: download this repository and double-click **`START_APP.bat`**. No key is needed. Other systems: [Run it yourself](#run-it-yourself) |

> Prices, verdicts and charts are renewed every evening, and today's prices twice more a day. If the government feed is down, the last good pages stay up. The page always says up to which day its prices go.

## Use it, step by step

Pictures show prices up to 22 December 2026 (onion) and 19 December 2026 (the others).

### 1. Pick your crop and market

Choose onion, tomato, potato or carrot. Then type a market, say its name, or tap **Nearest to me**. Three questions are answered at once: is the price low, can it be trusted, and where is it better after paying for transport.

| Tomato | Potato | Carrot |
|---|---|---|
| ![Tomato at Kolar: ₹10 per kilo, 37% below nearby markets](docs/img/tomato.png) | ![Potato at Rahata: ₹8 per kilo, 30% below nearby markets](docs/img/potato.png) | ![Carrot at Bowenpally: ₹12 per kilo, 47% below nearby markets](docs/img/carrot.png) |

### 2. Say if you are selling or buying

A seller sees who pays more and what happened the last times the price was this low. A buyer sees who charges less, the price per kilo with transport, and whether to stock up. Change the load and the transport cost to match yours.

![Buyer mode for potato at Kolar: high today, what to do about it, and nearby markets that charge less](docs/img/buyer.png)

### 3. See what you will take home

Type your load, the transport cost, loading, weighing, commission and other costs. For every market in reach the page shows the **money left in hand** and the **lowest price at which the trip still pays**. If every trip loses money, it says so before you load.

**Go together** gives the smallest shared load that clearly pays better, with a WhatsApp message ready for your neighbours. Everything is worked out on your phone. Your location is not sent or saved.

![What will I take home: money in hand at each market in reach from Akole, and how many bags to share a truck with](docs/img/take.png)

### 4. Check the bill

Type in the bill the agent gave you: weight, price, each cut and the money paid. The page checks the sum and says for each cut who has to pay it by the state's market law, with a link to the rule. If money was taken that was not yours to pay, or the payment is short, a polite letter to the market is ready to print or send, in your language.

![Check my bill at Akole: commission and market fee are the buyer's to pay, and the payment is ₹436 short](docs/img/bill.png)

The rules come only from texts we could open and read, listed with their sections in [charges.json](web/src/charges.json). Where we found none, the page says **not known**:

| State | What the official texts say about a seller's bill |
|---|---|
| Maharashtra | Commission and market fee are the buyer's. No cuts for quality, weight or sample. Loading and weighing: not known |
| Karnataka | Commission, market fee and charges after the sale are the buyer's. No donations. Other cuts only if the rules list them |
| Andhra Pradesh | Market fee is the buyer's. Any other cut only if the market's rules list it |
| Telangana | In wholesale markets the fee is the buyer's. A district page says sellers pay commission and handling. Other cuts only if the rules list them |
| Tamil Nadu | No fee and free scales at the farmers' markets. In wholesale markets the fee is the buyer's; the rest is not known |
| Kerala | Not known. Only the sum is checked |

This is not legal advice, and the rules are for sales inside a regulated market. Nothing you type is sent.

### 5. See why

Every AI verdict opens up: the price history, the numbers behind the answer, and what is usual for this market.

![Price history and the table "Why this answer"](docs/img/why.png)

### 6. Look at the whole map

Every market of the crop, coloured by its price against its neighbours. Tap a column to sort the list.

![Map of six states with onion prices, and a list of markets sorted by how low they are](docs/img/map.png)

### 7. Share a watch list

One tap lists the markets to check today: boards that may be out of date, prices not updated, prices gone quiet. **Share this list** sends it on WhatsApp.

![Watch list of tomato markets whose board may be out of date](docs/img/watch.png)

### 8. Follow markets

Tap **Follow this market**. Next time you open MandiScreen, **Your markets** says what changed since you last looked: a new price, a new warning, or a market that stopped reporting.

![Your markets: four followed markets with how much each price changed since the last look](docs/img/follow.png)

A market with a warning also shows what to check **before suspecting anyone**: innocent causes first, then the next step.

![The box "Before suspecting anyone": the newest price is old and above nearby markets, so wait for a newer price](docs/img/case.png)

### 9. Use your own language

English, Tamil, Hindi, Marathi, Telugu, Kannada and Malayalam, on every page.

| Tamil | Hindi | Telugu, buying |
|---|---|---|
| ![Onion page in Tamil on a phone](docs/img/phone-ta.png) | ![Potato page in Hindi on a phone](docs/img/phone-hi.png) | ![Tomato page in Telugu on a phone, in buyer mode](docs/img/phone-te.png) |

## How it works

```mermaid
flowchart TB
    A[Government price feed<br>data.gov.in] --> B[Clean<br>one name per market]
    R[Rain and arrivals<br>onion only] --> D
    B --> C[Compare with the<br>15 nearest markets]
    C --> D[Look for innocent causes:<br>repeats, rain, supply]
    D --> E{Kind of market}
    E -->|Wholesale| F[AI: has the price<br>gone quiet?]
    E -->|Farmers' market| G[Board check:<br>is it up to date?]
    F --> H[Saved pages<br>for every market]
    G --> H
    H --> I[App in 7 languages,<br>works offline]
```

| Step | What happens | Why | Files in `pipeline/` |
|---|---|---|---|
| Collect | The feed's whole history since 2001 holds 830,549 onion, 770,237 tomato, 543,945 potato and 516,810 carrot reports for the six states. Each state's count is checked against the feed's own total | A missing page of data would look like a quiet market | `onion_history.py` `crops.py` `newest.py` |
| Clean | 1,134 spellings became 473 onion markets. 2,250 impossible rows were removed | One market under two names has half a history | `clean.py` `names.py` `rename_audit.py` |
| Compare | Each price is set against the 15 nearest markets of the same kind | A fall everywhere is not a problem at one market | `screen.py` |
| Rule out | The same price sent again is marked. For onion, heavy rain and unusual supply are shown too | An innocent cause can look the same | `rain.py` `arrivals.py` `score.py` |
| Judge | Wholesale: an AI per crop reads 37 measurements of the last 25 reports. Farmers' markets: is the board up to date? | Buyers bid only at wholesale markets, so only there can they agree on a price | `stack.py` `score_markets.py` `boards.py` |
| Show | One small file per market, read by the app | It opens fast, and still works when the feed is down | `score.py` `publish_crops.py` |

**The idea behind the AI:** when a few buyers fix a price, it stops moving with the market. Economists call this a [variance screen](https://www.ftc.gov/reports/variance-screen-collusion). It was used for fish, petrol and public tenders.

**The sum behind "in hand":** price × load − commission − (loading + weighing) × bags − 2 × distance × cost per km − other costs. Growing costs are not in it.

**Unusual prices:** a price more than 1.5 times above a market's usual place among its neighbours is listed last, with a warning, and never called best. On 116,060 past reports such a price fell by a fifth or more at the next report in 44% of cases, against 4% for ordinary prices. The same goes for a price that is only sent again.

**Distance:** roads are longer than a straight line. On 922 pairs of our markets the road was 1.25 times as long (middle value, OpenStreetMap), so the app multiplies by that. It is an estimate: in Kerala the road was 1.37 times as long.

MandiScreen covers wholesale markets (191 for onion), where buyers bid, and farmers' markets (185 for onion), where officials [post a price each morning](https://agritech.tnau.ac.in/agricultural_marketing/agrimark_Farmers%20market.html). More in [architecture](docs/ARCHITECTURE.md) and [data format](docs/data-format.md).

## Does it work?

Nobody publishes a list of markets with proven rings. So we hid rings in real prices, and tested whether the AI finds them in 2025 and 2026 prices it had never seen.

| Crop | Stretches tested | Rings found | Flags that were rings | Real prices flagged | Macro-F1 |
|---|---:|---:|---:|---:|---:|
| Onion | 2,642 | 82% | 97% | 7% | 0.85 |
| Tomato | 2,836 | 86% | 97% | 7% | 0.88 |
| Potato | 1,983 | 67% | 97% | 5% | 0.76 |
| Carrot | 2,072 | 82% | 97% | 5% | 0.86 |

A stretch is 25 price reports in a row. Macro-F1 is an overall score from 0 to 1.

**We planted these rings ourselves. This shows what MandiScreen can notice. It does not show that any real market is cheating.**

![The results page in the app, for four crops and six states](docs/img/results.png)

### Why the results can be trusted

- **Tested on later years.** The AI learned from 2014 to 2024 and was tested on 2025 and 2026.
- **Compared with simpler methods.** For onion, it finds **95%** of rings that copy the market and **82%** of rings that hold one price. The old way of checking price swings finds 5% and 20%.
- **Tested on states it never saw.** Trained without a state, the onion AI still finds 65% to 77% of the rings in a state it never saw.
- **The prices are checked.** We compared 1,816 prices with the state market boards: **98.7%** were the same.
- **"Sell today or wait?" rests on the past.** After an unusually low onion price, it was higher 3 to 10 days later in **58%** of 12,480 cases, against 28% on ordinary days. That is not a forecast.
- **The board check was tested too.** In 1,444 past cases an old board's next change went the way its neighbours had gone **77%** of the time, against 58% for ordinary changes.
- **Misses are printed.** [How it was tested](docs/VALIDATION.md) and the [model card](docs/MODEL_CARD.md) show every measure, with targets met and missed.

### What it can't do

- **Prove anything.** A flag means "ask first". No flag does not mean "all clear": the AI did not flag Kurnool in 2021.
- **Find every kind of ring.** It finds only 13% of rings that copy the market when that kind is left out of its training.
- **Find weak rings well.** When a ring cuts price movement by only half, it finds 67% of those that copy the market and 52% of those that hold a price.
- **See a ring that never stops or covers a whole region.** There is nothing normal to compare it with.
- **Judge every market.** 55 of 395 onion price series are too short, too patchy or carry a calculated price. The app says so for each one.

## What we promised, and where it stands

From the first slide deck (13 December 2026) and the [engineering dossier](docs/MandiScreen_v4_Engineering_Dossier.pdf).

| Promise | Status | Where to see it |
|---|---|---|
| Slides: pick a market, read a label with reasons, see who nearby pays more | **Met** | The live site |
| Slides: more states, three years of history, and Hindi | **Met**: six states, history since 2001, seven languages | `web/public/data/coverage.json` |
| Slides: then potato and tomato | **Met**, plus carrot | `web/public/data/crops/` |
| Slides: arrivals and weather, so a glut isn't mistaken for a ring | **Partly met**: for onion only. Rain covers all six states; arrivals cover Karnataka, Maharashtra and Telangana, because we found no open daily figures for the other three | `pipeline/rain.py`, `pipeline/arrivals.py` |
| Slides: a fixed rule, no AI inside | **Changed**: the rule missed too many rings, so each crop now has a trained AI. The same price sent again is now flagged 4% of the time; the slides reported 45%, on a smaller and different test | [VALIDATION.md](docs/VALIDATION.md) |
| Slides: a live price check when the page opens | **Changed**: on the free site, today's prices are fetched three times a day instead | [DEPLOY_FREE.md](docs/DEPLOY_FREE.md) |
| Dossier: accuracy targets set before the last training | **Met** for 13 of 14 accuracy targets | [MODEL_CARD.md](docs/MODEL_CARD.md) |
| Dossier: the hardest ring shape is still found when left out of training: 13%, the target was 40% | **Missed** | [MODEL_CARD.md](docs/MODEL_CARD.md) |
| Dossier: two new shapes of ring: 97% and 96% found | **Met** | [VALIDATION.md](docs/VALIDATION.md) |
| Under 6% of real prices flagged in every state and crop | **Not met**, missed in 9 of the 19 places tested | [MODEL_CARD.md](docs/MODEL_CARD.md) |
| Dossier: under 5 ms to judge one stretch | **Met**: it takes 0.07 ms | `eval_report.json` |
| Dossier: opens with the connection off | **Met** in Chrome, with the server switched off | `tests/app.browser.mjs` |
| Google Lighthouse on the live site, start page, phone on slow 4G | **100 for speed**, accessibility and search on 26 Dec 2026; the first prices show in 1.8 s (87 and 4.1 s before). CI fails when speed falls under 90 or another score under 100 | `tests/lighthouse.mjs` |
| Dossier: vector map and chart libraries | **Changed**: hand-written charts and map, so the app stays small | `web/src/` |
| Dossier: typed API server, rate limits, one vote per person and day, Docker image under 600 MB | **Met**, but it runs on your own computer only: free hosting without a card allows no server, so the public site has none | `tests/test_api.py`, `deploy/check_image.py` |
| Dossier: API speed under load, under 150 ms | **Met** for small groups: 95 of 100 price checks took 112 ms or less, with 10 people at once. With 50 people at once it is 508 ms, over the target. Measured on a GitHub machine, without internet delay | `artifacts/benchmarks.json` |
| Dossier: six release gates | **Met**: 6 of 6 release gates passed: offline, clean start, repeats, bad input, reproducible, honest scope | `artifacts/gates.json` |
| Dossier: alerts when a market changes | **Met**: follow markets on your phone, no account needed. Notifications need the server, so the public site has none | `web/src/Follow.tsx`, `server/push.py` |
| Dossier: a case agent that hands over to a person | **Met**: fixed steps, every number checked against the data, and a person decides. Text written by an AI is optional and off | `pipeline/agent.py` |
| Dossier: Azure and AWS adapters | **Built, not proven**: tested against stand-ins only, never on a real cloud account | `tests/test_cloud.py` |
| Dossier: federated training across states | **Simulated on one computer**: sharing only weights did as well as pooling all data, but neither beat each state training alone | `artifacts/fl_report.json` |
| Dossier: a record of every training run, and backups | **Met** | `artifacts/runs.jsonl`, `server/backup.py` |
| Dossier: API fuzzing in CI | **Met** | `tests/test_api.py` |
| Dossier: Windows start and install files, Python type check and secret scan in CI | **Met** | `START_APP.bat`, `.github/workflows/ci.yml` |
| Checked against a real, proven ring | **Not shown**: no such public list exists | [VALIDATION.md](docs/VALIDATION.md) |
| Translations checked by native speakers | **Not done** | `web/src/i18n/` |

## Where it works

Markets that sent a price in the last 30 days / markets with a verdict. The app says why for each market without one.

| State | Onion | Tomato | Potato | Carrot |
|---|---|---|---|---|
| Tamil Nadu | 175 / 174 | 187 / 186 | 162 / 160 | 147 / 147 |
| Kerala | 79 / 71 | 73 / 66 | 62 / 58 | 64 / 63 |
| Karnataka | 30 / 16 | 33 / 24 | 26 / 16 | 27 / 20 |
| Andhra Pradesh | 2 / 2 | 11 / 10 | 1 / 1 | 0 / 0 |
| Telangana | 18 / 13 | 28 / 27 | 22 / 19 | 20 / 16 |
| Maharashtra | 91 / 64 | 46 / 31 | 36 / 23 | 33 / 21 |
| **All** | **395 / 340** | **378 / 344** | **309 / 277** | **291 / 267** |

A market that sells big and small onions counts once for each. Tamil Nadu has farmers' markets only, so its verdicts come from the board check. Andhra Pradesh is nearly empty in the government feed itself; there the app shows the nearest markets across the border. Other official sources were tried and could not be used ([why](docs/DATA_DOWNLOAD_GUIDE.md)). Markets silent for more than 30 days leave the lists, but searching still finds them and says when they stopped. If the government's list of today's prices names one of them again, the site shows that price, without a verdict.

## Run it yourself

**Windows, two clicks:** `START_APP.bat` sets everything up the first time (a few minutes, needs internet) and opens the site with its server. `INSTALL_MANDISCREEN.bat` also puts a shortcut on your Desktop.

For everything below you need Python 3.12 or newer and Node 22 or newer.

**Only the website**, with the saved data:

```bash
cd web
npm install
npm run dev
```

**The website with its server** adds a PDF report in 7 languages, a check of your own prices, and today's price and votes when you switch them on:

```bash
docker build -f deploy/site.Dockerfile -t mandiscreen .
docker run --rm -p 10000:10000 mandiscreen      # open http://localhost:10000; the API is described at /schema/openapi.json
```

Add `-e DATA_GOV_KEY=...` for today's price, and `-e FEEDBACK_DB=/var/data/votes.sqlite -v votes:/var/data` for votes. The server fetches newer prices and verdicts by itself every hour. Notifications, backups and the cloud settings are in [docs/SERVER.md](docs/SERVER.md).

**The full pipeline:**

```bash
python -m venv .venv
.venv/Scripts/activate                   # on Linux or Mac: source .venv/bin/activate
pip install -r requirements.txt

python pipeline/refresh.py               # clean, rebuild the database, score every market, write the pages, run the tests
python pipeline/train_eval.py            # retrain and test the onion AI, about 17 minutes on GitHub
python pipeline/train_multicrop.py       # retrain and test the tomato, potato and carrot AIs
```

**Newest prices:** `python pipeline/ingest_daily.py`. It needs a free personal key from data.gov.in as `DATA_GOV_KEY` in `.env`. The key is never committed and never reaches the browser.

**Tests:**

```bash
python -m pytest -q tests
node --test tests/names.test.mjs tests/today.test.mjs tests/age.test.mjs tests/trip.test.mjs tests/bill.test.mjs tests/words.test.mjs
node --test tests/server.browser.mjs     # the same app on its server: PDF, votes, security headers
node --test tests/app.browser.mjs        # after "npm run build" in web/: every crop, state and language in a real browser, and offline
python deploy/hf_static.py --pack-only web/dist && node tests/lighthouse.mjs   # Google Lighthouse, on the files as the free host sends them
```

**Pictures and numbers on this page:** `node docs/screenshots.mjs` takes the pictures again. `python pipeline/readme_numbers.py` updates the numbers. `python docs/deck.py` builds [the slides](docs/MandiScreen_Deck.pptx) from the same files.

**Host it free:** [docs/DEPLOY_FREE.md](docs/DEPLOY_FREE.md).

### Where each number comes from

A test (`tests/test_readme.py`) fails when a number here differs from these files.

| Number | File |
|---|---|
| Onion results | `eval_report.json` |
| Tomato, potato and carrot results | `data/model/multicrop_eval_report.json` |
| Method comparison, board check, sell or wait, price check | `web/public/data/validation.json` |
| Markets per crop and state | `web/public/data/coverage.json`, `index.json`, `crops/` |
| Speed and release gates | `artifacts/benchmarks.json`, `gates.json` |
| Size of the price history | `artifacts/reports/onion_history.json`, `crop_history.json` |

## What is where

| Folder | What it holds |
|---|---|
| `pipeline/` | Collecting, cleaning, judging and publishing, one job per file |
| `web/` | The app: React, TypeScript and Vite. `web/public/data/` holds the pages' data |
| `data/` | Saved prices, market names and positions, and the trained AIs |
| `server/` | The site with a server: typed API, today's price, votes and a PDF report in 7 languages |
| `deploy/` | Publishing to Hugging Face, and a Dockerfile |
| `tests/` | Tests for the data, the AI, the app and this page |
| `docs/` | Guides, results, the dossier, the slides and these pictures |
| `tools/` | What the Windows start and install files run |
| `artifacts/` | Reports from training and downloads |

## Data rules we follow

- **Real prices only.** A gap in the government feed is shown as a gap, never filled with a guess.
- **Planted rings stay in the tests.** They are never shown as a real market's price.
- **No personal data.** There is no login. The markets you follow stay on your phone, unless you ask for notifications; then the server keeps that list with your browser's message address until you turn them off. **Nearest to me** works out the distance on your phone. Voice search uses your browser's own speech service.
- **Every source is named:**

| Data | Source |
|---|---|
| Prices | [Variety-wise Daily Market Prices](https://www.data.gov.in/resource/variety-wise-daily-market-prices-data-commodity), Ministry of Agriculture and Farmers Welfare, Government Open Data License - India |
| Onion arrivals, 2014 to 2024 | Shelar, Hajare and Mangarule, [Mendeley Data, doi:10.17632/ds9jmxp9zy.1](https://doi.org/10.17632/ds9jmxp9zy.1), CC BY 4.0 |
| Newer arrivals | [Krishi Marata Vahini](https://krama.karnataka.gov.in), [Maharashtra State Agricultural Marketing Board](https://www.msamb.com), Telangana Department of Agricultural Marketing. Exact addresses in `pipeline/arrivals.py` |
| eNAM markets | Ministry of Agriculture and Farmers Welfare on data.gov.in: names of September 2016 (`3b13a9de-bbcf-4408-8096-d93e8ab3e950`) and counts of 31 October 2024 (`a5803bc1-f194-48be-a916-74a0406de068`), Government Open Data License - India. Unlisted markets count as unknown |
| Rain and town search | [Open-Meteo](https://open-meteo.com), CC BY 4.0, with GeoNames |
| Market names and positions | [Tamil Nadu Agricultural Marketing](https://agrimark.tn.gov.in), Wikipedia |
| State outlines | Natural Earth, public domain |

MandiScreen is not a government website.

## Where it began

**Translations:** not yet checked by native speakers.

**Licence:** not chosen yet. The data keeps the licences named above.
