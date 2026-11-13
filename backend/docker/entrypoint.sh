#!/usr/bin/env bash
set -euo pipefail

if [[ "${RUN_MIGRATIONS:-true}" == "true" ]]; then
  echo "Running database migrations..."
  alembic upgrade head
fi

if [[ "${RUN_SEED:-true}" == "true" ]]; then
  echo "Seeding catalog and prompt registry (idempotent)..."
  python -m app.seed
fi

exec "$@"
