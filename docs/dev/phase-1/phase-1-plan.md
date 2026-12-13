# Phase 1 · Accept a run and persist the event

Status: **COMPLETE** — all steps implemented and verified.
Owner: Armando
Last updated: 2026-12-13

Day 1, morning. This phase is **entirely local** (FastAPI + PostgreSQL); no
Databricks is involved. The scaffold files are still empty, so Phase 1 also
carries the one-time project setup (dependencies, DB config).

See [`../phase-0/phase-0-decisions.md`](../phase-0/phase-0-decisions.md) for the
demo definition this builds on.

---

## Acceptance bar

From README line 30 and CLAUDE-HANDOFF.md line 24. Phase 1 is ready when the API:

- accepts a valid request and returns **202** with the run ID after the
  transaction commits,
- rejects invalid input,
- produces **exactly one run and one event** when the same request is submitted
  twice, **including under concurrent requests**, and
- the accepted run **survives an API restart**.

Idempotency contract: same key + same payload returns the original run ID; same
key + different payload returns **HTTP 409**.

---

## Cross-cutting decisions (settle these first)

These shape the schema and repository, so resolve them before writing code.

1. **Postgres driver + sync vs. async.**
   Recommended: **psycopg 3 (sync)** with a connection pool. Keeps the
   transaction code readable (the transaction boundary is the Warburg Pincus
   talking point) and still lets FastAPI run endpoints in a threadpool. Async
   (`asyncpg`) is more idiomatic FastAPI but adds concurrency complexity to the
   duplicate-submission test.
   > DECISION: driver and sync/async model.

2. **How the idempotency key arrives.**
   Client-supplied, as an `Idempotency-Key` header or a body field.
   Recommended: a **required body field** (`idempotency_key`) — simpler to
   validate with Pydantic and to test.
   > DECISION: header vs. body field.

3. **What is compared on reuse.**
   Store the canonicalized validated request (or a stable hash of it) alongside
   the key. Recommended: store a **SHA-256 of canonical JSON** in a column and
   compare hashes — cheap and exact.
   > DECISION: hash vs. full-payload compare.

4. **Migration mechanism.**
   `api/schema.sql` applied by a small idempotent script / `psql`, vs. Alembic.
   Recommended for a 2-day demo: **raw `schema.sql`** run once; cite Alembic as
   the production answer in the interview.
   > DECISION: raw schema.sql vs. Alembic.

5. **Run ID type.**
   Recommended: server-generated **UUID**, returned in the 202 body and used in
   the GET path.
   > DECISION: confirm UUID.

---

## Ordered steps

### Step 1 — Project setup and configuration
- **Files:** `pyproject.toml`, `.env.example`, optionally `api/config.py` or
  settings in `shared/`.
- **Do:** declare dependencies (`fastapi`, `uvicorn`, `pydantic`,
  `psycopg[binary,pool]`, `pytest`, `httpx` for the test client); add
  `DATABASE_URL` and pool settings to `.env.example`.
- **Decisions:** which cross-cutting choices land in config (driver, pool size).
- **Validate:** install succeeds; `python -c "import fastapi, psycopg"` works; a
  local Postgres is reachable with `DATABASE_URL`.

### Step 2 — Shared contracts
- **Files:** `shared/contracts.py`.
- **Do:** Pydantic models for the request (candidate/`response_version`,
  `dataset_version`, `idempotency_key`) and the status response; a `RunState`
  enum (`queued`, `running`, `succeeded`, `failed`); the evaluation-requested
  **event payload** shape. Reuse the field vocabulary from the Phase 0 doc so
  Phase 2 scorers line up.
- **Decisions:** exact request field names (match the README's "candidate
  version and dataset version"); which fields are required.
- **Validate:** import the models; construct a valid instance; confirm a bad
  instance raises `ValidationError`.

### Step 3 — Database schema
- **Files:** `api/schema.sql`.
- **Do:** `runs` table (UUID PK, candidate version, dataset version, state
  defaulting to `queued`, timestamps, `idempotency_key`, `request_hash`); an
  `events` / queue table for the evaluation-requested event (FK to run, payload,
  claim columns reserved for Phase 2 such as `claimed_at` / `available_at`). Add
  the **uniqueness constraint on `idempotency_key`** — this makes concurrent
  duplicates safe at the DB layer.
- **Decisions:** one `events` table that doubles as the Phase 2 queue
  (recommended — avoids a migration next phase) vs. separate; which claim
  columns to pre-provision now.
- **Validate:** apply `schema.sql` to a scratch DB; `\d runs` / `\d events` show
  the columns and the unique constraint.

### Step 4 — Repository (transaction + idempotency)
- **Files:** `api/repository.py`.
- **Do:** a function that, in **one transaction**, inserts the run and its
  evaluation-requested event and commits atomically; handle the
  unique-constraint violation on `idempotency_key` by looking up the existing
  run and comparing `request_hash` → same hash returns the existing run,
  different hash signals conflict. A `get_run(run_id)` read for status.
- **Decisions:** conflict strategy — `INSERT … ON CONFLICT DO NOTHING` then
  re-select, vs. catch the `UniqueViolation`. Both work; `ON CONFLICT` is
  cleaner under concurrency.
- **Validate:** unit-level — call the insert twice with the same key/payload in
  two transactions and assert exactly one run + one event exist; call with same
  key / different payload and assert the conflict signal.

### Step 5 — API endpoints
- **Files:** `api/main.py`.
- **Do:** `POST /eval-runs` → validate (422 on bad input), call the repository,
  return **202 with the run ID after commit**; map the conflict signal to
  **409**; map same-key-same-payload to the original run ID. `GET
  /eval-runs/{run_id}` → current state, or 404. Wire the connection pool to app
  lifespan.
- **Decisions:** 202 vs. 201 (README says **202** — honor it); conflict response
  body shape.
- **Validate:** run `uvicorn`, exercise via `/docs`: valid → 202 + run ID;
  malformed → 422; GET returns `queued`.

### Step 6 — Tests
- **Files:** `tests/test_api.py`.
- **Do:** cover the acceptance bar explicitly:
  - valid submission → 202 + run ID;
  - invalid input → 422;
  - **duplicate (same key + payload)** → one run and one event, original run ID
    returned;
  - **same key + different payload** → 409;
  - **concurrent duplicate** → still exactly one run + one event (run two
    submissions in parallel threads against real Postgres);
  - **restart persistence** → accepted run is still readable via GET after the
    app/process restarts.
- **Decisions:** test DB strategy — dedicated test database + truncate between
  tests; whether the concurrency test uses threads or a parallel client.
- **Validate:** `pytest tests/test_api.py` green. Per the handoff, the
  transaction and duplicate-submission checks must run **against PostgreSQL**,
  not a mock.

---

## Local vs. sandbox

Everything in Phase 1 runs locally. No Databricks access is required. The
transaction and duplicate-submission checks must run against a real PostgreSQL
instance (handoff line 35), not a mock.

---

## Phase 1 completion checklist

- [x] Project installs; FastAPI and psycopg import; local Postgres reachable
- [x] Contracts defined with `RunState` enum and event payload (Step 2)
- [x] Schema applied with `idempotency_key` unique constraint (Step 3)
- [x] Run + event inserted in one transaction; idempotency handled (Step 4)
- [x] POST returns 202 after commit; GET returns status; 422 on bad input (Step 5)
- [x] Same key + payload → original run ID; same key + different payload → 409
- [x] Concurrent double submission → exactly one run + one event
- [x] Accepted run survives an API restart
- [x] `pytest tests/test_api.py` green against real PostgreSQL
