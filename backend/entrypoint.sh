#!/bin/sh
set -eu

mkdir -p /app/data

echo "[caia-backend] Running Alembic migrations..."
alembic upgrade head

echo "[caia-backend] Starting FastAPI server (uvicorn, 1 worker)..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
