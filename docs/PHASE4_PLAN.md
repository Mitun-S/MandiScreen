# Phase 4 plan: a typed, hardened API for every crop

Written 21 December 2026, after Phases 1-3 were finished and deployed to Render as a dynamic web service.
Phase 4 builds the server; Phase 5 switches the web app to it.

**Built on 24 December 2026.** What differs from the plan below, and why:

- **The server stays in `server/`**, not `backend/`, and its needs are in `requirements-site.txt` (no scikit-learn, pandas or DuckDB: the
  server reads the published files and predicts with LightGBM and NumPy alone). `requirements-v3.txt` holds training and tests.
- **No ONNX in the server.** LightGBM's own text file is one library less and gives exactly the published scores.
- **Your own prices need 125 days, not 25.** Sent only 25 prices, the model called all 14 flagged markets normal. With the
  market's own history it agrees with the published verdict for 88 (carrot) to 99 (potato) markets in 100. With less it answers "not enough days".
- **Verdicts older than 60 days are no longer shown.** Building this turned up 28 markets, reporting a few times a year,
  whose verdict came from prices months or years old. They now say there are too few recent prices.
- **The app keeps reading prices from files**, also on the server ([why](ARCHITECTURE.md)). It uses the API for today's price, votes and the PDF.
- **Fonts are Anek**, as in the app, instead of Noto.
- **Not deployed:** hosting a server free without a card was not possible, so the public site stays the static one. The image is built and
  checked on GitHub at every push (`deploy/check_image.py`).
- The IDE drafts were not committed. Their useful ideas are rebuilt here; the drafts themselves are kept on the owner's computer.

## Where things stand

| Piece | State today |
|---|---|
| Data (Phase 2) | Full government-feed history for onion, tomato, potato, carrot in 6 states; DuckDB + Parquet; eNAM lists joined. |
| Models (Phase 3) | One saved model per crop in the pickle-free `mandiscreen-stack/1` format (`data/model/<crop>/stack.json` + LightGBM text + ONNX), tested on locked 2025-2026 prices. |
| App | React PWA reading static JSON (`web/public/data`), 7 languages, all four crops, served by the Render web service `mandiscreen` (`deploy/site.Dockerfile`). |
| Server endpoints | `server/site.py` on Render: the app, `/api/live` and `/api/feedback`, ported from the original Cloudflare functions without the shared sample key. Votes are kept only with lasting storage (`FEEDBACK_DB`). Phase 4 turns this into the typed `/api/v1` server and keeps these two routes working. |
| IDE drafts | `backend/app.py` (Litestar, 795 lines), `Dockerfile`, `render.yaml`, `tests/test_v3_pipeline.py`, `web/src/{api.ts, LiveScreenTester, OverviewPanel, ShapChart, VectorMap}.tsx` and hunks in `Check.tsx`, `Extra.tsx`, `MapPage.tsx`, `index.css`, `sw.js`, `package.json`. Uncommitted. |

Open flaws Phase 4 closes: F1 (server half), F13, F14, F15, F19, F46. Phase 5 closes F1 (client half), F16, F17, F28, F29, F30.

## What to keep from the IDE drafts

Audited 21 December 2026. No random or made-up values were found; the problems are staleness and safety.

| Draft | Verdict | Why |
|---|---|---|
| `backend/app.py` routes and shapes | Keep the route list, rewrite the inside | Loads `v3_ensemble.pkl` with `pickle.loads` (unsafe, and the file no longer exists, so `/screen` crashes); onion-only model; untyped dict replies. |
| SQLite WAL tables (`feedback`, `crowd_offers`, `ingestion_runs` in `pipeline/db.py`) | Keep | Already committed and tested. |
| Hashed client id for votes | Keep, add a rotating salt and 2-day retention | Matches the privacy rule of the Cloudflare function. |
| `backend/report.typ` (Typst PDF) | Keep, add Indic fonts | Today it would print English only; the app has 7 languages. |
| `Dockerfile` | Rewrite | Copies all of `data/` (1.2 GB, mostly `data/bulk`) into the image (F13); runs as root; installs dev tools (Faker, hypothesis) at runtime. |
| `render.yaml` | Rewrite | Must describe the live `mandiscreen` web service as it is (Docker, `deploy/site.Dockerfile`, `/healthz`) and keep `autoDeploy: false`. |
| `tests/test_v3_pipeline.py` | Done | Its five pipeline tests now live in `tests/test_layer3_properties.py` (derandomized); its API test is rewritten in step 7. |
| `web/src` drafts | Phase 5 | English-only and onion-only panels; technical wording for farmers ("v3 Ensemble Explainability", "SQLite WAL"); MapLibre needs outside map tiles. |

## Steps

Each step ends with tests passing and one commit. Steps 1-3 can run in parallel; the rest are in order.

### 1. Runtime and image (F13)
- Split `requirements-v3.txt` into `requirements-runtime.txt` (litestar, granian, msgspec, numpy, pandas, duckdb, lightgbm, scikit-learn, onnxruntime, typst) and `requirements-dev.txt` (pytest, hypothesis, ruff, schemathesis, Faker). Pin every version.
- `.dockerignore`: `data/bulk`, `data/history/*.csv.gz` once in Parquet, `.venv`, `web/node_modules`, `**/__pycache__`, `.env`, `*.duckdb.wal`.
- Multi-stage Dockerfile: build the web app, then a slim Python stage that copies only `pipeline/`, `backend/`, `data/model/`, `data/parquet/`, `web/dist`, `web/public/data`. Run as a non-root user, read-only root filesystem except `/data/state`.
- **Done when** the image is under 600 MB (target) and starts in under 20 s locally.

### 2. Model loading without pickle (F46)
- One `ModelRegistry` that loads `data/model/<crop>/stack.json` for all four crops with `Stack.load`, checks each file's sha256 against `artifacts/eval_manifest.json`, and refuses to start on a mismatch.
- ONNX is used for the LightGBM member only when a start-up parity check matches the text model to 1e-6 on the saved example block; otherwise the text model is used and `/health` says so.
- **Done when** `/api/v1/health` lists four crops with their model hashes and the parity result.

### 3. Typed contracts (F14)
- `msgspec.Struct` for every request and reply: `Market`, `MarketDetail`, `Series`, `Explain`, `CropEvaluation`, `Feedback`, `LivePrice`, `Problem` (RFC 9457 errors).
- OpenAPI generated from those types, with examples taken from real published markets.
- Generate `web/src/api-types.ts` from the OpenAPI document (used in Phase 5), so the app and the server cannot drift.
- **Done when** every route has a schema in `/schema/openapi.json` and the generated TypeScript compiles.

### 4. Routes (all crops, same answers as the static files)
| Route | Source | Notes |
|---|---|---|
| `GET /api/v1/health` | registry, data dates | model hashes, data as-of per crop, parity result |
| `GET /api/v1/crops` | `crops/available.json` + onion index | markets, judged, as-of, tested results with 95% ranges |
| `GET /api/v1/markets?crop=&state=&flag=&cursor=` | published JSON | paginated; filters validated against known values |
| `GET /api/v1/markets/{id}` | published JSON | exactly the published market object |
| `GET /api/v1/markets/{id}/series` | `series/<id>.json` | |
| `GET /api/v1/markets/{id}/explain` | saved model, TreeSHAP | must equal the published `top_shap` for the newest block |
| `GET /api/v1/evaluation/{crop}` | eval reports | Macro-F1, rings found, real flags, by state, eNAM slice |
| `POST /api/v1/screen` | saved model | 25 own prices + 25 nearby prices, both validated (positive, finite, same length); answers with the same bands and guards as the app; rate-limited |
| `GET /api/v1/live?market=` | data.gov.in | port of `functions/api/live.ts`: only published ids (no open proxy), own `DATA_GOV_KEY` from the environment and never the shared sample key, 15-minute cache, the same "belongs to this market" checks |
| `POST/GET /api/v1/feedback` | SQLite | one vote per (hashed client, market, day): a unique constraint, so a repeat answers 200 without counting twice (F15) |
| `GET /api/v1/markets/{id}/report.pdf` | Typst | the chosen language, with Indic fonts bundled |
- Crowd-reported offer prices (`/offers`) wait for Phase 6, when there is moderation and an action loop; collecting them before then would be data nobody reviews.

### 5. Hardening
- Request size cap (16 KB), strict JSON, unknown fields rejected.
- Rate limits per hashed client: 60 reads/min, 10 writes/min, 5 screens/min.
- Security headers: CSP (self only), `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`; CORS only for the site's own origin.
- Logs: JSON, no IP addresses, no keys; request id on every reply.
- Votes older than 2 days lose their client hash; daily SQLite backup (F33 overlaps).

### 6. Persistence on Render (owner's decision)
Votes must survive restarts and redeploys, and a free Render web service has no lasting disk. Options:
1. **Web service with a persistent disk for SQLite** (recommended; paid plan): the simplest, and the code and tests stay the same as locally.
2. Render Postgres for votes: a second store to run, and different SQL from local tests.
3. Keep votes on a free tier and accept losing them on restart: not acceptable for feedback that will become labels (step 9).
Check current Render plan limits and prices at decision time.

### 7. Tests
- Contract tests for every route and error (Litestar `TestClient`), including unknown market 404, bad filters 422, oversized body 413, rate limit 429.
- Parity tests: for every crop, `GET /markets/{id}` equals the published JSON, and `/explain` equals the published `top_shap`.
- Property fuzzing from the OpenAPI document (schemathesis), derandomized and seeded, in CI (F18 overlap).
- Live-price tests against recorded data.gov.in replies, never the network in CI.

### 8. Deploy
- The same `mandiscreen` web service gains the `/api/v1` routes (one service, one URL): health check moves to `/api/v1/health`, `autoDeploy: false`, `DATA_GOV_KEY` set in the dashboard, never in git.
- Until Phase 5 the app keeps reading its saved files, so a failing API route never takes the pages down.

### 9. Toward F3 (rings never seen)
The models find copy-with-a-discount rings only 9% of the time when such rings were left out of training. Two honest ways up, both measured before anything ships:
- **Field labels:** the feedback votes, plus a reviewer marking flagged stretches as checked/not checked, become real labels. Retrain only when there are enough (target 200 reviewed stretches), and report the result separately from planted rings.
- **A rule screen beside the AI:** "the gap to nearby markets stopped changing" judged against real markets only (no ring labels), at a 2% limit. Measure leave-one-ring-type-out recall and the extra real flags it costs; ship it only if real flags stay under 6% in every state. **Measured in Stage 3 (24 December 2026): it finds far more of these rings, but on 2025-2026 prices some states go over 6%, so it is not switched on.** Numbers in `docs/MODEL_CARD.md`.

## Gates for calling Phase 4 done
- All routes typed, documented and tested; parity with the static files for all four crops.
- No pickle anywhere; model hashes checked at start.
- Image under 600 MB, no dev tools inside, runs as non-root.
- `/api/live` and `/api/feedback` keep working through the switch to `/api/v1`, with no shared sample key.
- `pytest`, `ruff` and the web build pass in CI; the dossier is rebuilt with Phase 4 marked DONE and F13, F14, F15, F19, F46 closed.
- Deployed only on the owner's command.

## Risks
| Risk | What we do |
|---|---|
| data.gov.in slow or down (it returned 502 errors on 21 December) | 15-minute cache, saved replies, the app works without today's price |
| A free web service sleeps when idle, so the first visit after a quiet spell is slow | The page is cached by the app's service worker for return visits; a paid plan removes the sleep (and is needed for the vote disk anyway) |
| Typst PDFs in Indic scripts | Bundle Noto fonts; a test renders one PDF per language |
| Model and data drift between API and static files | Parity tests in CI; both read the same files |
