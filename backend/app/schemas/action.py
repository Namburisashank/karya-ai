
from typing import Any, Literal
from uuid import UUID

from pydantic import Field

from ..core.enums import (
    ActionStatus,
    ActionType,
    RiskLevel,
)
from .common import (
    RequestSchema,
    ResponseSchema,
    UTCDateTime,
)


class ActionResponse(ResponseSchema):

    id: str

    workflow_id: str

    sequence_number: int

    action_type: ActionType

    title: str

    description: str

    status: ActionStatus

    risk_level: RiskLevel

    parameters: dict[str, Any]

    depends_on: list[str] = Field(
        default_factory=list,
    )

    requires_approval: bool

    is_first_move: bool

    attempt_count: int

    approved_at: UTCDateTime | None = None

    rejected_at: UTCDateTime | None = None

    result: dict[str, Any] | None = None

    external_reference_id: str | None = None

    error_message: str | None = None

    started_at: UTCDateTime | None = None

    completed_at: UTCDateTime | None = None

    created_at: UTCDateTime

    updated_at: UTCDateTime


class ActionApprovalPreview(ResponseSchema):

    connection_id: UUID | None = None

    connection_email: str | None = None

    action_id: UUID

    action_type: ActionType

    title: str

    description: str

    risk_level: RiskLevel

    parameters: dict[str, Any]

    payload_hash: str = Field(
        pattern=r"^[a-f0-9]{64}$",
    )


class ActionApprovalRequest(RequestSchema):

    decision: Literal["approve", "reject"]

    payload_hash: str = Field(
        pattern=r"^[a-f0-9]{64}$",
    )

    reason: str | None = Field(
        default=None,
        max_length=1000,
    )


class ActionApprovalResponse(ResponseSchema):

    action_id: UUID

    decision: Literal["approve", "reject"]

    status: ActionStatus

    decided_at: UTCDateTime

    message: str
