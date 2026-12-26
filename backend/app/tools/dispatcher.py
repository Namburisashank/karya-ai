"""Explicit local handler allowlist and one-shot execution claims.

No default handlers are installed. Connected tools and attachment execution
remain disabled. The next orchestration layer will verify/register artifacts,
persist the returned result and finalize the RUNNING action.
"""
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
import json

from pydantic import BaseModel
from sqlalchemy import select, update, func
from sqlalchemy.orm import Session

from ..agent.execution_policy import require_approval, require_local_dispatch
from ..core.enums import ActionStatus, ActionType, LogLevel, WorkflowStatus
from ..core.exceptions import KaryaError
from ..models import Action, ExecutionLog, Workflow
from ..models.common import utc_now
from ..schemas.execution import ToolExecutionResult
from ..services.execution_context import load_snapshot, compare_and_set_action
from .registry import ToolRegistry, tool_registry


@dataclass(frozen=True)
class ToolContext:
    user_id: str
    workflow_id: str
    action_id: str
    idempotency_key: str
    connection_id: str | None = None
    connection_email: str | None = None
    approval_digest: str | None = None
    attachment_manifest: tuple = ()


Handler = Callable[[ToolContext, BaseModel], ToolExecutionResult]


class ToolDispatcher:
    def __init__(
        self, registry: ToolRegistry | None = None,
        handlers: Mapping[ActionType, Handler] | None = None,
    ):
        self.registry = registry if registry is not None else tool_registry
        normalized = {}
        for key, handler in (handlers or {}).items():
            definition = self.registry.get(key)
            if not callable(handler):
                raise TypeError("Tool handler must be callable.")
            if not definition.implemented:
                raise ValueError("Cannot register handler for an unimplemented tool.")
            # Fail at registration too, not solely at dispatch time.
            if not self._trusted_connected_handler(definition, handler):
                require_local_dispatch(definition, {})
            normalized[definition.action_type] = handler
        self._handlers = MappingProxyType(normalized)

    @staticmethod
    def _trusted_gmail_handler(definition, handler):
        from .gmail_tool import GmailTool

        expected = {
            ActionType.CREATE_GMAIL_DRAFT: GmailTool.create_draft,
            ActionType.SEND_EMAIL: GmailTool.send_email,
        }.get(definition.action_type)

        return (
            expected is not None
            and definition.implemented
            and definition.requires_approval
            and definition.requires_connection
            and definition.external_side_effect
            and type(getattr(handler, "__self__", None)) is GmailTool
            and getattr(handler, "__func__", None) is expected
        )

    @staticmethod
    def _trusted_calendar_handler(definition, handler):
        from .calendar_tool import CalendarTool

        policies = {
            ActionType.CHECK_CALENDAR_AVAILABILITY: (
                CalendarTool.check_availability,
                False,
                False,
                "low",
            ),
            ActionType.CREATE_CALENDAR_EVENT: (
                CalendarTool.create_event,
                True,
                True,
                "medium",
            ),
        }

        policy = policies.get(definition.action_type)

        if policy is None:
            return False

        expected, approval, side_effect, risk = policy

        return (
            definition.implemented
            and definition.requires_connection
            and definition.connection_provider.value == "google"
            and definition.requires_approval is approval
            and definition.external_side_effect is side_effect
            and definition.risk_level.value == risk
            and not definition.produces_artifact
            and type(getattr(handler, "__self__", None)) is CalendarTool
            and getattr(handler, "__func__", None) is expected
        )

    def _trusted_connected_handler(self, definition, handler):
        return (
            self._trusted_gmail_handler(definition, handler)
            or self._trusted_calendar_handler(definition, handler)
        )

    def check_local_dispatch(self, definition, parameters):
        from .email_tool import PrepareEmailTool

        handler = self._handlers.get(definition.action_type)

        if self._trusted_connected_handler(definition, handler):
            return

        trusted = (
            definition.action_type == ActionType.PREPARE_EMAIL
            and type(getattr(handler, "__self__", None)) is PrepareEmailTool
            and getattr(handler, "__func__", None) is PrepareEmailTool.execute
        )

        require_local_dispatch(
            definition,
            parameters,
            verified_attachment_handler=trusted,
        )

    def has_handler(self, action_type: ActionType | str) -> bool:
        return action_type in self._handlers

    def dispatch(
        self,
        session_factory: Callable[[], Session],
        *,
        user_id: str, workflow_id: str, action_id: str,
        mark_first_move: bool = False,
    ) -> ToolExecutionResult:
        """Uses a fresh session; commits the claim BEFORE invoking a handler.

        A claimed action is never automatically retried, including after a
        process crash. The orchestrator must finalize by action/attempt ID.
        """
        with session_factory() as db:
            snapshot = load_snapshot(
                db, user_id=user_id, workflow_id=workflow_id, action_id=action_id,
                registry=self.registry,
            )
            definition = snapshot.definition
            require_approval(snapshot.action, definition, user_id, snapshot.digest)
            self.check_local_dispatch(
                definition, snapshot.parameters.model_dump(mode="json"),
            )
            self.registry.require_implemented(definition.action_type)
            handler = self._handlers.get(definition.action_type)
            if handler is None:
                raise KaryaError("No handler registered.", "TOOL_HANDLER_NOT_REGISTERED", 501)
            context = ToolContext(
                user_id, workflow_id, action_id, snapshot.action.idempotency_key,
                connection_id=snapshot.connection_id,
                connection_email=snapshot.connection_email,
                approval_digest=snapshot.digest,
                attachment_manifest=tuple(
                    dict(item) for item in snapshot.attachment_details
                ),
            )
            parameters = snapshot.parameters.model_copy(deep=True)
            # A single workflow may have only one running action. Reserve
            # the workflow in the same transaction as the action claim.
            workflow_version = snapshot.workflow.updated_at
            other_running = select(Action.id).where(
                Action.workflow_id == workflow_id,
                Action.id != action_id,
                Action.status == ActionStatus.RUNNING.value,
            ).exists()
            if db.scalar(select(other_running)):
                raise KaryaError("Workflow already has a running action.", "WORKFLOW_BUSY", 409)
            if mark_first_move:
                from ..agent.first_move import FirstMoveEngine
                actions = list(db.scalars(select(Action).where(Action.workflow_id == workflow_id)))
                decision = FirstMoveEngine(self.registry).select(snapshot.workflow, actions)
                if not decision.selected or decision.action_id != action_id:
                    raise KaryaError("FirstMove is no longer eligible.", "ACTION_CONFLICT", 409)
            now = utc_now()
            compare_and_set_action(
                db, snapshot,
                status=ActionStatus.RUNNING.value,
                attempt_count=1, started_at=now, is_first_move=mark_first_move,
            )
            reserved = db.execute(
                update(Workflow).where(
                    Workflow.id == workflow_id,
                    Workflow.updated_at == workflow_version,
                    ~other_running,
                ).values(
                    status=WorkflowStatus.RUNNING.value, updated_at=now,
                    started_at=func.coalesce(Workflow.started_at, now),
                ).execution_options(synchronize_session=False)
            )
            if reserved.rowcount != 1:
                raise KaryaError("Workflow claim changed.", "WORKFLOW_BUSY", 409)
            db.add(ExecutionLog(
                workflow_id=workflow_id, action_id=action_id,
                level=LogLevel.INFO.value, event_type="action_claimed",
                message="Action claimed for execution.",
                details={"attempt": 1},
            ))
            db.commit()

        # Only explicitly registered local handlers can reach this line.
        try:
            result = handler(context, parameters)
            if not isinstance(result, ToolExecutionResult):
                raise TypeError("Invalid tool result type.")
            # Revalidate possibly mutated model instances, including data JSON.
            raw = result.model_dump(mode="python")
            json.dumps(raw["data"], allow_nan=False)
            validated = ToolExecutionResult.model_validate(raw)
            connected = self._trusted_connected_handler(
                definition, handler,
            )

            if (
                connected
                and definition.external_side_effect
                and validated.success
            ):
                if not validated.external_reference_id:
                    raise ValueError("Missing external reference.")

            elif validated.external_reference_id is not None:
                raise ValueError("Unexpected external reference.")
            if len(set(validated.artifact_ids)) != len(validated.artifact_ids):
                raise ValueError("Duplicate returned artifact IDs.")
            if not definition.produces_artifact and validated.artifact_ids:
                raise ValueError("Unexpected artifact IDs.")
            # Never auto-retry a claimed attempt; proof-of-work finalization is separate.
            if validated.retryable:
                validated = validated.model_copy(update={"retryable": False})
            return validated
        except Exception:
            # Do not expose credentials, file paths or provider text.
            return ToolExecutionResult(
                success=False, message="Tool execution did not return a verified result.",
                error_code="TOOL_EXECUTION_FAILED", retryable=False,
            )


tool_dispatcher = ToolDispatcher()
