#!/usr/bin/env bash
# Linux/macOS helper used to run the browser E2E test in CI-like environments.
# Starts the API (fresh seeded temp DB) and Vite, runs Playwright, stops everything.
set -u
cd "$(dirname "$0")/.."
export HEALTHTRACK_DATABASE_URL="sqlite:///$(mktemp -d)/e2e.db"
export HEALTHTRACK_SECRET_KEY=e2e-secret-key-0123456789-abcdefghijkl
PY=${PY:-.venv/bin/python}
$PY -m backend.app.seed > /dev/null
$PY -m uvicorn backend.app.main:app --port 8000 --log-level warning &
API_PID=$!
(cd frontend && npx vite --logLevel warn) &
UI_PID=$!
for i in $(seq 1 60); do curl -s localhost:5173/api/health >/dev/null 2>&1 && break; sleep 1; done
sleep 4  # let the ML model warm up
${E2E_PY:-python3} tests/e2e/e2e_ui.py
RC=$?
kill $API_PID $UI_PID 2>/dev/null
pkill -f "vite" 2>/dev/null
exit $RC
