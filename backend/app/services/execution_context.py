"""Load an owned action and resolve the exact inputs used for approval/dispatch."""
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..agent.action_dependencies import resolve_execution_parameters
from ..agent.execution_policy import ACTIVE_WORKFLOW_STATES, check_policy, payload_hash, require_unattempted
from ..core.enums import Language
from ..core.exceptions import KaryaError
from ..models import Action, Artifact, User, Workflow
from ..models.common import utc_now
from ..tools.base import ToolDefinition
from ..tools.registry import ToolRegistry
from .google_connection import google_connection_service


@dataclass(frozen=True)
class ActionSnapshot:
    workflow: Workflow
    action: Action
    definition: ToolDefinition
    parameters: BaseModel
    attachment_details: tuple[dict[str, Any], ...]
    digest: str
    connection_id: str | None = None
    connection_email: str | None = None


def load_snapshot(
    db: Session, *, user_id: str, workflow_id: str, action_id: str,
    registry: ToolRegistry,
    verify_claimed: bool = False,
) -> ActionSnapshot:
    """Only internal, authenticated callers supply user_id. No client parameters."""
    workflow = db.scalar(
        select(Workflow).join(User, Workflow.user_id == User.id)
        .where(
            Workflow.id == workflow_id, Workflow.user_id == user_id,
            User.is_active.is_(True),
        ).execution_options(populate_existing=True)
    )
    if workflow is None:
        raise KaryaError("Workflow not found.", "WORKFLOW_NOT_FOUND", 404)
    if workflow.status not in ACTIVE_WORKFLOW_STATES:
        raise KaryaError("Workflow is not executable.", "WORKFLOW_NOT_ELIGIBLE", 409)

    actions = list(db.scalars(
        select(Action).where(Action.workflow_id == workflow.id)
        .order_by(Action.sequence_number).execution_options(populate_existing=True)
    ))
    action = next((item for item in actions if item.id == action_id), None)
    if action is None:
        raise KaryaError("Action not found.", "ACTION_NOT_FOUND", 404)
    definition = registry.get(action.action_type)
    check_policy(action, definition)
    if verify_claimed:
        if (
            workflow.status != "running"
            or action.status != "running"
            or action.attempt_count != 1
            or action.started_at is None
            or action.completed_at is not None
            or action.result is not None
            or action.external_reference_id is not None
            or action.rejected_at is not None
            or action.error_message is not None
            or (
                definition.requires_approval
                and (
                    action.approved_at is None
                    or action.approved_by_user_id != user_id
                    or action.approval_payload_hash is None
                )
            )
            or (
                not definition.requires_approval
                and (
                    action.approved_at is not None
                    or action.approved_by_user_id is not None
                    or action.approval_payload_hash is not None
                )
            )
        ):
            raise KaryaError(
                "Invalid execution claim.",
                "ACTION_CONFLICT",
                409,
            )
    else:
        require_unattempted(action)

    artifacts = list(db.scalars(
        select(Artifact).join(Action, Artifact.action_id == Action.id)
        .where(Action.workflow_id == workflow.id)
        .execution_options(populate_existing=True)
    ))
    try:
        language = Language(workflow.language)
    except ValueError:
        raise KaryaError("Invalid workflow language.", "WORKFLOW_NOT_ELIGIBLE", 409) from None
    parameters = resolve_execution_parameters(
        action, actions, artifacts, workflow_language=language, registry=registry,
    )
    payload = parameters.model_dump(mode="json")
    attachment_ids = {str(value) for value in payload.get("attachment_artifact_ids", [])}
    manifest = tuple(
        {
            "id": item.id, "action_id": item.action_id, "filename": item.filename,
            "mime_type": item.mime_type, "file_size": item.file_size,
            "checksum_sha256": item.checksum_sha256,
        }
        for item in sorted(artifacts, key=lambda value: value.id)
        if item.id in attachment_ids
    )
    if {item["id"] for item in manifest} != attachment_ids:
        raise KaryaError("Attachment unavailable.", "INVALID_ATTACHMENT_REFERENCE", 422)
    connection = None

    if definition.requires_connection:
        connection = google_connection_service.get_connected_account(
            db, user_id=user_id,
        )

    connection_binding = (
        {
            "id": connection.id,
            "provider": connection.provider,
            "account_id": connection.provider_account_id,
            "account_email": connection.account_email,
            "scopes": sorted(connection.scopes),
        }
        if connection is not None
        else None
    )

    digest = payload_hash({
        "version": "karya-approval-v1",
        "user_id": user_id, "workflow_id": workflow.id, "action_id": action.id,
        "action_type": definition.action_type.value,
        "idempotency_key": action.idempotency_key,
        "title": action.title, "description": action.description,
        "sequence_number": action.sequence_number,
        "depends_on": action.depends_on,
        "language": language.value,
        "risk_level": definition.risk_level.value,
        "requires_approval": definition.requires_approval,
        "connection_provider": (
            definition.connection_provider.value if definition.connection_provider else None
        ),
        "external_side_effect": definition.external_side_effect,
        "parameters": payload,
        "attachments": list(manifest),
        **(
            {"connection_binding": connection_binding}
            if connection_binding is not None
            else {}
        ),
    })
    return ActionSnapshot(
        workflow, action, definition, parameters, manifest, digest,
        connection_id=connection.id if connection is not None else None,
        connection_email=connection.account_email if connection is not None else None,
    )


def compare_and_set_action(db: Session, snapshot: ActionSnapshot, **values) -> None:
    """Single-row optimistic transition. All competing writers must use this gate."""
    action = snapshot.action
    owner_is_active = (
        select(User.id).where(
            User.id == snapshot.workflow.user_id, User.is_active.is_(True),
        ).exists()
    )
    workflow_eligible = (
        select(Workflow.id).where(
            Workflow.id == snapshot.workflow.id,
            Workflow.user_id == snapshot.workflow.user_id,
            Workflow.status.in_([state.value for state in ACTIVE_WORKFLOW_STATES]),
            Workflow.updated_at == snapshot.workflow.updated_at,
        ).exists()
    )
    statement = (
        update(Action).where(
            Action.id == action.id, Action.workflow_id == snapshot.workflow.id,
            Action.status == action.status, Action.updated_at == action.updated_at,
            Action.attempt_count == 0,
            Action.approval_payload_hash == action.approval_payload_hash,
            owner_is_active, workflow_eligible,
        ).values(updated_at=utc_now(), **values)
        .execution_options(synchronize_session=False)
    )
    result = db.execute(statement)
    if result.rowcount != 1:
        raise KaryaError(
            "The action changed; reload before continuing.", "ACTION_CONFLICT", 409,
        )
    db.expire(action)
