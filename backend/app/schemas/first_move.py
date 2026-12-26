
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import ResponseSchema


class FirstMoveReason(StrEnum):

    SELECTED = "selected"
    NO_ACTIONS = "no_actions"
    WORKFLOW_NOT_ELIGIBLE = "workflow_not_eligible"
    FIRST_MOVE_ALREADY_STARTED = "first_move_already_started"
    NO_ELIGIBLE_ACTION = "no_eligible_action"


class FirstMoveSkipReason(StrEnum):

    INVALID_ACTION = "invalid_action"
    INVALID_STATUS = "invalid_status"
    ALREADY_ATTEMPTED = "already_attempted"
    UNSUPPORTED_TOOL = "unsupported_tool"
    TOOL_NOT_IMPLEMENTED = "tool_not_implemented"
    APPROVAL_REQUIRED = "approval_required"
    UNSAFE_RISK_LEVEL = "unsafe_risk_level"
    CONNECTION_REQUIRED = "connection_required"
    DEPENDENCY_NOT_COMPLETED = "dependency_not_completed"
    INVALID_DEPENDENCY = "invalid_dependency"
    INVALID_PARAMETERS = "invalid_parameters"


class FirstMoveSkippedAction(ResponseSchema):

    action_id: str

    sequence_number: int

    reason: FirstMoveSkipReason


class FirstMoveDecision(ResponseSchema):

    selected: bool

    workflow_id: str

    action_id: str | None = None

    sequence_number: int | None = None

    action_type: str | None = None

    reason: FirstMoveReason

    message: str

    normalized_parameters: dict[str, Any] | None = None

    skipped_actions: list[FirstMoveSkippedAction] = Field(
        default_factory=list,
    )
