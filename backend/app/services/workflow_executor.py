"""Internal, one-action-at-a-time workflow execution; never a public result API."""
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..agent.action_dependencies import DependencyState, check_dependencies
from ..agent.execution_policy import ACTIVE_WORKFLOW_STATES, require_approval
from ..agent.first_move import FirstMoveEngine
from ..agent.result_policy import ARTIFACT_TYPES, TERMINAL, verify_artifact_file, workflow_state
from ..core.enums import ActionStatus, LogLevel, WorkflowStatus
from ..core.exceptions import KaryaError
from ..models import Action, Artifact, ExecutionLog, Workflow
from ..models.common import utc_now
from ..schemas.execution import ActionExecutionResponse, ToolExecutionResult, WorkflowExecutionResponse
from ..tools.dispatcher import ToolDispatcher, tool_dispatcher
from .execution_context import load_snapshot
from .workflow_service import workflow_service


class WorkflowStepResponse(WorkflowExecutionResponse):
    action: ActionExecutionResponse | None = None


class WorkflowExecutor:
    def __init__(self, *, artifact_root: Path, dispatcher: ToolDispatcher | None = None):
        self.artifact_root = Path(artifact_root)
        self.dispatcher = dispatcher if dispatcher is not None else tool_dispatcher

    @staticmethod
    def _summary(workflow, actions, message, action=None):
        return WorkflowStepResponse(
            workflow_id=workflow.id, status=workflow.status,
            completed_actions=sum(a.status == ActionStatus.COMPLETED for a in actions),
            failed_actions=sum(a.status == ActionStatus.FAILED for a in actions),
            pending_approvals=sum(a.status == ActionStatus.AWAITING_APPROVAL for a in actions),
            total_actions=len(actions), message=message, action=action,
        )

    def run_next(self, session_factory: Callable[[], Session], *, user_id: str, workflow_id: str):
        """Choose a single ready action, dispatch a committed claim, finalize it."""
        selected = None
        mark_first_move = False
        with session_factory() as db:
            workflow = workflow_service.get_workflow(db, user_id=user_id, workflow_id=workflow_id)
            actions = workflow_service.list_actions(db, user_id=user_id, workflow_id=workflow_id)
            if workflow.status not in ACTIVE_WORKFLOW_STATES:
                return self._summary(workflow, actions, "Workflow is not executable.")
            if any(a.status == ActionStatus.RUNNING for a in actions):
                return self._summary(workflow, actions, "A claimed action is awaiting finalization.")
            first = FirstMoveEngine(self.dispatcher.registry).select(workflow, actions)
            # Prioritize FirstMove, then deterministic sequence order.
            ordered = sorted(actions, key=lambda a: (a.id != first.action_id, a.sequence_number))
            for action in ordered:
                if not self.dispatcher.has_handler(action.action_type):
                    continue
                try:
                    snapshot = load_snapshot(
                        db, user_id=user_id, workflow_id=workflow_id, action_id=action.id,
                        registry=self.dispatcher.registry,
                    )
                    require_approval(snapshot.action, snapshot.definition, user_id, snapshot.digest)
                    self.dispatcher.check_local_dispatch(snapshot.definition, snapshot.parameters.model_dump(mode="json"))
                except KaryaError:
                    continue
                selected = action.id
                mark_first_move = first.selected and selected == first.action_id
                break
            if selected is None:
                # Persist derived status (and dependency skips) only under an optimistic
                # workflow version check. Never turn a blocked step into false success.
                self._refresh(db, workflow, actions)
                response = self._summary(workflow, actions, "No executable action is currently available.")
                db.commit()
                return response

        result = self.dispatcher.dispatch(
            session_factory, user_id=user_id, workflow_id=workflow_id,
            action_id=selected, mark_first_move=mark_first_move,
        )
        # Result is trusted only from the in-process dispatcher, never client input.
        return self._finalize(session_factory, user_id, workflow_id, selected, result)

    def _verify_result(self, db, action, result):
        if not result.success:
            return result.model_copy(update={"retryable": False, "artifact_ids": []})
        definition = self.dispatcher.registry.get(action.action_type)
        try:
            ids = [str(value) for value in result.artifact_ids]
            if definition.produces_artifact:
                if not ids or len(ids) != len(set(ids)):
                    raise KaryaError("Missing artifact proof.", "ARTIFACT_VERIFICATION_FAILED", 409)
                expected_type = ARTIFACT_TYPES.get(action.action_type)
                if expected_type is None:
                    raise KaryaError("Unexpected artifact type.", "ARTIFACT_VERIFICATION_FAILED", 409)
                artifacts = list(db.scalars(select(Artifact).where(
                    Artifact.action_id == action.id, Artifact.id.in_(ids),
                )))
                if {row.id for row in artifacts} != set(ids):
                    raise KaryaError("Missing artifact proof.", "ARTIFACT_VERIFICATION_FAILED", 409)
                for row in artifacts:
                    verify_artifact_file(row, root=self.artifact_root, action_id=action.id, artifact_type=expected_type)
            elif ids:
                raise KaryaError("Unexpected artifacts.", "ARTIFACT_VERIFICATION_FAILED", 409)
        except KaryaError:
            return ToolExecutionResult(
                success=False, message="Tool output could not be verified.",
                error_code="ARTIFACT_VERIFICATION_FAILED",
            )
        return result

    def _finalize(self, session_factory, user_id, workflow_id, action_id, result):
        with session_factory() as db:
            workflow = workflow_service.get_workflow(db, user_id=user_id, workflow_id=workflow_id)
            actions = workflow_service.list_actions(db, user_id=user_id, workflow_id=workflow_id)
            action = next((a for a in actions if a.id == action_id), None)
            if (
                action is None or workflow.status != WorkflowStatus.RUNNING
                or action.status != ActionStatus.RUNNING or action.attempt_count != 1
                or action.result is not None or action.completed_at is not None
            ):
                raise KaryaError("Action claim is no longer current.", "ACTION_CONFLICT", 409)
            result = self._verify_result(db, action, result)
            now = utc_now()
            state = ActionStatus.COMPLETED if result.success else ActionStatus.FAILED
            changed = db.execute(update(Action).where(
                Action.id == action.id, Action.status == ActionStatus.RUNNING.value,
                Action.attempt_count == 1, Action.updated_at == action.updated_at,
            ).values(
                status=state.value, result=result.model_dump(mode="json"),
                completed_at=now, updated_at=now,
                external_reference_id=(
                    result.external_reference_id
                    if result.success else None
                ),
                error_message=None if result.success else result.message,
            ).execution_options(synchronize_session=False))
            if changed.rowcount != 1:
                raise KaryaError("Action claim changed.", "ACTION_CONFLICT", 409)
            db.expire(action)
            db.add(ExecutionLog(
                workflow_id=workflow_id, action_id=action_id,
                event_type="action_completed" if result.success else "action_failed",
                level=LogLevel.INFO.value if result.success else LogLevel.WARNING.value,
                message="Action result finalized.", details={"success": result.success},
            ))
            self._refresh(db, workflow, actions)
            response = self._summary(
                workflow, actions, "Action finalized.",
                ActionExecutionResponse(action_id=action.id, status=state, result=result, completed_at=now),
            )
            db.commit()
            return response

    @staticmethod
    def _refresh(db, workflow, actions):
        # Propagate a terminal failed dependency in sequence order, without
        # discarding independent work or overriding approvals already given.
        for action in actions:
            if action.status in (ActionStatus.PENDING, ActionStatus.BLOCKED, ActionStatus.READY):
                if check_dependencies(action, actions) == DependencyState.FAILED:
                    changed = db.execute(update(Action).where(
                        Action.id == action.id, Action.status == action.status,
                        Action.updated_at == action.updated_at,
                    ).values(
                        status=ActionStatus.SKIPPED.value,
                        completed_at=utc_now(), updated_at=utc_now(),
                        error_message="A required dependency did not complete.",
                    ).execution_options(synchronize_session=False))
                    if changed.rowcount != 1:
                        raise KaryaError("Action changed.", "ACTION_CONFLICT", 409)
                    db.expire(action)
                    db.add(ExecutionLog(
                        workflow_id=workflow.id, action_id=action.id,
                        level=LogLevel.WARNING.value, event_type="action_skipped",
                        message="Dependency did not complete.", details={},
                    ))
        state = workflow_state([a.status for a in actions], bool(workflow.missing_information))
        now = utc_now()
        changed = db.execute(update(Workflow).where(
            Workflow.id == workflow.id, Workflow.updated_at == workflow.updated_at,
        ).values(
            status=state.value, updated_at=now,
            completed_at=now if state in {
                WorkflowStatus.COMPLETED, WorkflowStatus.PARTIALLY_COMPLETED, WorkflowStatus.FAILED,
            } else None,
        ).execution_options(synchronize_session=False))
        if changed.rowcount != 1:
            raise KaryaError("Workflow changed.", "WORKFLOW_BUSY", 409)
        db.expire(workflow)
