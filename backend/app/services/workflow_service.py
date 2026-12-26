"""Persist vetted workflow proposals; execution and approvals are separate.

All methods operate on the supplied request-scoped SQLAlchemy Session.
The caller owns commit/rollback. No method executes a proposed tool.
"""
import json
from typing import Protocol
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agent.action_dependencies import (
    build_dependency_map,
    normalize_planned_parameters,
)
from ..agent.recipient_guard import guard_email_recipients
from ..core.enums import ActionStatus, Language, LogLevel, WorkflowStatus
from ..core.exceptions import KaryaError
from ..models import Action, ExecutionLog, User, Workflow
from ..schemas.agent import AgentPlanningRequest, AgentPlanningResponse
from ..schemas.planner import ExecutionPlan
from ..schemas.workflow import WorkflowCreateRequest
from ..tools.registry import ToolRegistry, tool_registry


class Planner(Protocol):
    def plan(self, request: AgentPlanningRequest) -> AgentPlanningResponse:
        ...


_PARAMETER_REVIEW = {
    Language.ENGLISH: "Review the required inputs for action {number}.",
    Language.TELUGU: "చర్య {number} కోసం అవసరమైన వివరాలను పరిశీలించండి.",
    Language.HINDI: "कार्रवाई {number} के लिए आवश्यक जानकारी की समीक्षा करें।",
}


class WorkflowService:
    def __init__(
        self,
        registry: ToolRegistry | None = None,
        planner: Planner | None = None,
    ):
        self.registry = registry if registry is not None else tool_registry
        self.planner = planner

    @staticmethod
    def _require_active_user(db: Session, user_id: str) -> None:
        if db.scalar(
            select(User.id).where(User.id == user_id, User.is_active.is_(True))
        ) is None:
            raise KaryaError(
                message="User not found or inactive.",
                code="USER_NOT_FOUND",
                status_code=404,
            )

    def create_workflow(
        self,
        db: Session,
        *,
        user_id: str,
        request: WorkflowCreateRequest,
    ) -> Workflow:
        """Call the planner only for an active, backend-authenticated user."""
        self._require_active_user(db, user_id)
        planning_request = AgentPlanningRequest(
            request=request.request,
            language=request.language,
            input_type=request.input_type,
        )
        planner = self.planner
        if planner is None:
            # Lazy import keeps persistence tests independent of provider calls.
            from ..agent.planner import agent_planner
            planner = agent_planner

        response = planner.plan(planning_request)
        return self.persist_plan(
            db,
            user_id=user_id,
            request=planning_request,
            plan=response.plan,
        )

    def persist_plan(
        self,
        db: Session,
        *,
        user_id: str,
        request: AgentPlanningRequest,
        plan: ExecutionPlan,
    ) -> Workflow:
        """Persist an internally produced plan. Not a public plan-upload API."""
        self._require_active_user(db, user_id)
        try:
            payload = plan.model_dump(mode="python")
            # JSON-mode serialization can silently replace infinity with null.
            # Check the original Python values before any JSON-mode conversion.
            json.dumps(payload, allow_nan=False)
            plan = ExecutionPlan.model_validate(payload)
        except (ValidationError, ValueError, TypeError):
            raise KaryaError(
                message="The generated workflow plan is invalid.",
                code="INVALID_WORKFLOW_PLAN",
                status_code=422,
            ) from None

        if plan.language != request.language:
            raise KaryaError(
                message="The workflow plan language does not match the request.",
                code="WORKFLOW_LANGUAGE_MISMATCH",
                status_code=422,
            )

        plan = guard_email_recipients(plan, request)
        workflow_id = str(uuid4())
        ids_by_sequence = {
            action.sequence_number: str(uuid4()) for action in plan.actions
        }
        dependencies = build_dependency_map(plan, ids_by_sequence)
        missing_information = list(plan.missing_information)
        actions = []
        invalid_count = 0

        # Build all records in memory first, before writing any DB rows.
        for proposed in plan.actions:
            definition = self.registry.get(proposed.action_type)
            error_message = None
            status = (
                ActionStatus.BLOCKED
                if proposed.depends_on
                else ActionStatus.PENDING
            )
            try:
                parameters = normalize_planned_parameters(
                    proposed, plan, self.registry,
                )
            except KaryaError:
                # Keep the original proposal in Workflow.plan for review;
                # do not persist unsafe or incomplete input as executable data.
                parameters = {}
                status = ActionStatus.BLOCKED
                error_message = "Tool parameters require review."
                invalid_count += 1
                missing_information.append(
                    _PARAMETER_REVIEW[request.language].format(
                        number=proposed.sequence_number
                    )
                )

            actions.append(Action(
                id=ids_by_sequence[proposed.sequence_number],
                workflow_id=workflow_id,
                sequence_number=proposed.sequence_number,
                action_type=definition.action_type.value,
                title=proposed.title,
                description=proposed.description,
                status=status.value,
                risk_level=definition.risk_level.value,
                parameters=parameters,
                depends_on=dependencies[proposed.sequence_number],
                requires_approval=definition.requires_approval,
                idempotency_key=uuid4().hex + uuid4().hex,
                is_first_move=False,
                attempt_count=0,
                error_message=error_message,
            ))

        workflow = Workflow(
            id=workflow_id,
            user_id=user_id,
            title=plan.title,
            original_request=request.request,
            normalized_request=None,
            input_type=request.input_type.value,
            language=request.language.value,
            status=(
                WorkflowStatus.NEEDS_INPUT.value
                if missing_information
                else WorkflowStatus.READY.value
            ),
            intent=plan.intent,
            plan=plan.model_dump(mode="json"),
            missing_information=missing_information,
            summary=plan.summary,
        )

        db.add(workflow)
        db.flush()
        db.add_all(actions)
        db.flush()
        db.add(ExecutionLog(
            workflow_id=workflow.id,
            action_id=None,
            level=LogLevel.INFO.value,
            event_type="workflow_planned",
            message="Validated workflow proposal persisted.",
            details={
                "action_count": len(actions),
                "parameter_review_count": invalid_count,
                "requires_clarification": bool(missing_information),
            },
        ))
        db.flush()
        return workflow

    def get_workflow(
        self,
        db: Session,
        *,
        user_id: str,
        workflow_id: str,
    ) -> Workflow:
        workflow = db.scalar(
            select(Workflow)
            .join(User, Workflow.user_id == User.id)
            .where(
                Workflow.id == workflow_id,
                Workflow.user_id == user_id,
                User.is_active.is_(True),
            )
        )
        if workflow is None:
            raise KaryaError(
                message="Workflow not found.",
                code="WORKFLOW_NOT_FOUND",
                status_code=404,
            )
        return workflow

    def list_actions(
        self,
        db: Session,
        *,
        user_id: str,
        workflow_id: str,
    ) -> list[Action]:
        self.get_workflow(db, user_id=user_id, workflow_id=workflow_id)
        return list(db.scalars(
            select(Action)
            .where(Action.workflow_id == workflow_id)
            .order_by(Action.sequence_number)
        ))


workflow_service = WorkflowService()
