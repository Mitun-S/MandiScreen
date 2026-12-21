# Running MandiScreen as a Render static site

The website is the built app (`web/`) with its saved data for all four crops and all six states. A static site has
no server, so today's price is fetched **while Render builds the site**: `web/scripts/today.ts` asks data.gov.in once
per state and crop (6 x 4 requests) with your `DATA_GOV_KEY`, keeps only the markets the site publishes (the same
rules as `server/site.py /api/live`), and writes `data/today.json` into the site. Your key stays on Render's build
machine and never reaches visitors' browsers. A scheduled GitHub Action rebuilds the site twice a day so the prices
stay current.

The "Was this useful?" votes need a server with lasting storage, so the app hides those buttons on a static site.

## 1. Create the site (once)

Signed in to https://dashboard.render.com with your own account: **New → Static Site**, pick
**Mitun-S/MandiScreen**, and set:

| Setting | Value |
|---|---|
| Name | `mandiscreen` |
| Branch | `main` |
| Root Directory | `web` |
| Build Command | `npm ci && node scripts/today.ts && npm run build` |
| Publish Directory | `dist` |
| Auto-Deploy | Off (under Advanced) |

Under **Environment Variables** (Advanced) add:

| Key | Value |
|---|---|
| `NODE_VERSION` | `24` |
| `DATA_GOV_KEY` | your data.gov.in key (the value after `DATA_GOV_KEY=` in `.env`, no quotes or spaces) |

Click **Deploy Static Site**. The build log shows a line like
`today.json: 802 markets have a price in the feed now (... 24 state-crop requests, 0 failed)`.
Without the key it says so and the site uses the saved prices.

## 2. Keep today's prices current (once)

1. In Render, open the static site → **Settings** → **Deploy Hook** → copy the URL. Treat it like a password:
   anyone with it can start a rebuild.
2. On GitHub, open **Mitun-S/MandiScreen → Settings → Secrets and variables → Actions → New repository secret**:
   name `RENDER_DEPLOY_HOOK`, value the URL. **Add secret**.
3. `.github/workflows/refresh-site.yml` then rebuilds the site at 12:00 and 17:00 India time. To run it now:
   **Actions → Refresh today's prices on the website → Run workflow**.

## Check it

- Open a market: when it has a price from today, the price card says **New today: ₹…/kg**. A price from an earlier
  build says **New price on <date>**.
- `https://<your-site>.onrender.com/data/today.json` shows when the prices were fetched and how many markets have one.

## New code or data

Auto-deploy is off, so a push changes nothing online until a rebuild: the scheduled job, **Manual Deploy** on Render,
or the Run workflow button.
