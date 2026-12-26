set shell := ["pwsh", "-c"]

install:
  .\.venv\Scripts\python.exe -m pip install -r requirements-v3.txt
  cd web && npm install

refresh:
  .\.venv\Scripts\python.exe pipeline/refresh.py

ingest:
  .\.venv\Scripts\python.exe pipeline/ingest_daily.py

datasets:
  .\.venv\Scripts\python.exe pipeline/datasets.py

db:
  .\.venv\Scripts\python.exe pipeline/db.py

eval:
  .\.venv\Scripts\python.exe pipeline/train_eval.py

serve:
  .\.venv\Scripts\granian.exe --interface asgi --host 127.0.0.1 --port 8000 --workers 1 server.site:app

test:
  .\.venv\Scripts\python.exe -m pytest -q tests
  node --test tests/names.test.mjs tests/today.test.mjs tests/age.test.mjs tests/trip.test.mjs tests/bill.test.mjs tests/words.test.mjs

browser-test:
  node --test tests/app.browser.mjs tests/server.browser.mjs

lighthouse:
  .\.venv\Scripts\python.exe deploy/hf_static.py --pack-only web/dist
  node tests/lighthouse.mjs

api-types:
  .\.venv\Scripts\python.exe -m server.ts_types

image:
  .\.venv\Scripts\python.exe deploy/check_image.py

readme:
  .\.venv\Scripts\python.exe pipeline/readme_numbers.py
  node docs/screenshots.mjs

deck:
  .\.venv\Scripts\python.exe docs/deck.py

dossier:
  .\.venv\Scripts\python.exe docs/dossier/build.py

check:
  .\.venv\Scripts\ruff.exe check pipeline server deploy tests docs tools
  .\.venv\Scripts\mypy.exe server pipeline

build-web:
  cd web && npm run build
