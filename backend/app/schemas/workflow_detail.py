
from pydantic import Field

from .action import ActionResponse
from .artifact import ArtifactResponse
from .execution import ExecutionLogResponse
from .workflow import WorkflowResponse


class WorkflowDetailResponse(WorkflowResponse):

    actions: list[ActionResponse] = Field(
        default_factory=list,
    )

    artifacts: list[ArtifactResponse] = Field(
        default_factory=list,
    )

    execution_logs: list[ExecutionLogResponse] = Field(
        default_factory=list,
    )

    completed_actions: int = Field(
        default=0,
        ge=0,
    )

    failed_actions: int = Field(
        default=0,
        ge=0,
    )

    pending_approvals: int = Field(
        default=0,
        ge=0,
    )

    total_actions: int = Field(
        default=0,
        ge=0,
    )
