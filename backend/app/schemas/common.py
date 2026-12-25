
from datetime import datetime, timezone
from typing import Annotated, Any

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
)


def normalize_utc(value: datetime) -> datetime:

    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


UTCDateTime = Annotated[
    datetime,
    AfterValidator(normalize_utc),
]


class RequestSchema(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )


class ResponseSchema(BaseModel):

    model_config = ConfigDict(
        from_attributes=True,
    )


class ErrorDetail(ResponseSchema):

    code: str

    message: str

    details: dict[str, Any] | None = None


class ErrorResponse(ResponseSchema):

    success: bool = False

    error: ErrorDetail


class PaginationParams(RequestSchema):

    limit: int = Field(
        default=20,
        ge=1,
        le=100,
    )

    offset: int = Field(
        default=0,
        ge=0,
    )
