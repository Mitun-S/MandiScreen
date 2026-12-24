# MandiScreen v3 — Dataset Download Guide (All 6 States × All 4 Crops)

## What Is Already Downloaded & Verified (Real Data, Zero Fabrication)

| Dataset | Source | Coverage | Status |
|---|---|---|---|
| **Onion, whole history** | `data.gov.in` (Agmarknet), downloaded 23 December 2026 with a personal key | **830,549 reports** since 2001, all 6 states, equal to the feed's own total in every state (`artifacts/reports/onion_history.json`) | Included (`data/raw/onion_feed_history.parquet`; the part since January 2023, which the app uses, is `data/raw/onion.csv.gz`; the 2014-2024 training set is `data/history/onion_training.parquet`) |
| **Onion history (2014–2024 + arrivals)** | Mendeley Data (`doi:10.17632/ds9jmxp9zy.1`, CC BY 4.0) | **209,077 rows**, **100% arrivals**, 5 wholesale states | Included (`data/history/onion_2014_2024.csv.gz`) |
| **Official daily arrivals** | KA (`krama.karnataka.gov.in`), MH (`msamb.com`), TS (`tgmarketing`) | **1,276 joined daily rows**, **100 matched markets**, **98.6% price agreement** | Included (`data/arrivals/arrivals.csv`) |
| **Weather controls (rain + temp max/min)** | Open-Meteo Historical Archive (ERA5, CC BY 4.0, free no-key) | Full regional grid cached (`2025-11-01` → `2026-12-16`; later days use the daily rain file `data/clean/rain.json`, without temperature) | Included (`data/clean/weather_full.json.gz` or `rain.json`) |
| **Tomato, potato, carrot, whole history** | `data.gov.in` (Agmarknet), with a personal key | Tomato 770,237, potato 543,945, carrot 516,810 reports since 2001, all 6 states | Included, cleaned (`data/parquet/feed_panel_*.parquet`) |
| **Indian onion policy regimes** | Verified DGFT / MoF notifications | 7 regimes (`2008–2027`, export duty / MEP / ban; **no statutory MSP exists for onion**) | Included (`policy_regimes.parquet`) |

---

## What Needs YOUR Download (Why It Wasn't Pulled Automatically)

- **The shared sample key of `data.gov.in`** returns only **10 rows per call**, so the full histories need a personal key (Option A). They are already included; download again only to start over.
- **Agmarknet 2.0 / Kaggle / eNAM** require a free browser account, API key, or interactive dropdown export. We never bypass login/rate-limit/CAPTCHA walls.

### Option A — Free Personal `DATA_GOV_KEY` (Recommended, ~2 min setup)
1. Register free at [data.gov.in](https://data.gov.in) → **My Account** → **API Key**.
2. Create `.env` in the repository root:
   ```env
   DATA_GOV_KEY=your_personal_key_here
   ```
3. Run:
   ```powershell
   .\.venv\Scripts\python.exe pipeline/crops.py history          # full history, once (about 3 hours)
   .\.venv\Scripts\python.exe pipeline/crops.py fetch --days 5    # the newest days
   .\.venv\Scripts\python.exe pipeline/refresh.py                 # rebuild, rescore every crop, run the tests
   ```
   *(With your own key, each API call returns **1,000 rows instead of 10** — 100× faster!)*

**On GitHub instead of your computer:** Actions, **Download price history**, Run workflow, choose the crop and one state or all.
It leaves one file per state with the row counts. For onion, put them in one folder (`<folder>/<STATE>/`) and run
`pipeline/onion_history.py <folder>`: it replaces the onion data only if every state is complete and agrees with the prices already held.

### Option B — Bulk CSV Downloads (Agmarknet / Kaggle / Mendeley)
1. Download daily price CSVs for **2024–2026** across `TN, KL, KA, AP, TS, MH`:
   - **Agmarknet:** [agmarknet.gov.in](https://agmarknet.gov.in) → Daily Price & Arrival Report → Vegetables (`Tomato`, `Potato`, `Carrot`, `Onion`)
   - **Kaggle:** Search *"Indian Agricultural Mandi Prices 2023-2025"* / *"Agmarknet India Commodity Prices"*
2. Drop files into:
   - `data/bulk/onion/`
   - `data/bulk/tomato/`
   - `data/bulk/potato/`
   - `data/bulk/carrot/`
3. Run:
   ```powershell
   .\.venv\Scripts\python.exe pipeline/ingest_bulk_csv.py
   .\.venv\Scripts\python.exe pipeline/refresh.py
   ```
   *(Automatically maps column aliases, normalizes `Keralam → Kerala`, drops invalid `low > high` / zero-price rows, deduplicates, and rebuilds DuckDB + Parquet + `data_audit.json`!)*

### Option C — Official eNAM lists (enables the eNAM vs other-markets slice)
enam.gov.in answers every address with the same fallback page (checked 20 and 21 December 2026), so the Ministry of
Agriculture's own lists on data.gov.in are used, with your key:
```powershell
.\.venv\Scripts\python.exe pipeline/enam.py          # data/raw/enam_mandis.csv + enam_state_counts.csv
.\.venv\Scripts\python.exe pipeline/db.py
.\.venv\Scripts\python.exe pipeline/enam.py slice    # artifacts/reports/enam_slice.json
```
The named list (September 2016) covers Telangana (44) and Andhra Pradesh (12) only; the per-state counts are from
31 October 2024. A listed market gets `enam_verified = true`; every other market stays `NULL` (unknown), never `false`.

---

## When To Run These Downloads
- **Before retraining Phase 3** for multi-crop collusion models (you need **≥125 daily reports per wholesale market** per crop — once Tomato/Potato/Carrot hit ≥125 days, our Phase 3 pipeline can train dedicated per-crop ensembles!).
- **Anytime later** without breaking Onion v3 (`pipeline/db.py` always preserves verified rows and updates `crop_coverage.parquet` + `data_audit.json` automatically).

## Andhra Pradesh: other official sources, tested 23 December 2026

The government feed itself is thin here: 11 tomato markets, 2 onion, 1 potato and no carrot market sent a price in the last 30 days. Three other official sources were tried:

| Source | Result |
|---|---|
| [Agmarknet 2.0](https://agmarknet.gov.in) | Its report requests carry a CAPTCHA, which asks for a person, not a program. Not used. It is also where the data.gov.in feed comes from, so it would add no new markets. |
| [Consumer Affairs daily prices](https://fcainfoweb.nic.in) | Its report page has a CAPTCHA too, and it gives one price per city, not per market. Not used. |
| AP Agricultural Marketing Department | The site did not answer. |

So nothing is filled in. The app says how many markets here report the crop and, where there are none, shows the nearest ones across the border.
