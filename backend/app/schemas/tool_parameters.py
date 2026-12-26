
import re
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AliasChoices,
    Field,
    field_validator,
    model_validator,
)

from ..core.enums import Language
from .common import RequestSchema


# --------------------------------------------------
# Shared validation
# --------------------------------------------------

EMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+"
    r"@[A-Za-z0-9-]+"
    r"(?:\.[A-Za-z0-9-]+)+$"
)


def validate_email_address(value: str) -> str:
    value = value.strip()

    if len(value) > 254:
        raise ValueError("Email address is too long.")

    if not EMAIL_PATTERN.fullmatch(value):
        raise ValueError("Invalid email address.")

    local_part, domain = value.rsplit("@", 1)

    if (
        len(local_part) > 64
        or local_part.startswith(".")
        or local_part.endswith(".")
        or ".." in local_part
    ):
        raise ValueError("Invalid email local part.")

    for label in domain.split("."):
        if (
            len(label) > 63
            or label.startswith("-")
            or label.endswith("-")
        ):
            raise ValueError("Invalid email domain.")

    return f"{local_part}@{domain.lower()}"


def validate_timezone_name(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(
            "Invalid timezone identifier."
        ) from None

    return value


# --------------------------------------------------
# Document generation
# --------------------------------------------------

class GenerateDocumentParameters(RequestSchema):

    topic: str = Field(
        min_length=1,
        max_length=1000,
    )

    title: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
    )

    sections: list[str] = Field(
        default_factory=list,
        max_length=20,
    )

    language: Language = Language.ENGLISH

    instructions: str | None = Field(
        default=None,
        max_length=5000,
    )

    @model_validator(mode="before")
    @classmethod
    def normalize_document_parameters(cls, data):

        if not isinstance(data, dict):
            return data

        normalized = dict(data)

        if "topics" in normalized:
            topics = normalized.pop("topics")

            if (
                not isinstance(topics, list)
                or not topics
                or not all(
                    isinstance(item, str) and item.strip()
                    for item in topics
                )
            ):
                raise ValueError(
                    "Topics must be a non-empty list of strings."
                )

            if "topic" not in normalized:
                normalized["topic"] = ", ".join(topics)

            if "sections" not in normalized:
                normalized["sections"] = topics

        return normalized

    @field_validator("sections")
    @classmethod
    def validate_sections(
        cls,
        value: list[str],
    ) -> list[str]:

        cleaned = []

        for section in value:
            section = section.strip()

            if not section:
                raise ValueError(
                    "Document sections cannot be empty."
                )

            if len(section) > 200:
                raise ValueError(
                    "Document section is too long."
                )

            if section not in cleaned:
                cleaned.append(section)

        return cleaned

    @model_validator(mode="after")
    def populate_title(self):

        if self.title is None:
            self.title = self.topic[:200]

        return self


# --------------------------------------------------
# Email parameters
# --------------------------------------------------

class EmailParameters(RequestSchema):

    recipient: str = Field(
        min_length=3,
        max_length=254,
        validation_alias=AliasChoices(
            "recipient",
            "to",
        ),
    )

    subject: str = Field(
        min_length=1,
        max_length=300,
    )

    body: str = Field(
        min_length=1,
        max_length=20000,
    )

    attachment_artifact_ids: list[UUID] = Field(
        default_factory=list,
        max_length=10,
    )

    @field_validator("recipient")
    @classmethod
    def validate_recipient(cls, value: str) -> str:
        return validate_email_address(value)

    @field_validator("subject")
    @classmethod
    def validate_subject(cls, value: str) -> str:

        if any(
            ord(character) < 32
            or ord(character) == 127
            for character in value
        ):
            raise ValueError(
                "Email subject contains invalid characters."
            )

        return value

    @field_validator("attachment_artifact_ids")
    @classmethod
    def validate_attachments(
        cls,
        value: list[UUID],
    ) -> list[UUID]:

        if len(value) != len(set(value)):
            raise ValueError(
                "Duplicate attachment identifiers."
            )

        return value


class PrepareEmailParameters(EmailParameters):
    pass


class CreateGmailDraftParameters(EmailParameters):
    pass


class SendEmailParameters(EmailParameters):
    pass


# --------------------------------------------------
# Calendar time range
# --------------------------------------------------

class CalendarTimeRangeParameters(RequestSchema):

    start_time: datetime

    end_time: datetime

    timezone: str = Field(
        default="Asia/Kolkata",
        min_length=1,
        max_length=100,
    )

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        return validate_timezone_name(value)

    @field_validator("start_time", "end_time")
    @classmethod
    def validate_aware_datetime(
        cls,
        value: datetime,
    ) -> datetime:

        if (
            value.tzinfo is None
            or value.utcoffset() is None
        ):
            raise ValueError(
                "Calendar timestamps must include "
                "a timezone offset."
            )

        return value

    @model_validator(mode="after")
    def validate_time_range(self):

        if self.end_time <= self.start_time:
            raise ValueError(
                "End time must be after start time."
            )

        zone = ZoneInfo(self.timezone)

        for value in (
            self.start_time,
            self.end_time,
        ):
            if (
                value.utcoffset()
                != value.astimezone(zone).utcoffset()
            ):
                raise ValueError(
                    "Timestamp offset does not match "
                    "the specified timezone."
                )

        return self


# --------------------------------------------------
# Calendar availability
# --------------------------------------------------

class CheckCalendarAvailabilityParameters(
    CalendarTimeRangeParameters
):
    pass


# --------------------------------------------------
# Calendar event
# --------------------------------------------------

class CalendarEventParameters(
    CalendarTimeRangeParameters
):

    title: str = Field(
        min_length=1,
        max_length=200,
    )

    description: str | None = Field(
        default=None,
        max_length=5000,
    )

    location: str | None = Field(
        default=None,
        max_length=500,
    )


class CreateCalendarEventParameters(
    CalendarEventParameters
):
    pass


class GenerateCalendarFileParameters(
    CalendarEventParameters
):
    pass
