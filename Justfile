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
  .\.venv\Scripts\granian.exe --interface asgi --host 127.0.0.1 --port 8000 --workers 1 backend.app:app

test:
  .\.venv\Scripts\pytest.exe tests/test_v3_pipeline.py -v
  node --test tests/names.test.mjs

build-web:
  cd web && npm run build
