# MandiScreen architecture map

Short reference for anyone extending the project. Details live in the code and in
`docs/MandiScreen_v4_Engineering_Dossier.pdf`.

| Layer | What | Where |
|---|---|---|
| L1 client | React 19 + Vite PWA, ECharts, MapLibre, service worker offline cache, 7 languages | `web/src/`, `web/public/sw.js` |
| L2 API / DB | Litestar on Granian, msgspec types, DuckDB (analytics, read-only) + SQLite WAL (feedback, offers, alerts, audit) | `backend/`, `pipeline/db.py` |
| L3 engine | Causal Huber–Imhof screens, LightGBM/ExtraTrees/logistic ensemble, isotonic/Platt calibration, conformal threshold, SHAP, ONNX | `pipeline/features.py`, `pipeline/train_eval.py`, `pipeline/train_multicrop.py` |
| L4 agent / cloud / ops | Case agent with verifier gate, storage/secret/scheduler adapters (local, Azure, AWS), CI, federated simulation | `backend/agent/`, `backend/adapters/`, `.github/workflows/`, `pipeline/fl_sim.py` |

## Data flow

1. Ingest (`pipeline/ingest_*.py`, `pipeline/fetch*.py`) → raw files under `data/`.
2. `pipeline/db.py` builds `data/mandiscreen.duckdb` and Parquet snapshots.
3. `pipeline/train_eval.py` (onion) and `pipeline/train_multicrop.py` (tomato, potato, carrot) write models to
   `data/model/`, reports to `eval_report.json` and `artifacts/`.
4. `backend/app.py` serves everything under `/api/v1/*`; the web app reads only the API and keeps an offline copy.

## Commands

See `Justfile`: `just db`, `just eval`, `just serve`, `just test`, `just build-web`.

## Rules

- `SEED = 42` everywhere (`pipeline/config.py:seed_everything`).
- Never shuffle time series; splits are grouped by market, state or time.
- Secrets only from environment variables (`.env` is git-ignored; `.env.example` lists names).
