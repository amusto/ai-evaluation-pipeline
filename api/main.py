import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request, status
from psycopg_pool import ConnectionPool

from api.repository import IdempotencyConflict, create_run, get_run
from shared.contracts import (
    CreateRunRequest,
    CreateRunResponse,
    RunStatusResponse,
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    with ConnectionPool(
        conninfo=os.environ["DATABASE_URL"],
        kwargs={"autocommit": True},
        min_size=1,
        max_size=4,
        open=False,
    ) as pool:
        pool.wait(timeout=5)
        app.state.db_pool = pool
        yield


app = FastAPI(title="AI Evaluation Pipeline", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/eval-runs", status_code=status.HTTP_202_ACCEPTED)
def submit_eval_run(
    payload: CreateRunRequest, request: Request
) -> CreateRunResponse:
    pool = request.app.state.db_pool

    try:
        with pool.connection() as conn:
            run_id = create_run(conn, payload)
    except IdempotencyConflict as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This idempotency key was already used with a different payload.",
        ) from exc

    return CreateRunResponse(run_id=run_id)


@app.get("/eval-runs/{run_id}")
def read_eval_run(run_id: UUID, request: Request) -> RunStatusResponse:
    pool = request.app.state.db_pool

    with pool.connection() as conn:
        run = get_run(conn, run_id)

    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evaluation run not found.",
        )

    return run