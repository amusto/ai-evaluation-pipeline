import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from api.main import app


@pytest.fixture
def test_dsn(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn or conninfo_to_dict(dsn).get("dbname") != "ai_evaluation_test":
        pytest.fail("Set TEST_DATABASE_URL to the ai_evaluation_test database")

    monkeypatch.setenv("DATABASE_URL", dsn)
    return dsn


@pytest.fixture
def client(test_dsn):
    with TestClient(app) as api_client:
        yield api_client


@pytest.fixture
def payload():
    return {
        "response_version": "baseline",
        "dataset_version": "v1",
        "idempotency_key": f"phase-1-test-{uuid4()}",
    }


def submit(client, payload):
    response = client.post("/eval-runs", json=payload)
    assert response.status_code == 202, response.text
    return UUID(response.json()["run_id"])


def assert_one_committed_run_and_event(dsn, key, run_id):
    # An independent connection can only see committed rows.
    with psycopg.connect(dsn, connect_timeout=5) as conn:
        runs = conn.execute(
            "SELECT run_id FROM runs WHERE idempotency_key = %s",
            (key,),
        ).fetchall()
        events = conn.execute(
            "SELECT event_type FROM events WHERE run_id = %s",
            (run_id,),
        ).fetchall()

    assert runs == [(run_id,)]
    assert events == [("EvalRunRequested",)]


def test_accepts_run_and_exposes_status(client, payload, test_dsn):
    run_id = submit(client, payload)
    assert_one_committed_run_and_event(
        test_dsn, payload["idempotency_key"], run_id
    )

    response = client.get(f"/eval-runs/{run_id}")
    assert response.status_code == 200
    assert response.json() == {
        "run_id": str(run_id),
        "response_version": "baseline",
        "dataset_version": "v1",
        "state": "queued",
    }


def test_rejects_blank_idempotency_key(client, payload):
    response = client.post(
        "/eval-runs", json={**payload, "idempotency_key": "   "}
    )
    assert response.status_code == 422


def test_matching_retry_returns_original_run(client, payload, test_dsn):
    run_id = submit(client, payload)

    assert submit(client, payload) == run_id
    assert_one_committed_run_and_event(
        test_dsn, payload["idempotency_key"], run_id
    )


def test_changed_payload_returns_conflict(client, payload, test_dsn):
    run_id = submit(client, payload)
    response = client.post(
        "/eval-runs", json={**payload, "response_version": "candidate"}
    )

    assert response.status_code == 409
    assert_one_committed_run_and_event(
        test_dsn, payload["idempotency_key"], run_id
    )


def test_concurrent_matching_requests_create_one_run(client, payload, test_dsn):
    ready = Barrier(2, timeout=5)

    def submit_at_same_time():
        ready.wait()
        return submit(client, payload)

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(submit_at_same_time)
        second = executor.submit(submit_at_same_time)
        first_id = first.result()
        second_id = second.result()

    assert first_id == second_id
    assert_one_committed_run_and_event(
        test_dsn, payload["idempotency_key"], first_id
    )


def test_unknown_run_returns_not_found(client):
    assert client.get(f"/eval-runs/{uuid4()}").status_code == 404


def test_run_survives_app_lifespan_restart(test_dsn, payload):
    with TestClient(app) as before:
        run_id = submit(before, payload)

    with TestClient(app) as after:
        response = after.get(f"/eval-runs/{run_id}")

    assert response.status_code == 200
    assert response.json()["run_id"] == str(run_id)
    assert response.json()["state"] == "queued"