#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

if [[ $# -gt 1 || ( $# -eq 1 && "$1" != "--init-db" ) ]]; then
  printf 'Usage: bash start-local.sh [--init-db]\n' >&2
  exit 2
fi

if [[ ! -f .env || ! -x .venv/bin/python ]]; then
  printf 'Create .env and install the project dependencies into .venv first.\n' >&2
  exit 1
fi

# Use a local .env you control, with shell-compatible KEY=value assignments.
set -a
source ./.env
set +a
: "${DATABASE_URL:?Set DATABASE_URL in .env}"

if [[ ${1:-} == "--init-db" && ! -s api/schema.sql ]]; then
  printf 'Complete api/schema.sql before using --init-db.\n' >&2
  exit 1
fi

docker compose up -d --wait postgres

if [[ ${1:-} == "--init-db" ]]; then
  docker compose exec -T postgres sh -c '
    exec psql -v ON_ERROR_STOP=1 --single-transaction --file=- \
      --username "$POSTGRES_USER" --dbname "$POSTGRES_DB"
  ' < api/schema.sql
fi

exec .venv/bin/python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
