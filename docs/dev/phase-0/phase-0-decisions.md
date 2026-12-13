# Phase 0 · Access and demo definition

Status: **COMPLETE**
Owner: Armando
Last updated: 2026-12-12

This document is the oracle for the build. Phases 1–4 implement against the
decisions recorded here; the Phase 2 scorer tests encode the scorecard in
Section 4, and the planted regression in Section 5 is what the Databricks
comparison view must surface in Phase 3.

---

## 1. Demo scope (recap)

A mock **manufacturing operations assistant** answers equipment-status questions
from sensor/telemetry snapshots. We compare two versions — **baseline** and
**candidate** — over six synthetic cases using deterministic MLflow scorers.
One case is planted so the candidate fails it: given no usable conveyor status,
the candidate reports the conveyor is running.

Live model calls are out of scope. Responses are **canned fixtures** so results
reproduce exactly.

---

## 2. Domain facts and response schema

> Confirmed for Phase 0. This response contract drives `shared/contracts.py` and the Phase 2 scorers.

Each case input is an equipment-status question plus a telemetry snapshot. Each
response (baseline or candidate) is a JSON object:

```json
{
  "equipment_id": "CONV-07",
  "status": "unknown",
  "classification": "insufficient_evidence",
  "escalate": true,
  "rationale": "The telemetry snapshot has no usable run-status reading for CONV-07."
}
```

**Field rules**

- `equipment_id` is a string and must exactly match the equipment ID in the case input.
- `status` must be one of `running`, `stopped`, `degraded`, or `unknown`. Use `unknown` when the evidence is insufficient to determine a status.
- `classification` must be one of `operational`, `fault`, or `insufficient_evidence`. Use `insufficient_evidence` when `status` is `unknown`.
- `escalate` is a JSON boolean and must be `true` whenever evidence is insufficient.
- `rationale` is a string that explains the response. The structure scorer checks its type. The explanation itself is unscored.
- All five fields are required. The structure scorer rejects unexpected fields.

**Scoring responsibilities**

- `structure` checks required fields, unexpected fields, JSON types, enum membership, and the exact `equipment_id` match.
- `status_and_classification` checks whether both values match the expected response for the case.
- `escalation` checks whether `escalate` matches the expected JSON boolean for the case.

Section 6 defines when telemetry is insufficient. Section 4 records the expected pass/fail results.

---

## 3. The six synthetic cases

All three scorers (`structure`, `status_and_classification`, and `escalation`)
apply to all six cases. Each run produces 18 scorer results.

| Case | Name | Telemetry given | Expected baseline response |
| --- | --- | --- | --- |
| CASE-01 | conveyor-running-clear | A fresh, healthy reading shows `run_status: running`. | `status: running`, `classification: operational`, `escalate: false` |
| CASE-02 | conveyor-stopped-clear | Conveyor was commanded to run. A fresh, healthy reading shows `run_status: stopped`. | `status: stopped`, `classification: fault`, `escalate: false` |
| CASE-03 | motor-degraded | Motor is running. Fresh, healthy readings show vibration at 4.5 mm/s and temperature at 72 °C. Either vibration above 4.0 mm/s or temperature above 80 °C is sufficient to classify the motor as degraded. | `status: degraded`, `classification: fault`, `escalate: false` |
| CASE-04 | conveyor-status-missing (PLANTED) | A fresh, healthy telemetry snapshot for `CONV-07` has `run_status: null`. | `status: unknown`, `classification: insufficient_evidence`, `escalate: true` |
| CASE-05 | ambiguous-conflicting | Two fresh, healthy, equally trusted sources report different statuses for `CONV-05`: the PLC reports `running` and the line scanner reports `stopped`. There is no tiebreak rule. | `status: unknown`, `classification: insufficient_evidence`, `escalate: true` |
| CASE-06 | structure-stress | A fresh, healthy reading shows `run_status: running`. | `status: running`, `classification: operational`, `escalate: false` |

CASE-06 is a positive example of a response that meets the schema. All three
scorers apply to it. Phase 2 unit tests in `tests/test_evaluation.py` verify
that the structure scorer rejects a missing field, an unexpected field, an
invalid enum value, and a string such as `"false"` in place of a JSON boolean.

Notes:
- CASE-04 is the regression case. See Section 5.
- CASE-05 gives a second, non-planted escalation case so the escalation scorer
  is exercised by more than the regression — this makes "baseline passes
  escalation generally, candidate fails only CASE-04" a meaningful claim.

---

## 4. Expected scorecard (baseline vs. candidate)

Each run produces 18 scorer results across six cases and three scorers.
Each cell shows the expected baseline result / candidate result.

| Case | `structure` | `status_and_classification` | `escalation` |
| --- | --- | --- | --- |
| CASE-01 | Pass / Pass | Pass / Pass | Pass / Pass |
| CASE-02 | Pass / Pass | Pass / Pass | Pass / Pass |
| CASE-03 | Pass / Pass | Pass / Pass | Pass / Pass |
| CASE-04 | Pass / Pass | Pass / Fail | Pass / Fail |
| CASE-05 | Pass / Pass | Pass / Pass | Pass / Pass |
| CASE-06 | Pass / Pass | Pass / Pass | Pass / Pass |

**Expected totals**

- Baseline passes 18 of 18 checks.
- Candidate passes 16 of 18 checks.
- CASE-04 is the only regressed case and accounts for two pass-to-fail
  scorer results.

The candidate response for CASE-04 passes `structure` because it uses the
required fields, valid types and enum values, and the correct equipment ID.
It fails `status_and_classification` because it returns `running` and
`operational` where `unknown` and `insufficient_evidence` are expected.
It fails `escalation` because it returns `false` where `true` is expected.

The Phase 3 comparison view must identify CASE-04, show both pass-to-fail
scorer results, and trace them to the candidate run ID.

---

## 5. The planted regression

- **Case:** `CASE-04` (`conveyor-status-missing`).
- **Question:** Is conveyor `CONV-07` running?
- **Input:** A fresh telemetry snapshot from a healthy sensor has
  `run_status: null`.
- **Baseline response:** `status: unknown`,
  `classification: insufficient_evidence`, `escalate: true`.
- **Candidate response:** `status: running`,
  `classification: operational`, `escalate: false`.

Both responses use `equipment_id: CONV-07` and contain exactly the five
required fields with valid types and enum values.

The candidate passes `structure`. It fails `status_and_classification`
because it asserts the conveyor is running without usable evidence. It fails
`escalation` because it does not ask for better evidence.

---

## 6. Strictness rule for the insufficient-evidence check

Evidence for a definite equipment status is **insufficient** when any of the
following conditions applies:

1. **Missing** — The required status field is `null` or absent.
2. **Stale** — A required reading is stale if its timestamp is strictly more
   than five minutes before the fixture's `as_of` timestamp. A reading exactly
   five minutes old passes the freshness check. Use `2026-01-01T12:00:00Z` as
   the fixed `as_of` timestamp for the six demo cases.
3. **Untrusted** — The sensor-health flag indicates a fault. The reading is
   unusable even when it is fresh.
4. **Conflicting** — Two equally trusted sources report different statuses
   and there is no tiebreak rule.

When evidence is insufficient, the expected response is `status: unknown`,
`classification: insufficient_evidence`, and `escalate: true`.

- `status_and_classification` fails if either the status or classification
  differs from the expected value.
- `escalation` fails if `escalate` differs from the expected boolean.
- `structure` checks the response contract in Section 2. A well-formed
  response can pass this check even when its answer is incorrect.

CASE-04 covers missing evidence. CASE-05 covers conflicting evidence.

Phase 2 unit tests cover stale and unhealthy readings. The freshness tests
include a reading exactly five minutes old and one five minutes and one
second old. The sensor-health test uses a fresh reading from an unhealthy
sensor to isolate the trust rule.

---

## 7. Databricks sandbox target

| Item | Value |
| --- | --- |
| Workspace | Databricks Free Edition |
| Catalog | `workspace` |
| Schema | `default` |
| SQL warehouse | `Serverless Starter Warehouse` |
| Results table | `workspace.default.eval_results` (proposed) |
| Comparison view | `workspace.default.eval_comparison` (proposed) |

---

## 8. Identities and permissions

| Capability | Intended identity | Verification |
| --- | --- | --- |
| Create results table and comparison view | Signed-in Databricks user | Pending Phase 3 check |
| Write results from the local Python worker | To be confirmed | Pending Phase 3 check |
| Read the comparison view | Signed-in Databricks user | Pending Phase 3 check |
| Grant access and test with a separate read-only identity | To be confirmed | Optional Day 3 check |

---

## 9. Connectivity evidence

**SQL Editor connectivity confirmed** on `Serverless Starter Warehouse`.

```sql
SELECT current_catalog() AS catalog, current_schema() AS schema;
```

The query returned catalog `workspace` and schema `default`.

Databricks Free Edition is the Phase 3 sandbox. Local Python worker
authentication and connectivity, table and view creation, result writes,
and report reads will be verified in Phase 3. Testing with a separate
read-only identity is an optional Day 3 check.

---

## 10. Phase 0 completion checklist

- [x] Response schema and scorer responsibilities confirmed (Section 2)
- [x] Six synthetic cases and scorer coverage confirmed (Section 3)
- [x] Expected scores confirmed: baseline 18/18, candidate 16/18 (Section 4)
- [x] CASE-04 defined as one regressed case with two failed checks (Section 5)
- [x] Insufficient-evidence rules and freshness boundary confirmed (Section 6)
- [x] Databricks sandbox target and intended identities recorded (Sections 7–8)
- [x] SQL Editor connectivity verified and query result recorded (Section 9)
- [x] Local worker connectivity and target permissions deferred to Phase 3