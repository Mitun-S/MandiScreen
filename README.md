# MandiScreen

**Is today's onion price fair?** Pick any of 393 onion markets in six Indian states. MandiScreen tells you if the price is low, if it can be trusted, and where it is better. In seven languages, on any phone, without a login.

**Live:** https://mandiscreen.pages.dev (mirror: https://mandiscreen.vercel.app)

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
- **Small shops, kirana stores and vegetable vendors** who buy onions. One tap switches the app from selling to buying
- **Market officials and reporters** deciding which market to look at first

## What it does

1. **Is the price low?** Today's price next to the nearest markets of the same kind, and next to what is usual for this market.
2. **Can the price be trusted?** See the next section.
3. **Where is it better?** Nearby markets, after paying for transport.

4. **Sell today or wait?** What really happened the last times this market's price was this unusual.

It also shows what else could explain the price (rain, supply, repeated reports), prices reported today, the price history, a map, a WhatsApp message, a one-page slip to print, and the free farmer helpline.

## New in round 2

| Feature | Why it matters |
|---|---|
| **Sell today or wait?** | At Kangayam today the price is 27% below nearby markets. The last 23 times it was this low, the price was higher 3 to 10 days later 17 times. Each market shows its own past, judged only with what was known on each day. |
| **Watch list for officials** | One tap on the map lists the markets to check today: boards out of date, repeated prices, quiet prices. Another tap shares the list on WhatsApp. |
| **Works offline, installs like an app** | Rural signal drops. The last prices stay on the phone, and the site can be added to the home screen. |
| **Prices up to 15-12-2026** | A new updater adds the newest days in about 3 minutes (`pipeline/update.py`), instead of downloading whole histories again. |
| **Tomato, potato and carrot** | Tomato: 358 markets, Potato: 260 markets, Carrot: 217 markets, from 16,119 real price reports. Each check switches on by itself once a market has enough of its own history: the usual gap after 30 days, the price-board check after 40 reports, "Sell today or wait?" after 5 past cases. Tomato already has six weeks of history in Tamil Nadu and nine in Telangana, Andhra Pradesh and Maharashtra (Kerala and Karnataka: a few days), so 59 tomato farmers' markets are checked. The same rules, tested again on tomato: out-of-date boards moved the way nearby boards had gone 85% of the time against 62% for ordinary changes (47 cases), and after an unusually low day the price was higher 3 to 10 days later 66% of the time against 32% (151 cases). The onion AI is never reused for other crops, and the app says which checks a crop does not have yet. |
| **Map for every crop** | The map has its own Onion, Tomato, Potato and Carrot switch, and lists the cheapest markets first for the new crops. |
| **Was this useful?** | Two buttons on every market. Each answer is stored as an anonymous yes or no with the market, and nothing about the person. The "How it works" page shows the share once at least 10 people have answered. |
| **Realistic loads** | Farmers at an Uzhavar Sandhai bring small loads, so "extra after transport" starts at 200 kg there, and 1,000 kg at wholesale markets. Both can be changed. |

**Does "Sell today or wait?" mean anything?** Across all markets, after an unusually low price, the price was higher 3 to 10 days later **64%** of the time (2,717 cases). On ordinary days it is 33%. This is the past, not a forecast: stored onions lose weight, and the app says so.

**Why do the new crops get fewer checks?** Each crop needs its own months of history and its own test. Tomato rots in days, so "wait" means something else there. `pipeline/crops.py` downloads the newest days (`fetch`) and builds the files (`build`); with a few more weeks of prices, the board check can be switched on for them.

## Two kinds of market, two fair checks

| | Wholesale market | Farmers' market (Uzhavar Sandhai, Rythu Bazar) |
|---|---|---|
| In MandiScreen | 204 | 189 |
| How the price is made | Buyers bid | Officials and farmers [post a price each morning](https://agritech.tnau.ac.in/agricultural_marketing/agrimark_Farmers%20market.html), worked out from the wholesale rate |
| What can go wrong | A few buyers secretly agree | The board is not changed |
| What we check | Has the price gone **quiet**? (AI) | Is the board **up to date**? |

Looking for a buyers' ring where nobody bids would be wrong, so we don't.

**The idea behind the AI:** when a ring fixes a price, the price stops moving with the market. Economists call this a [variance screen](https://www.ftc.gov/reports/variance-screen-collusion). It was used for fish, petrol and public tenders. We found no public project that does it for Indian markets.

## How it works

| Step | What happens | File |
|---|---|---|
| Collect | 80,228 price reports from data.gov.in. Arrivals from three state market boards. Rain from Open-Meteo | `fetch.py` `arrivals.py` `rain.py` |
| Clean | 727 spellings joined into 393 markets. Big and small onions kept apart. 67 impossible rows removed | `clean.py` `names.py` `places.py` |
| Compare | Each price against the 15 nearest markets of the same kind, inside the same state when it has enough of them | `screen.py` |
| Rule out | Rain, unusual supply, and the same price sent again | `screen.py` `score.py` |
| Judge | The AI for wholesale markets. The board check for farmers' markets | `model.py` `boards.py` |
| Explain | Plain sentences in English, Tamil, Hindi, Marathi, Telugu, Kannada and Malayalam | `web/` |

The AI is a set of gradient-boosted trees (LightGBM). It reads 14 measurements of the last 25 price reports, and each market is compared with its own past.

## Does it work?

Nobody publishes a list of markets with proven rings. So we hid rings in real prices, the way a burglar alarm is tested with a staged break-in.

The AI learned from **2014 to 2024** prices (6,995 stretches of 25 reports, 134 markets). We tested it on **2025 and 2026** prices it had never seen (1,011 stretches, 133 markets).

| Method | Finds a ring that copies the market and pays less | Finds a ring that holds one price | Harmless changes wrongly flagged | Real prices flagged |
|---|---|---|---|---|
| Old method: only how much a price swings | 8% | 57% | 4% | 4% |
| Our first version: three fixed rules | 76% | 60% | 13% | 6% |
| **MandiScreen AI** | **89%** | **90%** | **2%** | **4%** |

Harmless changes are old prices sent again, a sudden drop, and a rain shock. The rings cut price movement by 70% and shift the price by 5%.

"Finds" means the app marks the market "Worth a closer look" or "Price not updated". For the ring that holds one price that is 45% and 45%. "Price not updated" also appears on 20% of real periods, because many markets do send the same price again. The last two columns count only "Worth a closer look".

**Trained without a state, then tested on it:**

| State | Markets | Stretches | Copies the market | Holds one price | Harmless flagged |
|---|---|---|---|---|---|
| Andhra Pradesh | 6 | 166 | 90% | 87% | 3% |
| Karnataka | 23 | 866 | 92% | 88% | 2% |
| Kerala | 72 | 3,318 | 93% | 92% | 2% |
| Maharashtra | 89 | 3,243 | 81% | 79% | 1% |
| Telangana | 6 | 413 | 91% | 86% | 1% |

Tamil Nadu is not in this table. All its onion markets in the feed are farmers' markets, so they get the board check.

**The board check:** a board is out of date when its price stood still for 4 reports or more while nearby boards moved 8% or more and left it behind. In 316 past cases, its next change went the way the others had gone **80%** of the time. For ordinary changes it is 59%.

**Are the prices right?** We compared 1,714 of them with a second official source, the state market boards of Karnataka, Maharashtra and Telangana. **98.6%** were the same.

**We planted these rings ourselves. This shows what MandiScreen can notice. It does not show that any real market is cheating.**

**A real-world test.** On 11 August 2021 the secretary of Kurnool's market yard told [Deccan Chronicle](https://www.deccanchronicle.com/nation/in-other-news/100821/onion-traders-make-farmers-cry-in-kurnool.html) that traders usually collude to keep onion prices low. We retrained the AI without any Andhra Pradesh market and asked it about Kurnool. It did **not** flag Kurnool then: the stretch around that date was about as quiet as a typical period (48 of 100). An independent check confirmed this holds however the 25-report stretches are cut. Each market is compared with its own past, so a long-standing habit leaves little mark. That is why a flag means "ask first", and no flag does not mean "all clear". Script: `pipeline/case_kurnool.py`.

## What it can't do

- **Prove anything.** A flag means "ask first".
- **Catch every kind of ring.** When one kind is left out of training, the AI still finds 82% of rings that hold a price and 92% of price ceilings, but only 14% of rings that copy the market and 41% of those that follow it slowly.
- **Catch weak rings well.** When a ring cuts price movement by only half, the AI finds 57% of them.
- **See a ring that covers a whole region or never stops.** There is nothing normal to compare it with.
- **Judge every market.** 120 of 422 price series are too short or too patchy, and the app says so.
- **Know the supply everywhere.** We found no open daily arrivals for Tamil Nadu, Kerala or Andhra Pradesh.

## Where it works

| State | Markets | With enough data to judge |
|---|---|---|
| Tamil Nadu | 178 | 172 |
| Kerala | 67 | 37 |
| Karnataka | 31 | 15 |
| Andhra Pradesh | 2 | 2 |
| Telangana | 20 | 13 |
| Maharashtra | 95 | 51 |

The government feed has onion prices from only two markets in Andhra Pradesh. Most of our Tamil Nadu and Kerala history starts between April and June 2026, because the shared key gives only 10 rows a call.

## What we learned about the data

- **Names change.** `Yeola`, `Yeola APMC` and `APMC Yeola ` are one market. Kerala became Keralam. Joining raw names cuts histories into pieces.
- **Villages share names.** A map search put Sattur 420 km from where it is. Tamil Nadu positions now come from the [state's register of Uzhavar Sandhais](https://agrimark.tn.gov.in), checked against Wikipedia and GeoNames.
- **Small onions are a different product.** In Kerala they cost about three times as much as big ones.
- **Some "most common" prices are calculated.** At Pune the figure is exactly halfway between the lowest and highest price on nearly every day. We show those prices but don't judge them.
- **Our first test was too kind to us.** The planted prices were rounder than the real ones, so they gave themselves away. Now every planted price is rounded exactly like the real price it replaces.

When a market reports several big-onion varieties on one day, we use the middle of their prices.

## Run it yourself

You need Python 3.12 or newer and Node 22 or newer. All data is in the repository, so no key is needed.

```bash
python -m venv .venv
.venv/Scripts/activate          # on Linux or Mac: source .venv/bin/activate
pip install -r requirements.txt

python pipeline/clean.py        # tidy the raw prices
python pipeline/model.py        # train and test the AI, about 4 minutes
python pipeline/boards.py       # test the board check
python pipeline/score.py        # write the website's data

cd web
npm install
npm run dev
```

Tests:

```bash
python -m unittest discover tests
node --test tests/names.test.mjs
```

For the newest prices, run `python pipeline/update.py` (a few minutes), then `bash pipeline/refresh.sh`. For whole histories, `python pipeline/fetch.py`, then `python pipeline/pack.py`. It uses data.gov.in's shared sample key at one call a second. Your own free key in `.env` is much faster. `pipeline/refresh.sh` does the whole rebuild, runs the tests and checks, and publishes only if they pass.

## How it's built

```
data.gov.in ----> fetch, pack --> clean --> screen --+--> model  (AI, wholesale) ------+--> score --> JSON files --> React site
state boards ---> arrivals ---------------------------+--> boards (farmers' markets) --+                               ^
Open-Meteo -----> rain, places                                                                                         |
data.gov.in (today) --------------------------------------> /api/live, a Cloudflare function ---------------------------+
```

- **Pipeline:** Python, pandas, NumPy, LightGBM
- **Website:** React, TypeScript, Vite. Charts and map are hand-written SVG
- **Hosting:** Cloudflare Pages with one function for today's prices. The site is made of saved files, so it keeps working when the government API is down
- **Data format:** [docs/data-format.md](docs/data-format.md)

## Data and licences

| Data | Source |
|---|---|
| Current prices | [Variety-wise Daily Market Prices](https://www.data.gov.in/resource/variety-wise-daily-market-prices-data-commodity), Ministry of Agriculture and Farmers Welfare, Government Open Data License - India |
| Training prices, 2014 to 2024 | Shelar, Hajare and Mangarule, [Mendeley Data, doi:10.17632/ds9jmxp9zy.1](https://doi.org/10.17632/ds9jmxp9zy.1), CC BY 4.0. We kept onion in five states and cleaned it |
| Arrivals | [Krishi Marata Vahini](https://krama.karnataka.gov.in), [Maharashtra State Agricultural Marketing Board](https://www.msamb.com), Telangana Department of Agricultural Marketing. Exact addresses in `pipeline/arrivals.py` |
| Rain, town search | [Open-Meteo](https://open-meteo.com), CC BY 4.0, with GeoNames |
| Market names and positions | [Tamil Nadu Agricultural Marketing](https://agrimark.tn.gov.in), Wikipedia |
| State outlines | Natural Earth, public domain |

MandiScreen is not a government website.

## Team CodersNextDoor

- Mitun (team leader)
- Arjhun V K
- Darshan Seenivasakumar
- Gururajan Giridharan

## AI tools used

- **Claude Code** wrote the pipeline, the AI model, the tests and the website, directed by the team. The six translations were also made with it and checked by translating them back. No native speaker has signed them off yet.
- **OxCode** reviewed our first version, fixed the bugs it found, added the share button, and made those commits.
