#!/usr/bin/env bash
set -euo pipefail
cd /app/backend
if [ "${RUN_MIGRATIONS_ON_START:-false}" = "true" ]; then
  uv run --no-dev alembic upgrade head
fi
exec uv run --no-dev uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
