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
  node --test tests/names.test.mjs tests/today.test.mjs tests/age.test.mjs tests/words.test.mjs

readme:
  .\.venv\Scripts\python.exe pipeline/readme_numbers.py
  node docs/screenshots.mjs

build-web:
  cd web && npm run build
