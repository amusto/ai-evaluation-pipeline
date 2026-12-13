# Phase 1 · Accept a run and persist the event

**Status:** In progress. Steps 1–2 completed. Step 3 is next.  
**Owner:** Armando  
**Last updated:** 2026-12-13

Day 1, morning. This phase runs locally with FastAPI and PostgreSQL. The build starts with local dependencies, PostgreSQL, and a minimal API, then adds run persistence and tests.

See [Phase 0 decisions](../phase-0/phase-0-decisions.md) for the demo definition.

## Acceptance criteria

From README line 30 and CLAUDE-HANDOFF.md line 24. Phase 1 is ready when the API:

- Accepts a valid request and returns HTTP 202 with the run ID after the transaction commits.
- Rejects invalid input.
- Creates exactly one run and one event when the same request is submitted twice, including concurrent submissions.
- Preserves the accepted run across an API restart.

The same idempotency key and payload return the original run ID. The same key with a different payload returns HTTP 409.

## Design decisions and recommendations

| Decision | Recommendation | Current direction |
| --- | --- | --- |
| PostgreSQL driver and execution model | Use synchronous psycopg 3 with a connection pool. FastAPI can run synchronous endpoints in a thread pool, and the transaction boundary stays easy to explain in the interview. | Synchronous psycopg 3 or an async driver such as asyncpg |
| Idempotency key location | Use a required client-supplied `idempotency_key` body field for straightforward Pydantic validation and testing. | Body field used in Step 2 |
| Payload comparison | Store a SHA-256 hash of the validated request serialized as canonical JSON. Compare it when a key is reused. | Hash or full canonical payload |
| Migration | Apply `api/schema.sql` with `psql` or a small script for the two-day demo. Discuss Alembic as an option for production migrations. | Raw SQL used in the Step 3 walkthrough |
| Run ID | Generate a UUID on the server. Return it in the 202 response and accept it in the GET path. | UUID used in Step 2 |

## Implementation steps

### Step 1 — Project setup and configuration

**Pattern or concept** — Environment isolation and externalized configuration — use `.venv` for Python dependencies and `.env` for local settings, then smoke-test the database connection and API startup separately.

- **Files** — `pyproject.toml`, `.env.example`, and optionally `api/config.py` or settings in `shared/`.
- **Work** — Declare `fastapi`, `uvicorn`, `pydantic`, `psycopg[binary,pool]`, `pytest`, and `httpx` for the test client. Add `DATABASE_URL` and pool settings to `.env.example`.
- **Run in order** — Create `.venv` and install dependencies. Put `compose.yaml` and `.env` in the project root and run `docker compose up -d --wait postgres`. Verify `DATABASE_URL` from host Python. Create `api/main.py` with a FastAPI `app` and `GET /health` before running `./start-local.sh`.
- **Validate** — Confirm the Python connection reaches `ai_evaluation`, then run `curl -fsS http://127.0.0.1:8000/health` and expect `{"status":"ok"}`.

### Step 2 — Shared contracts

**Pattern or concept** — Typed contracts and boundary validation — use Pydantic to validate incoming data and give the API and worker a shared vocabulary for run state and events.

- **File** — `shared/contracts.py`.
- **Work** — Define Pydantic models for the request, status response, and evaluation-requested event payload. The request identifies the response version, dataset version, and idempotency key according to the chosen API contract. Define `RunState` with `queued`, `running`, `succeeded`, and `failed`. Use Phase 0 terminology so Phase 2 scorers align with the contracts.
- **Contract used** — `CreateRunRequest` requires `response_version`, `dataset_version`, and `idempotency_key`. The run ID is a UUID.
- **Validated** — The baseline request was accepted, and the whitespace-only idempotency key raised `ValidationError`.

### Step 3 — Database schema

**Pattern or concept** — Database-enforced integrity — primary, foreign, and unique keys protect run identity, event ownership, and idempotency even when multiple requests write concurrently.

- **File** — `api/schema.sql`.
- **Work** — Define `runs` with a UUID primary key, version fields, state defaulting to `queued`, timestamps, a unique `idempotency_key`, and the proposed `request_hash`. Define an event table with a run foreign key and payload. Enforce one event per `(run_id, event_type)`. Introduce worker claim fields with the Phase 2 implementation.
- **Run** — Apply `api/schema.sql` once to a fresh database using `psql` inside Compose or `./start-local.sh --init-db`.
- **Validate** — Apply the schema to a scratch database. Inspect the tables with `\d runs` and `\d events`, including the unique constraint.

### Step 4 — Repository transaction and idempotency

**Pattern or concept** — Repository pattern, atomic transactions, and idempotency — keep SQL behind a persistence interface, commit the run and event together, and return the original run ID on a matching retry.

- **File** — `api/repository.py`.
- **Work** — Insert the run and its evaluation-requested event in one transaction. On key reuse, retrieve the original run and compare the stored payload hash. Return the existing run on a match and signal conflict on a mismatch. Add `get_run(run_id)` for status.
- **Decision** — Choose between `INSERT … ON CONFLICT DO NOTHING` followed by a lookup and handling `UniqueViolation`. The plan recommends `ON CONFLICT`.
- **Validate** — Submit the same key and payload in two transactions against PostgreSQL and verify one run and one event. Submit a changed payload with the same key and verify the conflict. Force the event insert to fail and verify that the run insert rolls back.

### Step 5 — API endpoints

**Pattern or concept** — Thin HTTP handlers and lifecycle-managed resources — translate repository outcomes into HTTP responses and open and close the database pool with the app.

- **File** — `api/main.py`.
- **Work** — Wire the connection pool into the app lifespan. `POST /eval-runs` returns 202 with the run ID after commit, 422 for invalid input, and 409 for a reused key with a different payload. A matching retry returns the original run ID. `GET /eval-runs/{run_id}` returns the current state or 404.
- **Decision** — Keep the README's 202 response and confirm the 409 response body.
- **Validate** — Start Uvicorn. Use `/docs` to submit valid and invalid requests and confirm GET returns `queued` for the accepted run.

### Step 6 — Tests

**Pattern or concept** — Integration testing — use real PostgreSQL to verify transaction, concurrency, and restart behavior at the API boundary.

- **File** — `tests/test_api.py`.
- **Work** — Test 202 and run ID, 422 for invalid input, sequential duplicates, 409 for conflicting payloads, concurrent duplicates, and persistence after an API restart.
- **Decision** — Confirm database isolation and cleanup, such as a dedicated test database with truncation between tests. Choose how to submit two requests in parallel.
- **Validate** — Run `pytest tests/test_api.py` against real PostgreSQL. Verify both duplicate cases leave exactly one run and one event, retries return the original run ID, and the restarted API can retrieve the accepted run.

## Local scope

Phase 1 uses local FastAPI and PostgreSQL. Databricks validation starts in Phase 3. Transaction and duplicate-submission tests require a real PostgreSQL instance.

## Phase 1 completion checklist

- [x] Project installs, local PostgreSQL is reachable, and `GET /health` responds.
- [x] Shared contracts are in place. A valid request passes and a blank idempotency key is rejected.
- [ ] Schema is applied with a unique idempotency key.
- [ ] Run and event commit atomically.
- [ ] POST returns 202 after commit, GET returns status, and invalid requests return 422.
- [ ] Matching retries return the original run ID. Changed payloads with the same key return 409.
- [ ] Concurrent duplicate requests leave exactly one run and one event.
- [ ] Accepted runs survive an API restart.
- [ ] `pytest tests/test_api.py` passes against real PostgreSQL.
