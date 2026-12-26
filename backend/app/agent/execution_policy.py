"""Pure policy checks and deterministic hashes for approved tool inputs."""
import hashlib
import hmac
import json
from collections.abc import Mapping
from typing import Any

from ..core.enums import ActionStatus, ActionType, WorkflowStatus
from ..core.exceptions import KaryaError
from ..tools.base import ToolDefinition


ACTIVE_WORKFLOW_STATES = frozenset({
    WorkflowStatus.READY, WorkflowStatus.NEEDS_INPUT,
    WorkflowStatus.AWAITING_APPROVAL, WorkflowStatus.RUNNING,
})
UNCLAIMED_STATES = frozenset({
    ActionStatus.PENDING, ActionStatus.READY, ActionStatus.BLOCKED,
})
LOCAL_ACTIONS = frozenset({
    ActionType.GENERATE_DOCUMENT, ActionType.PREPARE_EMAIL,
    ActionType.GENERATE_CALENDAR_FILE,
})


def payload_hash(payload: Mapping[str, Any]) -> str:
    """Hash JSON data deterministically; do not hash Python repr or secrets."""
    try:
        encoded = json.dumps(
            payload, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError):
        raise KaryaError(
            "Invalid approval payload.", "INVALID_APPROVAL_PAYLOAD", 422,
        ) from None
    return hashlib.sha256(encoded).hexdigest()


def hashes_match(expected: str | None, actual: str) -> bool:
    return (
        isinstance(expected, str)
        and len(expected) == 64
        and all(c in "0123456789abcdef" for c in expected)
        and hmac.compare_digest(expected, actual)
    )


def check_policy(action, definition: ToolDefinition) -> None:
    if (
        action.action_type != definition.action_type.value
        or action.risk_level != definition.risk_level.value
        or action.requires_approval is not definition.requires_approval
    ):
        raise KaryaError(
            "Stored action policy does not match the registry.",
            "ACTION_POLICY_MISMATCH", 409,
        )


def require_unattempted(action) -> None:
    if (
        action.attempt_count != 0 or action.started_at is not None
        or action.completed_at is not None or action.result is not None
        or action.rejected_at is not None or action.external_reference_id is not None
        or action.error_message is not None
    ):
        raise KaryaError(
            "Action cannot be executed or approved in its current state.",
            "ACTION_NOT_AVAILABLE", 409,
        )


def require_approval(action, definition: ToolDefinition, user_id: str, digest: str) -> None:
    if definition.requires_approval:
        if (
            action.status != ActionStatus.APPROVED
            or action.approved_by_user_id != user_id
            or action.approved_at is None
            or not hashes_match(action.approval_payload_hash, digest)
        ):
            raise KaryaError(
                "Approval is missing, invalid or stale.",
                "APPROVAL_REQUIRED", 409,
            )
    elif (
        action.status not in UNCLAIMED_STATES
        or action.approved_at is not None
        or action.approved_by_user_id is not None
        or action.approval_payload_hash is not None
    ):
        raise KaryaError("Action is not ready.", "ACTION_NOT_AVAILABLE", 409)


def require_local_dispatch(
    definition: ToolDefinition,
    parameters: dict,
    *,
    verified_attachment_handler: bool = False,
) -> None:
    """Connected tools and attachments fail closed until their gates exist."""
    if (
        definition.action_type not in LOCAL_ACTIONS
        or definition.requires_connection
        or definition.external_side_effect
    ):
        raise KaryaError(
            "Connected tool execution is not enabled yet.",
            "CONNECTED_EXECUTION_DISABLED", 501,
        )
    if parameters.get("attachment_artifact_ids") and not (
        verified_attachment_handler
        and definition.implemented
        and definition.action_type == ActionType.PREPARE_EMAIL
    ):
        raise KaryaError(
            "Attachment file verification is not enabled yet.",
            "ATTACHMENT_EXECUTION_DISABLED", 501,
        )
