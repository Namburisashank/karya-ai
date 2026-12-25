
from pydantic import Field

from ..core.enums import Language, InputType

from ..agent.context import PlanningContext

from .common import RequestSchema, ResponseSchema

from .planner import ExecutionPlan

from .llm import LLMTokenUsage


class AgentPlanningRequest(RequestSchema):

    request: str = Field(
        min_length=3,
        max_length=10000,
    )

    language: Language = Language.ENGLISH

    input_type: InputType = InputType.TEXT

    context: PlanningContext = Field(
        default_factory=PlanningContext,
    )


class AgentPlanningMetadata(ResponseSchema):

    model: str

    prompt_version: str

    latency_ms: int = Field(ge=0)

    usage: LLMTokenUsage = Field(
        default_factory=LLMTokenUsage,
    )


class AgentPlanningResponse(ResponseSchema):

    plan: ExecutionPlan

    metadata: AgentPlanningMetadata

    requires_clarification: bool

    has_actionable_work: bool
