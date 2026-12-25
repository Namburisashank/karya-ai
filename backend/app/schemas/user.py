
from pydantic import Field

from ..core.enums import Language
from .common import (
    RequestSchema,
    ResponseSchema,
    UTCDateTime,
)


class UserResponse(ResponseSchema):

    id: str

    email: str

    full_name: str

    preferred_language: Language

    is_active: bool

    created_at: UTCDateTime

    updated_at: UTCDateTime


class UserUpdateRequest(RequestSchema):

    full_name: str | None = Field(
        default=None,
        min_length=2,
        max_length=150,
    )

    preferred_language: Language | None = None
