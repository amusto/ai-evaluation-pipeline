import hashlib
import json
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from shared.contracts import (
    CreateRunRequest,
    EvalRunRequested,
    RunStatusResponse,
)


class IdempotencyConflict(Exception):
    """The key already belongs to a different request."""


def create_run(conn: Connection, request: CreateRunRequest) -> UUID:
    payload = {
        "response_version": request.response_version,
        "dataset_version": request.dataset_version,
    }
    canonical_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    request_hash = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()
    proposed_run_id = uuid4()

    with conn.transaction():
        with conn.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                INSERT INTO runs (
                    run_id, response_version, dataset_version,
                    idempotency_key, request_hash
                )
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (idempotency_key) DO NOTHING
                RETURNING run_id
                """,
                (
                    proposed_run_id,
                    request.response_version,
                    request.dataset_version,
                    request.idempotency_key,
                    request_hash,
                ),
            )
            inserted = cursor.fetchone()

            if inserted is None:
                cursor.execute(
                    """
                    SELECT run_id, request_hash
                    FROM runs
                    WHERE idempotency_key = %s
                    """,
                    (request.idempotency_key,),
                )
                existing = cursor.fetchone()
                if existing is None:
                    raise RuntimeError("Run disappeared after an idempotency conflict")
                if existing["request_hash"] != request_hash:
                    raise IdempotencyConflict(
                        "This idempotency key was used with a different payload"
                    )
                return existing["run_id"]

            run_id = inserted["run_id"]
            event = EvalRunRequested(run_id=run_id, **payload)
            cursor.execute(
                """
                INSERT INTO events (run_id, event_type, payload)
                VALUES (%s, %s, %s)
                """,
                (run_id, "EvalRunRequested", Jsonb(event.model_dump(mode="json"))),
            )

    return run_id


def get_run(conn: Connection, run_id: UUID) -> RunStatusResponse | None:
    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            SELECT run_id, response_version, dataset_version, state
            FROM runs
            WHERE run_id = %s
            """,
            (run_id,),
        )
        row = cursor.fetchone()

    return RunStatusResponse.model_validate(row) if row is not None else None