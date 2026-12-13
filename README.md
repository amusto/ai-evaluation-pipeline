# AI Evaluation Pipeline

Build an interview demo that accepts an evaluation run through Python/FastAPI, processes it asynchronously, and reports the results in Databricks. Compare two versions of a mock manufacturing assistant on six synthetic cases. Plant a regression where the candidate reports a conveyor is running despite receiving no usable status. Trace the failed check from the API run ID to the Databricks result.

Aim for an end-to-end demo by Day 2. Use Day 3, if available, for deeper Databricks practice and interview rehearsal.


## What we’ll build

```mermaid
flowchart TD
    API["FastAPI"] --> DB["PostgreSQL run and event"]
    DB --> Worker["Python worker"]
    Worker --> Eval["MLflow evaluation"]
    Eval --> Delta["Databricks Bronze"]
    Delta --> Report["SQL regression report"]
```


## Proposed monorepo

| Area | Responsibility |
|---|---|
| API | Validate requests, accept runs, and expose run status |
| Worker | Claim durable events, evaluate responses, and publish results |
| Shared contracts | Define run states, event payloads, and result fields used by the API and worker |
| Evaluation | Version the synthetic cases, canned responses, and MLflow scorers |
| Databricks | Define the Delta results table, comparison view, and permissions |
| Tests | Verify API behavior, score expectations, failure recovery, and delivery |

Use FastAPI and Pydantic for the API, PostgreSQL for operational state and the event queue, MLflow for evaluation, and Databricks Delta for analytical results. Run the API and worker as separate processes from the same repository. A PostgreSQL-backed queue keeps the demo small and lets us show atomic submission and durable processing.

## Phase 0 · Confirm access and agree on the demo

**Day 1, first session.** Identify a Databricks sandbox catalog, schema, and SQL warehouse. Verify connectivity and confirm who can create the table and view, write results, and grant access. Agree on the six synthetic cases and the expected baseline and candidate scores before building.

**Ready when** the expected failed case is written down and the Databricks access path has been tested. If workspace access is delayed, continue with a local results sink and carry Databricks delivery forward as an open checkpoint.

## Phase 1 · Accept a run and persist the event

**Day 1, morning.** Define a POST endpoint to accept a candidate version and dataset version and a GET endpoint for run status. Persist the run and its evaluation-requested event in one transaction. Return HTTP 202 with the run ID after that transaction commits. Define queued, running, succeeded, and failed states. Use an idempotency key so a retry of the same request returns the original run ID and reuse with a different request returns a conflict.

**Ready when** the API accepts a valid request, rejects invalid input, and creates a single run and event when the same request is submitted twice. The accepted run must survive an API restart.

## Phase 2 · Execute a repeatable evaluation

**Day 1, afternoon.** Have a separate worker claim queued events and run MLflow on canned baseline and candidate responses. Start with deterministic checks for output structure, expected classification, and escalation when evidence is insufficient. Capture results by case and scorer with the dataset, candidate, and scorer versions. Persist outcomes locally so delivery can retry against the same results.

**Ready when** the baseline passes the agreed checks, the candidate fails the planted case, and repeating the evaluation produces the same outcomes. Separately track evaluation outcomes and pipeline status. A completed run can contain failed checks.

## Phase 3 · Deliver results to Databricks

**Day 2, morning.** Publish each run's case-level results to a sandbox Delta table. Use a stable key composed of run ID, case ID, and scorer name to make repeated writes safe. Build a SQL view that compares the baseline and candidate on the same dataset and scorer versions and shows pass-to-fail changes. Mark the run succeeded only after the destination write is confirmed.

**Ready when** both runs land in Databricks, the comparison identifies the expected regression, and a reported failure can be traced back to the API run ID.

## Phase 4 · Prove recovery and rehearse

**Day 2, afternoon.** Use bounded retries for transient delivery failures and allow interrupted work to be reclaimed. Exercise a temporary sink failure and a replay after a successful destination write. Use FastAPI's interactive docs and a Databricks SQL query as the demo surfaces.

**Ready when** delivery recovers after a retry, replay leaves result counts unchanged, and the five-minute demo shows submission, status, results, and the regression.

## Phase 5 · Deepen the demo if Day 3 is available

1. **Unity Catalog.** Test separate writer and reader identities. Verify that the reader can query the report and is denied both writes to the results table and creation of tables or views in the schema. Record which permissions were actually tested.
2. **Lakebase.** If an instance is available, point the operational state at it and repeat the transaction, idempotency, and recovery checks. Otherwise, rehearse the PostgreSQL design and its relevance as the accepted alternative.
3. **Databricks orchestration.** If access allows, schedule a Databricks Job to validate landed results and inspect its run history. Keep the SQL view as the core reporting surface.
4. **Interview rehearsal.** For AWS, lead with the scorer that caught the regression and explain the limits of the synthetic dataset. For Warburg Pincus, lead with the FastAPI transaction boundary, asynchronous worker, replay behavior, and Databricks permissions.

**FastAPI practice questions.** Use these to rehearse the API contract, Pydantic validation, and asynchronous processing for Warburg Pincus #815. [Python FastAPI interview questions](https://www.google.com/search?q=python+fastapi+interview+questions)

## Interview skills covered

| Skill | Evidence from the project |
|---|---|
| Formal AI evaluation · AWS #800 | A named framework, a versioned dataset, and a reproducible regression caught by a specific scorer |
| Lakebase · Warburg Pincus #815 | A PostgreSQL implementation and a Lakebase validation only if access is available |
| Unity Catalog · Warburg Pincus #815 | A least-privilege design and, with access, observed allowed and denied operations |
| AI/ML engineering · AWS #800 | Evaluation workflow design, traceability, and release-quality signals from an interview prototype |
| Databricks operations · Warburg Pincus #815 | Delta delivery, a SQL warehouse query, and a replay demonstration |
| Python/FastAPI · Warburg Pincus #815 | Typed API contracts, transactional event creation, and a separate worker with error recovery |

## Decisions to refine

- **Sandbox.** Confirm which Databricks workspace and identities to use. This determines when the governance checks can run.
- **Scoring.** Agree on the six cases and how strict the insufficient-data check should be. Keep live model calls outside the core demo so we can reproduce the results.
- **Day 3 priority.** Default to Unity Catalog and rehearsal. Move Lakebase up if an instance is available, or Databricks Jobs up if orchestration is the interview focus.
