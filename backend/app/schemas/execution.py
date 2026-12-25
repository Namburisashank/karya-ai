
from typing import Any
from uuid import UUID

from pydantic import Field, model_validator

from ..core.enums import (
    ActionStatus,
    LogLevel,
    WorkflowStatus,
)
from .common import (
    ResponseSchema,
    UTCDateTime,
)


class ToolExecutionResult(ResponseSchema):

    success: bool

    message: str = Field(
        min_length=1,
        max_length=3000,
    )

    data: dict[str, Any] = Field(
        default_factory=dict,
    )

    artifact_ids: list[UUID] = Field(
        default_factory=list,
    )

    external_reference_id: str | None = None

    error_code: str | None = None

    retryable: bool = False

    @model_validator(mode="after")
    def validate_result(self):

        if self.success:

            if self.error_code is not None:
                raise ValueError(
                    "Successful execution cannot "
                    "contain an error code."
                )

            if self.retryable:
                raise ValueError(
                    "Successful execution cannot "
                    "be marked retryable."
                )

        else:

            if not self.error_code:
                raise ValueError(
                    "Failed execution must contain "
                    "an error code."
                )

        return self


class ActionExecutionResponse(ResponseSchema):

    action_id: UUID

    status: ActionStatus

    result: ToolExecutionResult | None = None

    completed_at: UTCDateTime | None = None


class WorkflowExecutionResponse(ResponseSchema):

    workflow_id: UUID

    status: WorkflowStatus

    completed_actions: int = Field(ge=0)

    failed_actions: int = Field(ge=0)

    pending_approvals: int = Field(ge=0)

    total_actions: int = Field(ge=0)

    message: str


class ExecutionLogResponse(ResponseSchema):

    id: str

    workflow_id: str

    action_id: str | None = None

    level: LogLevel

    event_type: str

    message: str

    details: dict[str, Any] = Field(
        default_factory=dict,
    )

    created_at: UTCDateTime
