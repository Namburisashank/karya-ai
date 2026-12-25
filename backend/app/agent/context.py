
import json

from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator

from ..schemas.common import RequestSchema


class ClarificationExchange(RequestSchema):

    question: str = Field(
        min_length=1,
        max_length=2000,
    )

    answer: str = Field(
        min_length=1,
        max_length=5000,
    )


class PlanningContext(RequestSchema):

    timezone_name: str = Field(
        default="Asia/Kolkata",
        min_length=1,
        max_length=100,
    )

    clarifications: list[ClarificationExchange] = Field(
        default_factory=list,
        max_length=10,
    )

    @field_validator("timezone_name")
    @classmethod
    def validate_timezone(
        cls,
        value: str,
    ) -> str:

        try:

            ZoneInfo(value)

        except (ZoneInfoNotFoundError, ValueError):

            raise ValueError(
                "Invalid timezone identifier."
            ) from None

        return value


def build_temporal_context(
    context: PlanningContext,
    now: datetime | None = None,
) -> str:

    current_time = (
        now
        if now is not None
        else datetime.now(timezone.utc)
    )

    if (
        current_time.tzinfo is None
        or current_time.utcoffset() is None
    ):

        raise ValueError(
            "Planning time must be timezone-aware."
        )

    local_time = current_time.astimezone(
        ZoneInfo(context.timezone_name)
    )

    payload = {
        "timezone": context.timezone_name,
        "current_local_datetime": (
            local_time.isoformat()
        ),
        "current_local_date": (
            local_time.date().isoformat()
        ),
        "current_weekday": (
            local_time.strftime("%A")
        ),
    }

    return json.dumps(
        payload,
        ensure_ascii=False,
    )


def build_user_context(
    original_request: str,
    context: PlanningContext,
) -> str:

    if not context.clarifications:

        return original_request

    payload = {
        "original_request": original_request,
        "clarifications": [
            exchange.model_dump()
            for exchange in context.clarifications
        ],
    }

    return json.dumps(
        payload,
        ensure_ascii=False,
    )
