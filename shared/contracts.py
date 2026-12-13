from enum import Enum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints


NonBlankString = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1)
]


class RunState(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class RunSpec(BaseModel):
    response_version: NonBlankString
    dataset_version: NonBlankString


class CreateRunRequest(RunSpec):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: NonBlankString


class CreateRunResponse(BaseModel):
    run_id: UUID


class RunStatusResponse(RunSpec):
    run_id: UUID
    state: RunState


class EvalRunRequested(RunSpec):
    run_id: UUID