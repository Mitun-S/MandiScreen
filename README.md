# MandiScreen

**Is this onion price fair?** Pick a mandi and see its price next to the rest of Maharashtra, and whether its prices are behaving oddly.

**Live:** https://mandiscreen.pages.dev (also at https://mandiscreen.vercel.app)

**Demo video (2 min):** https://mandiscreen.vercel.app/demo.mp4

**The idea in one line:** when buyers secretly agree, a price sits low and goes quiet. MandiScreen looks for that.

![MandiScreen showing one mandi's price, result and history](docs/screenshot.png)

Built for Rack It Up 2026, theme **Local Business & Commerce**.

## The problem

Farmers get about [36% of what shoppers pay for onions](https://rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=58813) (RBI working paper, 2024). Price apps show today's rate. They don't say whether that rate is low for the day, or whether a mandi's prices have stopped moving the way they should.

## Who it's for

- **Onion farmers and farmer producer groups** deciding where to send a truck.
- **Small traders** checking a quote against the rest of the state.
- **Market officials and reporters** deciding which mandi to look at first.

## What it does

1. Shows a mandi's latest price, how far it is from the typical Maharashtra price that day, and whether that is low even for this mandi.
2. Checks the pattern of its last 25 price reports: **Normal**, **Worth a closer look** or **Data too weak to judge**, with reasons in plain words.
3. Lists better prices within 150 km, shows any price reported today, and shares the result in one tap.
4. Marks earlier stretches when the mandi's prices stood out.
5. **Plant a fake ring:** on the [How it works](https://mandiscreen.pages.dev/#/test) page, anyone can hide a ring in real Lasalgaon prices and watch the screen catch it.

## How it decides

A group of buyers who agree on a price keep it low and keep it steady. So for each block of 25 price reports, MandiScreen asks three questions:

| Question | Why |
|---|---|
| Is the gap to other mandis unusually steady? | Catches a ring that follows the market at a fixed discount |
| Does the price move less than usual, next to other mandis on the same days? | Catches a ring that holds the price still |
| Is the price lower than usual for this mandi? | A ring of buyers pushes prices down |

Each mandi is compared with its own past, so a small mandi isn't judged by a big one's habits. A block is "worth a closer look" when it is more unusual than 95% of all real blocks.

The starting point is the [variance screen](https://www.ftc.gov/reports/variance-screen-collusion) by Abrantes-Metz, Froeb, Geweke and Taylor. That screen looks only at how much a price varies. We found that isn't enough for mandis, as the test below shows.

## Does it work?

There is no public list of mandis with proven buyer rings. So we planted our own in real prices and counted how many each method found. We chose the design using 8 mandis, then tested it on 44 others (338 blocks of real prices) that it had never seen.

Share of planted rings found when they cut price movement by 70% and lower the price by 5%:

| Method | Ring that follows the market | Ring that fixes the price | Lazy reporting wrongly flagged |
|---|---|---|---|
| Raw price variation (the best-known screen) | 17% | 65% | 7% |
| Steady gap only | 93% | 18% | 3% |
| Steady gap or small moves | 89% | 92% | 45% |
| **MandiScreen, all three questions** | **90%** | **95%** | 45% |

"Lazy reporting" is an honest mandi that sends the same price three times in a row.

**These rings were planted by us. The test shows what the screen can notice. It does not show that any real mandi is colluding.**

## What it can't do

- **Prove anything.** Weather, crop quality and late reporting can look the same as a ring.
- **Find weak rings reliably.** When movement is cut by only half, it finds 60% of rings that follow the market and 63% of rings that fix the price.
- **See a ring that covers the whole state, or one that never stops.** Both would look normal.
- **Account for supply.** The feed has no arrival quantities.

## What we learned about the data

From 22,546 onion price rows, 2024-11-28 to 2026-12-12:

- **Mandis change names.** One mandi appears as `Yeola`, then `Yeola APMC`, then `APMC Yeola ` with a trailing space. Joining on the raw name cuts its history into pieces, and looking up one name misses newer prices. We joined 183 names into 89 mandis.
- **Some "most common" prices aren't real prices.** At Pune, the figure is exactly halfway between the lowest and highest price on 97% of days. 17 mandis do this on most days, so we show their prices but don't judge them.
- **1 row was impossible** and removed: Pune reported ₹11,000 on a day when other mandis reported ₹950 to ₹1,451.
- **Right now, 1 mandi is worth a closer look (Manchar), 49 are normal, and 39 have data too weak to judge.**

## Run it yourself

You need Python 3.12 or newer and Node 22.18 or newer.

```bash
pip install -r requirements.txt
python pipeline/clean.py      # raw rows -> one clean price per mandi per day
python pipeline/places.py     # find mandi towns on the map
python pipeline/validate.py   # planted-ring test
python pipeline/score.py      # score mandis, write the website's data

cd web
npm install
npm run dev
```

The downloaded prices are included in `data/raw`, so you don't need an API key. To fetch newer prices, run `python pipeline/fetch.py`. It uses data.gov.in's shared sample key, which is slow. Put your own free key in `.env` (see `.env.example`) to go faster.

Run the tests:

```bash
python -m unittest discover tests
node --test tests/names.test.mjs
```

## How it's built

```
data.gov.in  ->  fetch.py  ->  clean.py  ->  screen.py  ->  score.py     ->  JSON files  ->  React site
                                                        \->  validate.py ->               /
data.gov.in (today's prices)  ------------------------->  /api/live (Cloudflare function)
```

- **Data pipeline:** Python, pandas, NumPy
- **Website:** React, TypeScript, Vite. The charts are hand-written SVG
- **Hosting:** Cloudflare Pages, with one small function for today's prices
- **Map positions:** Open-Meteo geocoder (GeoNames)

The site is made of saved files, so it keeps working if the government API is down.

## Data and licence

Prices come from [Variety-wise Daily Market Prices Data of Commodity](https://www.data.gov.in/resource/variety-wise-daily-market-prices-data-commodity), Ministry of Agriculture and Farmers Welfare, through data.gov.in, under the Government Open Data License - India. MandiScreen is not affiliated with the Government of India.

## AI tools used

- **Claude Code** wrote the data pipeline, the screen, the tests and the first version of the website, directed by the team.
- **OxCode** reviewed the code, fixed the bugs it found, added the share button, and made the commits.
