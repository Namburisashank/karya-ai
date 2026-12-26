"""Owned workflow APIs. No public tool execution or result-submission API."""
from collections.abc import Callable
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.routing import APIRoute
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.enums import ActionStatus
from ..core.exceptions import KaryaError
from ..db.session import SessionLocal, get_db
from ..models import Action, Artifact, ExecutionLog, Workflow
from ..schemas.action import ActionApprovalRequest, ActionApprovalResponse, ActionResponse
from ..schemas.artifact import ArtifactResponse
from ..schemas.common import RequestSchema
from ..schemas.execution import ExecutionLogResponse
from ..schemas.workflow import WorkflowCreateRequest, WorkflowListResponse, WorkflowResponse
from ..schemas.workflow_detail import WorkflowDetailResponse
from ..services.approval_service import ApprovalPreview, ApprovalService, approval_service
from ..services.workflow_executor import WorkflowExecutor, WorkflowStepResponse
from ..services.workflow_service import WorkflowService, workflow_service
from .dev_auth import get_dev_user_id


class WorkflowRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                response = await original(request)
            except KaryaError as error:
                raise HTTPException(
                    status_code=error.status_code,
                    detail={"code": error.code, "message": error.message, "retryable": error.retryable},
                    headers={"Cache-Control": "no-store"},
                ) from None
            response.headers["Cache-Control"] = "no-store"
            return response

        return handler


router = APIRouter(prefix="/workflows", tags=["Workflows"], route_class=WorkflowRoute)


class EmptyRequest(RequestSchema):
    """Optional empty body; execution inputs always come from persisted plans."""


def get_workflow_service() -> WorkflowService:
    return workflow_service


def get_approval_service() -> ApprovalService:
    return approval_service


def get_session_factory() -> Callable[[], Session]:
    return SessionLocal


def get_executor(session_factory = Depends(get_session_factory)) -> WorkflowExecutor:
    from ..tools.document_tool import build_document_executor

    return build_document_executor(
        session_factory=session_factory,
        artifact_root=get_settings().ARTIFACT_DIR,
    )


@router.post("", response_model=WorkflowResponse, status_code=201)
def create_workflow(
    request: WorkflowCreateRequest,
    user_id: str = Depends(get_dev_user_id),
    db: Session = Depends(get_db),
    service: WorkflowService = Depends(get_workflow_service),
):
    workflow = service.create_workflow(db, user_id=user_id, request=request)
    response = WorkflowResponse.model_validate(workflow)
    db.commit()
    return response


@router.get("", response_model=WorkflowListResponse)
def list_workflows(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user_id: str = Depends(get_dev_user_id),
    db: Session = Depends(get_db),
):
    workflow_service._require_active_user(db, user_id)
    owned = Workflow.user_id == user_id
    total = db.scalar(select(func.count()).select_from(Workflow).where(owned))
    items = list(db.scalars(
        select(Workflow).where(owned)
        .order_by(Workflow.created_at.desc(), Workflow.id.desc())
        .limit(limit).offset(offset)
    ))
    return WorkflowListResponse(
        items=[WorkflowResponse.model_validate(item) for item in items],
        total=total, limit=limit, offset=offset,
    )


@router.get("/{workflow_id}", response_model=WorkflowDetailResponse)
def workflow_detail(
    workflow_id: UUID,
    user_id: str = Depends(get_dev_user_id),
    db: Session = Depends(get_db),
    service: WorkflowService = Depends(get_workflow_service),
):
    workflow = service.get_workflow(db, user_id=user_id, workflow_id=str(workflow_id))
    actions = service.list_actions(db, user_id=user_id, workflow_id=workflow.id)
    # Only artifacts linked to a finalized successful action's verified result.
    verified = {
        (action.id, artifact_id)
        for action in actions
        if action.status == ActionStatus.COMPLETED
        and isinstance(action.result, dict) and action.result.get("success") is True
        for artifact_id in action.result.get("artifact_ids", [])
        if isinstance(artifact_id, str)
    }
    artifacts = [
        ArtifactResponse.model_validate(row)
        for row in db.scalars(
            select(Artifact).join(Action, Artifact.action_id == Action.id)
            .where(Action.workflow_id == workflow.id)
            .order_by(Artifact.created_at, Artifact.id)
        )
        if (row.action_id, row.id) in verified
    ]
    logs = list(db.scalars(
        select(ExecutionLog).where(ExecutionLog.workflow_id == workflow.id)
        .order_by(ExecutionLog.created_at, ExecutionLog.id)
    ))
    return WorkflowDetailResponse(
        **WorkflowResponse.model_validate(workflow).model_dump(),
        actions=[ActionResponse.model_validate(action) for action in actions],
        artifacts=artifacts,
        execution_logs=[ExecutionLogResponse.model_validate(log) for log in logs],
        completed_actions=sum(action.status == ActionStatus.COMPLETED for action in actions),
        failed_actions=sum(action.status == ActionStatus.FAILED for action in actions),
        pending_approvals=sum(action.status == ActionStatus.AWAITING_APPROVAL for action in actions),
        total_actions=len(actions),
    )


@router.post("/{workflow_id}/actions/{action_id}/approval-preview", response_model=ApprovalPreview)
def preview_approval(
    workflow_id: UUID,
    action_id: UUID,
    request: EmptyRequest | None = None,
    user_id: str = Depends(get_dev_user_id),
    db: Session = Depends(get_db),
    service: ApprovalService = Depends(get_approval_service),
):
    result = service.preview(db, user_id=user_id, workflow_id=str(workflow_id), action_id=str(action_id))
    db.commit()
    return result


@router.post("/{workflow_id}/actions/{action_id}/approval", response_model=ActionApprovalResponse)
def decide_approval(
    workflow_id: UUID,
    action_id: UUID,
    request: ActionApprovalRequest,
    user_id: str = Depends(get_dev_user_id),
    db: Session = Depends(get_db),
    service: ApprovalService = Depends(get_approval_service),
):
    result = service.decide(
        db, user_id=user_id, workflow_id=str(workflow_id), action_id=str(action_id), request=request,
    )
    db.commit()
    return result


@router.post("/{workflow_id}/run-next", response_model=WorkflowStepResponse)
def run_next(
    workflow_id: UUID,
    request: EmptyRequest | None = None,
    user_id: str = Depends(get_dev_user_id),
    session_factory: Callable[[], Session] = Depends(get_session_factory),
    executor: WorkflowExecutor = Depends(get_executor),
):
    return executor.run_next(session_factory, user_id=user_id, workflow_id=str(workflow_id))

