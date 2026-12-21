# MandiScreen v3 — Dataset Download Guide (All 6 States × All 4 Crops)

## What Is Already Downloaded & Verified (Real Data, Zero Fabrication)

| Dataset | Source | Coverage | Status |
|---|---|---|---|
| **Onion daily (recent + long histories)** | `data.gov.in` (Agmarknet) | **70,744 rows**, 393 markets, ALL 6 states (`TN, KL, KA, AP, TS, MH`) | Included (`data/raw/onion.csv.gz`) |
| **Onion history (2014–2024 + arrivals)** | Mendeley Data (`doi:10.17632/ds9jmxp9zy.1`, CC BY 4.0) | **209,077 rows**, **100% arrivals**, 5 wholesale states | Included (`data/history/onion_2014_2024.csv.gz`) |
| **Official daily arrivals** | KA (`krama.karnataka.gov.in`), MH (`msamb.com`), TS (`tgmarketing`) | **1,276 joined daily rows**, **100 matched markets**, **98.6% price agreement** | Included (`data/arrivals/arrivals.csv`) |
| **Weather controls (rain + temp max/min)** | Open-Meteo Historical Archive (ERA5, CC BY 4.0, free no-key) | Full regional grid cached (`2025-11-01` → `2026-12-16`) | Included (`data/clean/weather_full.json.gz` or `rain.json`) |
| **Tomato / Potato / Carrot (current sample)** | `data.gov.in` shared sample key | Tomato: 6 states (`11,136` rows), Potato: 4 states (`1,813` rows), Carrot: 3 states (`556` rows) | Included (`data/crops/*.jsonl`) |
| **Indian onion policy regimes** | Verified DGFT / MoF notifications | 7 regimes (`2008–2027`, export duty / MEP / ban; **no statutory MSP exists for onion**) | Included (`policy_regimes.parquet`) |

---

## What Needs YOUR Download (Why It Wasn't Pulled Automatically)

- **`api.data.gov.in` shared sample key** returns only **10 rows per call** and timed out (`ReadTimeout`) during live probing.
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
