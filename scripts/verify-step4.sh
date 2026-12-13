#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

if [[ ! -f .env || ! -x .venv/bin/python ]]; then
  printf 'Expected .env and .venv/bin/python in the project root.\n' >&2
  exit 1
fi

set -a
source ./.env
set +a

: "${DATABASE_URL:?Set DATABASE_URL in .env}"

.venv/bin/python - <<'PY'
import os
from uuid import uuid4

import psycopg
from psycopg.errors import CheckViolation

from api.repository import IdempotencyConflict, create_run, get_run
from shared.contracts import CreateRunRequest, RunState

dsn = os.environ["DATABASE_URL"]
payload = {
    "response_version": "baseline",
    "dataset_version": "v1",
    "idempotency_key": f"step-4-{uuid4()}",
}

with psycopg.connect(dsn, autocommit=True, connect_timeout=5) as conn:
    run_id = create_run(conn, CreateRunRequest(**payload))

# Use a new connection to confirm the first submission committed.
with psycopg.connect(dsn, autocommit=True, connect_timeout=5) as conn:
    retry_id = create_run(conn, CreateRunRequest(**payload))
    assert retry_id == run_id, "Matching retry returned a different run ID"

    try:
        changed = {**payload, "response_version": "candidate"}
        create_run(conn, CreateRunRequest(**changed))
    except IdempotencyConflict:
        print("PASS: Changed payload rejected for the same key")
    else:
        raise AssertionError("Expected an idempotency conflict")

    run = get_run(conn, run_id)
    assert run is not None and run.state == RunState.QUEUED

    run_count = conn.execute(
        "SELECT count(*) FROM runs WHERE idempotency_key = %s",
        (payload["idempotency_key"],),
    ).fetchone()[0]
    event_count = conn.execute(
        "SELECT count(*) FROM events WHERE run_id = %s",
        (run_id,),
    ).fetchone()[0]

    assert (run_count, event_count) == (1, 1), (run_count, event_count)
    print("PASS: Matching retry returned the original ID; one queued run and one event")

rollback_key = f"step-4-rollback-{uuid4()}"

with psycopg.connect(dsn, autocommit=True, connect_timeout=5) as conn:
    # This session's temporary table shadows events and rejects the insert.
    conn.execute("""
        CREATE TEMP TABLE events (
            run_id UUID,
            event_type TEXT,
            payload JSONB,
            CHECK (false)
        )
    """)
    try:
        create_run(
            conn,
            CreateRunRequest(**{**payload, "idempotency_key": rollback_key}),
        )
    except CheckViolation:
        pass
    else:
        raise AssertionError("Expected the event insert to fail")

    run_count = conn.execute(
        "SELECT count(*) FROM runs WHERE idempotency_key = %s",
        (rollback_key,),
    ).fetchone()[0]
    assert run_count == 0, "The run survived the failed event insert"
    print("PASS: Failed event insert rolled back the run")
PY