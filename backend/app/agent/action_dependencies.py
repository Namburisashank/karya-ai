"""Resolve stored action dependencies and deferred document attachments.

These helpers neither invoke tools nor authorize execution.
The executor must call them with records loaded from the owned workflow.
"""
from collections.abc import Mapping, Sequence
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel

from ..core.enums import ActionStatus, ActionType, ArtifactType, Language
from ..core.exceptions import KaryaError
from ..schemas.planner import ExecutionPlan, PlannedAction
from ..tools.registry import ToolRegistry, tool_registry


class ActionRecord(Protocol):
    id: str
    workflow_id: str
    sequence_number: int
    action_type: str
    status: str
    depends_on: list[str]
    parameters: dict[str, Any]
    result: dict[str, Any] | None


class ArtifactRecord(Protocol):
    id: str
    action_id: str
    artifact_type: str


class DependencyState(StrEnum):
    READY = "ready"
    WAITING = "waiting"
    INVALID = "invalid"
    FAILED = "failed"


EMAIL_ACTIONS = frozenset({
    ActionType.PREPARE_EMAIL,
    ActionType.CREATE_GMAIL_DRAFT,
    ActionType.SEND_EMAIL,
})

UNSUCCESSFUL_STATUSES = frozenset({
    ActionStatus.FAILED,
    ActionStatus.REJECTED,
    ActionStatus.SKIPPED,
    ActionStatus.CANCELLED,
})


def build_dependency_map(
    plan: ExecutionPlan,
    ids_by_sequence: Mapping[int, str],
) -> dict[int, list[str]]:
    """Translate the planner's sequence numbers to server-assigned IDs."""
    expected = {a.sequence_number for a in plan.actions}
    if (
        set(ids_by_sequence) != expected
        or any(
            not isinstance(value, str) or not value
            for value in ids_by_sequence.values()
        )
        or len(set(ids_by_sequence.values())) != len(expected)
    ):
        raise ValueError("Invalid sequence-to-action ID mapping.")

    result = {}
    for action in plan.actions:
        dependencies = action.depends_on
        if (
            len(dependencies) != len(set(dependencies))
            or any(
                dep not in expected or dep >= action.sequence_number
                for dep in dependencies
            )
        ):
            raise ValueError("Invalid planned action dependencies.")
        result[action.sequence_number] = [
            ids_by_sequence[dep] for dep in dependencies
        ]
    return result


def check_dependencies(
    action: ActionRecord,
    actions: Sequence[ActionRecord],
) -> DependencyState:
    """Check a persisted graph, rejecting missing/cross-workflow references."""
    action_map = {item.id: item for item in actions}
    sequences = {item.sequence_number for item in actions}

    if (
        not action.id
        or action_map.get(action.id) is not action
        or len(action_map) != len(actions)
        or len(sequences) != len(actions)
        or any(
            not item.id
            or item.workflow_id != action.workflow_id
            or item.sequence_number < 1
            for item in actions
        )
        or not isinstance(action.depends_on, list)
        or not all(isinstance(dep, str) and dep for dep in action.depends_on)
        or len(set(action.depends_on)) != len(action.depends_on)
    ):
        return DependencyState.INVALID

    dependencies = []
    for dep_id in action.depends_on:
        dependency = action_map.get(dep_id)
        if (
            dependency is None
            or dependency.sequence_number >= action.sequence_number
        ):
            return DependencyState.INVALID
        try:
            status = ActionStatus(dependency.status)
        except (TypeError, ValueError):
            return DependencyState.INVALID
        dependencies.append(status)

    if any(status in UNSUCCESSFUL_STATUSES for status in dependencies):
        return DependencyState.FAILED
    if any(status != ActionStatus.COMPLETED for status in dependencies):
        return DependencyState.WAITING
    return DependencyState.READY


def _invalid_attachment() -> KaryaError:
    return KaryaError(
        message="The document attachment cannot be resolved safely.",
        code="INVALID_ATTACHMENT_REFERENCE",
        status_code=422,
    )


def _extract_attachment_reference(
    action_type: ActionType | str,
    parameters: dict[str, Any],
    document_dependency_count: int,
) -> tuple[dict[str, Any], str | None]:
    if not isinstance(parameters, dict):
        raise KaryaError(
            message="Tool parameters must be an object.",
            code="INVALID_TOOL_PARAMETERS",
            status_code=422,
        )

    payload = dict(parameters)
    reference = None
    if action_type in EMAIL_ACTIONS:
        # Artifact IDs must come from the backend, not the AI. Even a
        # well-formed UUID is not evidence of ownership or existence.
        if "attachment_artifact_ids" in payload:
            if payload["attachment_artifact_ids"] != []:
                raise _invalid_attachment()
        if "attachment_reference" in payload:
            reference = payload.pop("attachment_reference")
            if (
                not isinstance(reference, str)
                or not reference.strip()
                or len(reference) > 500
                or document_dependency_count != 1
            ):
                raise _invalid_attachment()
            reference = reference.strip()

    return payload, reference


def normalize_planned_parameters(
    action: PlannedAction,
    plan: ExecutionPlan,
    registry: ToolRegistry = tool_registry,
) -> dict[str, Any]:
    """Validate planned inputs; keep an unresolved attachment as a marker.

    The marker is never sent to a handler. It is resolved after the
    single direct document-producing dependency has completed.
    """
    document_count = sum(
        other.sequence_number in action.depends_on
        and other.action_type == ActionType.GENERATE_DOCUMENT
        for other in plan.actions
    )
    payload, reference = _extract_attachment_reference(
        action.action_type, action.parameters, document_count,
    )
    result = registry.validate_parameters(
        action.action_type, payload, workflow_language=plan.language,
    ).model_dump(mode="json")
    if reference is not None:
        result["attachment_reference"] = reference
    return result


def resolve_execution_parameters(
    action: ActionRecord,
    actions: Sequence[ActionRecord],
    artifacts: Sequence[ArtifactRecord],
    *,
    workflow_language: Language,
    registry: ToolRegistry = tool_registry,
) -> BaseModel:
    """Resolve an attachment using trusted DB rows and recorded tool results.

    A reference is a request to attach the sole direct document dependency,
    NOT a path or title lookup. No fuzzy lookup or guessed UUID is used.
    The executor must separately verify artifact file integrity, caller
    ownership, tool availability and approvals before using these parameters.
    """
    state = check_dependencies(action, actions)
    if state != DependencyState.READY:
        raise KaryaError(
            message="Action dependencies are not ready.",
            code="DEPENDENCIES_NOT_READY",
            status_code=409,
        )

    sources = [
        item for item in actions
        if item.id in action.depends_on
        and item.action_type == ActionType.GENERATE_DOCUMENT
    ]
    payload, reference = _extract_attachment_reference(
        action.action_type, action.parameters, len(sources),
    )
    if reference is not None:
        source = sources[0]
        result = source.result
        if not isinstance(result, dict) or result.get("success") is not True:
            raise _invalid_attachment()
        identifiers = result.get("artifact_ids")
        if (
            not isinstance(identifiers, list)
            or not all(isinstance(value, str) for value in identifiers)
        ):
            raise _invalid_attachment()

        documents = [
            item for item in artifacts
            if item.action_id == source.id
            and item.artifact_type == ArtifactType.DOCUMENT
        ]
        if len(documents) != 1 or documents[0].id not in identifiers:
            raise _invalid_attachment()
        payload["attachment_artifact_ids"] = [documents[0].id]

    return registry.validate_parameters(
        action.action_type, payload, workflow_language=workflow_language,
    )
