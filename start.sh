#!/usr/bin/env bash
# HEATPRINT: one command to install (first run only), build if needed, and serve on http://127.0.0.1:8000
set -euo pipefail
cd "$(dirname "$0")"
PORT="${PORT:-8000}"
if [ ! -f data/processed/investigation_export/summary.json ] && [ ! -f demo/active.json ]; then
  echo "No observations found. HEATPRINT needs the demo/ folder (stored observations) or your own data in data/processed/. See README.md, Getting started."
  exit 1
fi
[ -x .venv-app/bin/python ] || python3 -m venv .venv-app
if ! .venv-app/bin/python -c "import fastapi, uvicorn, fpdf" 2>/dev/null; then
  if .venv-app/bin/python -m pip --version >/dev/null 2>&1; then .venv-app/bin/python -m pip install --quiet -r server/requirements.lock
  else uv pip install --quiet --python .venv-app/bin/python -r server/requirements.lock; fi
fi
[ -d web/node_modules ] || (cd web && npm ci --no-audit --no-fund)
if [ ! -f web/dist/index.html ] || [ -n "$(find web/src web/public web/index.html web/vite.config.ts web/package.json -newer web/dist/index.html -print -quit)" ]; then
  (cd web && npm run build)
fi
if [ ! -f data/processed/investigation_export/summary.json ]; then
  echo "Using the stored demo data in demo/ (real observations, not live)."
  [ -f demo/processed/map_annual_flare_latest.geojson ] || .venv-app/bin/python scripts/fetch_flare_layer.py || echo "The World Bank flare layer could not be downloaded. The app runs without it."
fi
echo "HEATPRINT is starting at http://127.0.0.1:${PORT}"
exec .venv-app/bin/python -m uvicorn server.main:app --host 127.0.0.1 --port "$PORT" --no-access-log
