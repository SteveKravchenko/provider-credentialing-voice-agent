#!/bin/sh
# Applies migrations, optionally loads demo data, then starts the API.
set -eu

if [ "${CREDVOICE_MIGRATE_ON_START:-true}" = "true" ]; then
    alembic upgrade head
fi

if [ "${CREDVOICE_SEED_DEMO:-false}" = "true" ]; then
    python -m app.cli import-leie --sample
    python -m app.cli seed-demo
fi

exec uvicorn app.main:app \
    --host 0.0.0.0 \
    --port "${PORT:-8000}" \
    --proxy-headers \
    --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-*}" \
    --timeout-graceful-shutdown 20
