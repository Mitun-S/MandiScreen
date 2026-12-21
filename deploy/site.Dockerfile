# MandiScreen dynamic website: the built app + /api/live + /api/feedback (server/site.py). Render web service or Hugging Face Docker Space (deploy/hf_space.py).
# Build context: the repository root.  docker build -f deploy/site.Dockerfile .

FROM node:24-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONHASHSEED=42 PORT=10000
WORKDIR /app
COPY requirements-site.txt requirements-v3.txt ./
RUN pip install --no-cache-dir -r requirements-site.txt -c requirements-v3.txt
COPY pipeline/names.py pipeline/names.py
COPY server/ server/
COPY --from=web /src/web/dist web/dist
# uid 1000: Hugging Face runs Docker Spaces as user 1000. Votes are kept only when FEEDBACK_DB points at lasting storage (a Render disk at /var/data).
RUN useradd --create-home --uid 1000 site && mkdir -p /var/data && chown site /var/data
USER site
EXPOSE 10000
CMD ["sh", "-c", "exec granian --interface asgi --host 0.0.0.0 --port ${PORT} --workers 1 server.site:app"]
