
from pydantic import Field

from ..core.enums import (
    InputType,
    Language,
    WorkflowStatus,
)
from .common import (
    RequestSchema,
    ResponseSchema,
    UTCDateTime,
)


class WorkflowCreateRequest(RequestSchema):

    request: str = Field(
        min_length=3,
        max_length=10000,
    )

    language: Language = Language.ENGLISH

    input_type: InputType = InputType.TEXT


class WorkflowClarificationRequest(RequestSchema):

    response: str = Field(
        min_length=1,
        max_length=5000,
    )


class WorkflowResponse(ResponseSchema):

    id: str

    title: str

    original_request: str

    normalized_request: str | None = None

    input_type: InputType

    language: Language

    status: WorkflowStatus

    intent: str | None = None

    missing_information: list[str] = Field(
        default_factory=list,
    )

    summary: str | None = None

    error_message: str | None = None

    started_at: UTCDateTime | None = None

    completed_at: UTCDateTime | None = None

    created_at: UTCDateTime

    updated_at: UTCDateTime


class WorkflowListResponse(ResponseSchema):

    items: list[WorkflowResponse]

    total: int = Field(ge=0)

    limit: int = Field(ge=1, le=100)

    offset: int = Field(ge=0)
