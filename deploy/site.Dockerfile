# MandiScreen dynamic website: the built app + the typed API with the four saved models (server/). For Render, a Hugging Face Docker
# Space (deploy/hf_space.py) or your own computer. Build context: the repository root.
#   docker build -f deploy/site.Dockerfile -t mandiscreen .
#   docker run --rm -p 10000:10000 --read-only --tmpfs /tmp mandiscreen      then open http://localhost:10000
# deploy/check_image.py builds it and checks size, user, start time and answers; CI runs that on every push.

FROM node:24-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONHASHSEED=42 PORT=10000
# LightGBM needs the OpenMP library. PROXY_HOPS=1: the host puts one proxy in front, which adds the visitor's real address.
ENV PROXY_HOPS=1
# The daily job publishes new prices and verdicts here; the server takes them once an hour (server/fresh.py). Empty: stay as built.
ENV PAGES_URL=https://github.com/Mitun-S/MandiScreen/releases/download/data-latest
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements-site.txt requirements-v3.txt ./
RUN pip install --no-cache-dir -r requirements-site.txt -c requirements-v3.txt
COPY pipeline/names.py pipeline/config.py pipeline/features.py pipeline/facts.py pipeline/stack.py pipeline/verdict.py pipeline/keep.py pipeline/
COPY data/model/onion/ data/model/onion/
COPY data/model/tomato/ data/model/tomato/
COPY data/model/potato/ data/model/potato/
COPY data/model/carrot/ data/model/carrot/
COPY data/model/multicrop_eval_report.json data/model/
COPY artifacts/eval_manifest.json artifacts/
COPY web/src/i18n/ web/src/i18n/
COPY server/ server/
COPY --from=web /src/web/dist web/dist
# uid 1000: Hugging Face runs Docker Spaces as user 1000. Votes are kept only when FEEDBACK_DB points at lasting storage (a Render disk at /var/data).
RUN useradd --create-home --uid 1000 site && mkdir -p /var/data && chown site /var/data
USER site
EXPOSE 10000
CMD ["sh", "-c", "exec granian --interface asgi --host 0.0.0.0 --port ${PORT} --workers 1 server.site:app"]
