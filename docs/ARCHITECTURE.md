# MandiScreen architecture map

Short reference for anyone extending the project. Details live in the code and in
`docs/MandiScreen_v4_Engineering_Dossier.pdf`.

| Layer | What | Where |
|---|---|---|
| L1 client | React 19 + Vite PWA, hand-written SVG charts and map, service worker offline cache, 7 languages | `web/src/`, `web/public/sw.js` |
| L2 API / DB | Typed API on Litestar (`/api/v1`, `server/`): markets, reasons, your own prices, today's price, votes in SQLite, a PDF report in 7 languages. DuckDB for analysis (`pipeline/db.py`) | `pipeline/db.py`, `server/` |
| L3 engine | Causal Huber–Imhof screens, LightGBM/ExtraTrees/logistic/IsolationForest ensemble, isotonic/Platt calibration, per-state split-conformal limits, TreeSHAP, pickle-free saved models, ONNX | `pipeline/features.py`, `pipeline/injections.py`, `pipeline/stack.py`, `pipeline/ml_stats.py`, `pipeline/train_eval.py`, `pipeline/train_multicrop.py`, `pipeline/score_markets.py`, `pipeline/crop_publish.py`, `pipeline/publish_crops.py` |
| L4 agent / cloud / ops | CI, training and the daily refresh on GitHub Actions; alerts, case agent, run list, federated simulation; Azure and AWS adapters (tested against stand-ins only) | `.github/workflows/`, `pipeline/{alerts,agent,runs,fl_sim}.py`, `server/{cloud,backup,push,jobs}.py`, `deploy/` |

## Data flow

1. Ingest (`pipeline/ingest_*.py`, `pipeline/fetch*.py`) → raw files under `data/`. `pipeline/crops.py history` downloads every
   tomato, potato and carrot row the government feed holds for the six states (2001 onwards, page-boundary days refetched so
   counts match the feed exactly) into git-ignored `data/bulk/<crop>/`. `pipeline/ingest_kaggle_verified.py` cleans those and the
   Kaggle files with one shared rule set into tracked `data/parquet/feed_panel_<crop>.parquet` and `market_panel_2023_2026.parquet`.
   `pipeline/ingest_daily.py` folds each day's new rows into the same panels. `pipeline/onion_history.py` brings in the whole
   onion history after checking it, and rebuilds the onion prices the app uses (since 2023) and the 2014-2024 training set
   `data/history/onion_training.parquet` from it. `pipeline/rename_audit.py` finds markets the feed renamed; accepted pairs live in
   `pipeline/names.py` (`SAME_PLACE`) and `pipeline/rejoin.py` applies them to every table.
2. `pipeline/db.py` builds `data/mandiscreen.duckdb` and Parquet snapshots.
3. `pipeline/train_eval.py` (onion) and `pipeline/train_multicrop.py` (tomato, potato, carrot) write models to
   `data/model/<crop>/` (LightGBM text + `stack.npz` + `stack.json` with sha256), reports to `eval_report.json`,
   `artifacts/eval_report.json` and `artifacts/eval_manifest.json`. All four crops are measured by the same code,
   `pipeline/evaluate.py`. Settings are chosen on 2014-2024 prices only by `pipeline/experiments.py`
   (`artifacts/reports/experiments.json`), and `pipeline/model_card.py` writes `docs/MODEL_CARD.md` from the results. Training runs
   on GitHub (`.github/workflows/train.yml`), one job per crop.
4. `pipeline/score_markets.py` rescores the newest onion prices with the saved model (no training) and
   `pipeline/score.py` writes the onion JSON. `pipeline/publish_crops.py` does the same for tomato, potato and carrot with
   their own saved models (`pipeline/crop_publish.py`, shared with training, writes the crop JSON and price series).
   Markets silent for over 30 days go to `web/public/data/stopped/` (`pipeline/archive.py`), and `pipeline/coverage.py` counts
   every crop and state from the published pages. `pipeline/alerts.py` then compares them with the pages before and lists what
   changed, and `pipeline/agent.py` opens a case for every flagged market: fixed steps, a list of allowed look-ups, every number
   in the text checked against the data, and a person at the end. No language model is used unless `AGENT_WRITER=claude`.
   `pipeline/enam.py` joins the Ministry's eNAM lists (data.gov.in) and measures the eNAM slice.
   `pipeline/refresh.py` runs the whole chain and the tests; `pipeline/ingest_daily.py` fetches the newest days of
   all four crops (`pipeline/newest.py`: from 10 days ago, or from the last day held when a state was missed), merges them,
   rebuilds the pages with the saved models and records each run.
   On GitHub this happens every evening (`.github/workflows/deploy-free.yml`). `pipeline/keep.py` carries the grown data and
   the last good pages from run to run in the GitHub release `data-latest`, on top of the copies in git, and refuses to
   publish pages that go back in time or lose more than 15% of a crop's markets. Pages made by other code or data than the
   current commit are rebuilt by themselves. The app counts a price's age from today (`web/src/age.ts`).
5. Today the web app reads those JSON files (`web/public/data/`), kept offline by its service worker. Online it is a free Hugging Face static Space: today's prices are fetched at
   build time by `web/scripts/today.ts` (`docs/DEPLOY_FREE.md`). Where a server can run, `server/site.py`
   serves the app and the typed API, described at `/schema/openapi.json`:
   - `server/schema.py` holds every request and reply as a type; `python -m server.ts_types` turns them into
     `web/src/api-types.ts`, and the app does not compile when the two disagree.
   - `server/models.py` loads the four saved models without pickle and stops the start when a file's sha256 differs from the one
     written at training. It explains any published verdict from `web/public/data/facts/`, and judges prices a visitor sends.
   - `server/guard.py` limits requests per visitor and minute, gives each reply an id and logs without addresses.
     `PROXY_HOPS` says how many proxies stand in front, so a visitor cannot pretend to be someone else.
   - `server/votes.py` counts one vote per person, market and day; the salt for the hash changes daily and is deleted after two.
   - `server/report.py` with `report.typ` makes the one-page PDF.
   - `server/fresh.py` takes newer pages from the daily job's release once an hour, and refuses pages scored by another model than
     the server holds. `server/push.py` sends empty notifications: the phone reads what to say from the published alerts, so the
     push service never learns which market. `server/backup.py` copies the database each day without the vote hashes.
     `server/reviews.py` lets the owner close a case and keeps a log. Settings: [SERVER.md](SERVER.md).
   - `pipeline/verdict.py` holds the rules that turn a score into a verdict, shared by the daily refresh and the server.

   The app still reads markets and price lines from the published files, also on the server: the API answers from the very same
   files (`tests/test_api.py` compares every market), and files are what a phone can keep for offline use. It uses the API
   for what files cannot do: today's price, votes and the PDF. A server image starts with the prices of the day it was built, then takes the newer ones.

6. `pipeline/runs.py` adds a line to `artifacts/runs.jsonl` for each training, experiment and simulation: code, seed, libraries, prices
   used, settings, results. Lines marked `imported` are from before the list existed and have no exact time. The daily job keeps
   its own list, `refreshes.jsonl`, in the release. `pipeline/fl_sim.py` is a simulation of federated learning; the site does not use it.

## Commands

See `Justfile`: `just db`, `just eval`, `just serve`, `just test`, `just build-web`.

## Rules

- `SEED = 42` everywhere (`pipeline/config.py:seed_everything`).
- Never shuffle time series; splits are grouped by market, state or time.
- Never pickle models: `stack.Stack.save/load` writes plain arrays and refuses files whose sha256 changed.
- Synthetic-label metrics, unseen-shape checks and real-world checks are reported separately.
- Secrets only from environment variables (`.env` is git-ignored; `.env.example` lists names).
