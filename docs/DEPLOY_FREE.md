# Free hosting for MandiScreen (no card)

**Live now:** https://mitunsivakumar-mandiscreen.static.hf.space (Hugging Face static Space
`MITUNSIVAKUMAR/mandiscreen`): all four crops, every published market in the six states, and today's price from
data.gov.in where a market has reported one.

## How it works

| Step | Where | What |
|---|---|---|
| New prices, verdicts and charts | GitHub Actions, every evening | `pipeline/ingest_daily.py` fetches the newest days of all four crops, scores them with the saved models and rebuilds every page. `pipeline/keep.py` and the data tests check the result. |
| Memory | GitHub Release `data-latest` (as open or closed as the repository) | The grown price data and the last good pages, carried from run to run, so git does not grow every day. The copies in git are the fallback. |
| Today's prices | GitHub Actions (or your computer) | `web/scripts/today.ts` asks data.gov.in once per state and crop (6 x 4) with your `DATA_GOV_KEY`, keeps only the markets the site publishes (the same rules as `server/site.py /api/live`) and writes `data/today.json`. The key stays on the build machine. |
| Build | same | `npm run build` (the app with its saved data for every crop and state). |
| Host 1 | Hugging Face static Space | `deploy/hf_static.py` uploads only the built site. Free on every account. It sends files uncompressed, so the script adds gzipped copies of the prices and the code, which the page unpacks; the plain files stay as the fallback. |
| Host 2 (optional) | Cloudflare Pages | The same build plus `web/functions`: today's price is also asked for live, and votes can be kept in Cloudflare KV. Free plan, no card. |
| Refresh | GitHub Actions, set for 12:00, 17:00 (light) and 21:00 (full) India time; GitHub often starts up to an hour or more late | `.github/workflows/deploy-free.yml`. A host whose secrets are missing is skipped. |

**When something fails.** If data.gov.in leaves more than a quarter of the questions unanswered, if a crop's newest day would
go back, if a crop would lose more than 15% of its markets, or if a data test fails, the evening run stops before
publishing. The last good site stays up, GitHub emails you, and the next run tries the whole refresh again. A smaller gap
(say, one state) is published as it is and caught up the next day. A new market without a position, or a new spelling that
may be an old market, is reported as a warning in the run and does not hold the site back.

The page says **New today: ₹…/kg** only for a price from today; a price from an earlier build says
**New price on <date>**. The "Was this useful?" buttons appear only where votes can be kept (Cloudflare with KV, or the
server version), never on the Hugging Face static site.

## 1. Turn on the refresh (once)

The workflow needs two repository secrets. Add them on GitHub: **Mitun-S/MandiScreen → Settings → Secrets and
variables → Actions → New repository secret**, or from this folder with the GitHub CLI (each command asks you to paste
the value; nothing is shown or saved in your shell history):

```powershell
gh secret set DATA_GOV_KEY --repo Mitun-S/MandiScreen
```

```powershell
gh secret set HF_TOKEN --repo Mitun-S/MandiScreen
```

- `DATA_GOV_KEY`: the value after `DATA_GOV_KEY=` in `.env`.
- `HF_TOKEN`: a Hugging Face token with **Write** access (the value after `HUGGING_FACE_ACCESS_TOKEN=` in `.env`
  works).

Then run it once: **Actions → Deploy free website → Run workflow**, or:

```powershell
gh workflow run deploy-free.yml --repo Mitun-S/MandiScreen
```

`auto` (the default) does the full refresh only when it is needed; choose `-f mode=full` to force one.

Measured on 23 December 2026: the full run took 10 minutes and a light run 2. GitHub rounds each job up to a whole minute,
so a day costs about 17 minutes and a month about 510. Public repositories pay nothing; a private one has 2,000 free minutes a month. A failed evening
adds up to two more full runs the next day.

Karnataka's market board does not answer GitHub's machines, so its arrival tonnages stop at 12 December and
drop off the pages when they are more than a week old. Prices do not depend on it. `python pipeline/arrivals.py --fresh` may
work from a computer in India.

## 2. Deploy by hand from your computer (any time)

```powershell
cd web; node scripts/today.ts; npm run build; cd ..
```

```powershell
.venv\Scripts\python.exe deploy\hf_static.py
```

`node scripts/today.ts` reads `DATA_GOV_KEY` from the environment; set it first in PowerShell with
`$env:DATA_GOV_KEY = "<your key>"` (or skip it to publish the saved prices only). `hf_static.py` reads the token from
`.env` (`HUGGING_FACE_ACCESS_TOKEN` or `HF_TOKEN`) and never prints it. `--private` keeps the Space to yourself.

## 3. Optional second host: Cloudflare Pages

Cloudflare's free plan needs no card. It runs `web/functions` next to the site, so today's price is asked for live
(`/api/live`) and votes can be kept (`/api/feedback`). `/api/health` tells the app what is on.

1. Sign up at https://dash.cloudflare.com (free plan).
2. **Account ID:** shown on the dashboard's right side (Workers & Pages → Overview). Save it as the GitHub secret
   `CLOUDFLARE_ACCOUNT_ID`.
3. **API token:** My Profile → API Tokens → Create Token → template **Edit Cloudflare Workers** (or a custom token
   with *Account → Cloudflare Pages → Edit*). Save it as the GitHub secret `CLOUDFLARE_API_TOKEN`.
4. Run the workflow. It creates the Pages project `mandiscreen` the first time; the site is
   `https://mandiscreen.pages.dev` if that name is free, otherwise Cloudflare adds a suffix (shown in the run log
   and the dashboard).
5. Today's price on request: Workers & Pages → mandiscreen → Settings → Variables and Secrets → add secret
   `DATA_GOV_KEY`. Redeploy (run the workflow).
6. Votes (optional): `cd web; npx wrangler kv namespace create FEEDBACK`, put the printed id into `web/wrangler.toml`
   (uncomment the `[[kv_namespaces]]` lines), commit, run the workflow.

## Hosts that need payment (21 December 2026)

| Host | Why not free here |
|---|---|
| Render web service or static site | A new Render account must add a card before creating any service. |
| Hugging Face Docker Space | Needs a PRO subscription (`docs/DEPLOY_HF_SPACE.md`). |
| GitHub Pages | Free only while the repository is public; a private one needs a paid GitHub plan. |

With a card or PRO later, the server version (`server/site.py`, `deploy/site.Dockerfile`) runs unchanged and adds
today's price on request plus lasting votes.
