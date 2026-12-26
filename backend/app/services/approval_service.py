"""Approval preview and decision. The caller owns the database transaction."""
from typing import Any
from pydantic import Field
from sqlalchemy.orm import Session

from ..agent.execution_policy import UNCLAIMED_STATES, hashes_match
from ..core.enums import ActionStatus, LogLevel
from ..core.exceptions import KaryaError
from ..models import ExecutionLog
from ..models.common import utc_now
from ..schemas.action import ActionApprovalPreview, ActionApprovalRequest, ActionApprovalResponse
from ..tools.registry import ToolRegistry, tool_registry
from .execution_context import load_snapshot, compare_and_set_action


class ApprovalPreview(ActionApprovalPreview):
    attachment_details: list[dict[str, Any]] = Field(default_factory=list)


class ApprovalService:
    def __init__(self, registry: ToolRegistry | None = None):
        self.registry = registry if registry is not None else tool_registry

    @staticmethod
    def _requires_approval(snapshot):
        if not snapshot.definition.requires_approval:
            raise KaryaError(
                "This action does not require approval.", "APPROVAL_NOT_REQUIRED", 409,
            )

    def preview(
        self, db: Session, *, user_id: str, workflow_id: str, action_id: str,
    ) -> ApprovalPreview:
        snapshot = load_snapshot(
            db, user_id=user_id, workflow_id=workflow_id, action_id=action_id,
            registry=self.registry,
        )
        self._requires_approval(snapshot)
        action = snapshot.action
        if (
            action.status not in UNCLAIMED_STATES | {ActionStatus.AWAITING_APPROVAL}
            or action.approved_at is not None or action.approved_by_user_id is not None
        ):
            raise KaryaError("Action cannot be approved.", "ACTION_NOT_AVAILABLE", 409)
        response = ApprovalPreview(
            action_id=action.id, action_type=snapshot.definition.action_type,
            title=action.title, description=action.description,
            risk_level=snapshot.definition.risk_level,
            parameters=snapshot.parameters.model_dump(mode="json"),
            payload_hash=snapshot.digest,
            attachment_details=list(snapshot.attachment_details),
            connection_id=snapshot.connection_id,
            connection_email=snapshot.connection_email,
        )
        compare_and_set_action(
            db, snapshot, status=ActionStatus.AWAITING_APPROVAL.value,
            approval_payload_hash=snapshot.digest,
        )
        db.flush()
        return response

    def decide(
        self, db: Session, *, user_id: str, workflow_id: str, action_id: str,
        request: ActionApprovalRequest,
    ) -> ActionApprovalResponse:
        snapshot = load_snapshot(
            db, user_id=user_id, workflow_id=workflow_id, action_id=action_id,
            registry=self.registry,
        )
        self._requires_approval(snapshot)
        action = snapshot.action
        if (
            action.status != ActionStatus.AWAITING_APPROVAL
            or action.approved_at is not None or action.approved_by_user_id is not None
        ):
            raise KaryaError("Approval is not pending.", "APPROVAL_NOT_PENDING", 409)

        if (
            not hashes_match(action.approval_payload_hash, snapshot.digest)
            or not hashes_match(request.payload_hash, snapshot.digest)
        ):
            raise KaryaError(
                "Approval payload changed. Review a fresh preview.",
                "APPROVAL_PAYLOAD_MISMATCH", 409,
            )
        if request.decision not in ("approve", "reject"):
            raise KaryaError("Invalid approval decision.", "INVALID_APPROVAL_DECISION", 422)
        now = utc_now()
        approved = request.decision == "approve"
        status = ActionStatus.APPROVED if approved else ActionStatus.REJECTED
        compare_and_set_action(
            db, snapshot, status=status.value,
            approved_by_user_id=user_id if approved else None,
            approved_at=now if approved else None,
            rejected_at=None if approved else now,
        )
        db.add(ExecutionLog(
            workflow_id=workflow_id, action_id=action_id,
            level=LogLevel.INFO.value,
            event_type="action_approved" if approved else "action_rejected",
            message="User approval decision recorded.",
            details={"decision": request.decision},
        ))
        db.flush()
        return ActionApprovalResponse(
            action_id=action_id, decision=request.decision, status=status,
            decided_at=now, message="Decision recorded. No tool was executed.",
        )


approval_service = ApprovalService()
