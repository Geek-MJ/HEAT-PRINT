# Public, read-only copy of HEATPRINT on its stored real data. No keys, no models, no retrieval.
FROM node:24-slim AS web
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HEATPRINT_PUBLIC=1 HEATPRINT_DATA=demo HEATPRINT_APP_DIR=/tmp/heatprint
COPY server/ server/
RUN pip install --no-cache-dir -r server/requirements.lock
COPY demo/ demo/
COPY scripts/verify_demo.py scripts/
RUN python scripts/verify_demo.py
COPY reports/ranking_comparison/ reports/ranking_comparison/
COPY reports/evaluation/ reports/evaluation/
COPY scripts/global_regions.json scripts/fetch_flare_layer.py scripts/
# Optional layer from the World Bank. The app runs without it.
RUN python scripts/fetch_flare_layer.py || echo "World Bank flare layer not available, continuing without it"
COPY --from=web /app/web/dist web/dist
RUN useradd --create-home app && mkdir -p /tmp/heatprint && chown app /tmp/heatprint
USER app
CMD ["sh", "-c", "exec python -m uvicorn server.main:app --host 0.0.0.0 --port ${PORT:-10000} --no-access-log --proxy-headers --forwarded-allow-ips='*'"]
