#!/usr/bin/env sh
# Production start (Dockerfile CMD): bring the database schema up to date, then serve the API and the built frontend.
#
#   alembic connects as the owner (MIGRATION_DATABASE_URL); a migration that's already applied is skipped.
#   --proxy-headers: take the visitor's address from X-Forwarded-For, but ONLY when the request comes from an
#   address in FORWARDED_ALLOW_IPS. On Render the container is reachable only through Render's load balancer, so
#   FORWARDED_ALLOW_IPS='*' is correct there; anywhere else, list your proxy's address (docs/DEPLOY.md).
set -eu
cd "$(dirname "$0")/.."
alembic upgrade head
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" \
  --proxy-headers --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}" --no-server-header
