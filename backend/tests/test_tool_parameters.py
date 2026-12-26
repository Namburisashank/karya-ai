
import pytest

from pydantic import ValidationError

from backend.app.core.enums import Language
from backend.app.schemas.tool_parameters import (
    GenerateDocumentParameters,
    PrepareEmailParameters,
    CreateGmailDraftParameters,
    SendEmailParameters,
    CheckCalendarAvailabilityParameters,
    CreateCalendarEventParameters,
    GenerateCalendarFileParameters,
)


VALID_EMAIL = {
    "recipient": "friend@example.com",
    "subject": "Python Notes",
    "body": "Please find the interview notes.",
}

VALID_TIME_RANGE = {
    "start_time": "2026-12-27T10:00:00+05:30",
    "end_time": "2026-12-27T11:00:00+05:30",
    "timezone": "Asia/Kolkata",
}

VALID_EVENT = {
    **VALID_TIME_RANGE,
    "title": "Python Practice",
}


# --------------------------------------------------
# Document parameters
# --------------------------------------------------

def test_document_topic():

    result = GenerateDocumentParameters(
        topic="Python Interview Preparation"
    )

    assert result.topic == "Python Interview Preparation"
    assert result.title == result.topic
    assert result.language == Language.ENGLISH
    assert result.sections == []


def test_document_topics_normalization():

    result = GenerateDocumentParameters(
        topics=["Python", "OOP"]
    )

    assert result.topic == "Python, OOP"
    assert result.sections == ["Python", "OOP"]


@pytest.mark.parametrize(
    "language",
    list(Language),
)
def test_document_language_preservation(language):

    result = GenerateDocumentParameters(
        topic="Python",
        language=language,
    )

    assert result.language == language


def test_document_custom_title():

    result = GenerateDocumentParameters(
        topic="Python",
        title="Interview Guide",
    )

    assert result.title == "Interview Guide"


def test_document_duplicate_sections():

    result = GenerateDocumentParameters(
        topic="Python",
        sections=["Loops", "Loops", "Functions"],
    )

    assert result.sections == ["Loops", "Functions"]


@pytest.mark.parametrize(
    "parameters",
    [
        {},
        {"topic": ""},
        {"topic": "   "},
        {"topics": []},
        {"topics": [""]},
        {"topics": "Python"},
        {"topics": [123]},
        {"topic": "Python", "sections": [""]},
        {"topic": "Python", "sections": ["x" * 201]},
        {"topic": "Python", "sections": ["x"] * 21},
        {"topic": "Python", "language": "invalid"},
        {"topic": "Python", "file_path": "../secret"},
    ],
)
def test_invalid_document_parameters(parameters):

    with pytest.raises(ValidationError):
        GenerateDocumentParameters.model_validate(
            parameters
        )


# --------------------------------------------------
# Email parameters
# --------------------------------------------------

@pytest.mark.parametrize(
    "schema",
    [
        PrepareEmailParameters,
        CreateGmailDraftParameters,
        SendEmailParameters,
    ],
)
def test_valid_email_parameters(schema):

    result = schema.model_validate(VALID_EMAIL)

    assert result.recipient == VALID_EMAIL["recipient"]
    assert result.subject == VALID_EMAIL["subject"]
    assert result.body == VALID_EMAIL["body"]
    assert result.attachment_artifact_ids == []


def test_email_recipient_alias():

    result = SendEmailParameters(
        to="friend@example.com",
        subject="Notes",
        body="Python notes",
    )

    assert result.recipient == "friend@example.com"


def test_email_domain_normalization():

    result = SendEmailParameters(
        **{
            **VALID_EMAIL,
            "recipient": "Friend@EXAMPLE.COM",
        }
    )

    assert result.recipient == "Friend@example.com"


@pytest.mark.parametrize(
    "recipient",
    [
        "invalid",
        "friend@",
        "@example.com",
        "friend@example",
        "friend name@example.com",
        ".friend@example.com",
        "friend.@example.com",
        "friend..name@example.com",
        "friend@-example.com",
        "friend@example-.com",
        "friend@example.com\nBcc:other@example.com",
        "first@example.com,second@example.com",
    ],
)
def test_invalid_email_recipient(recipient):

    with pytest.raises(ValidationError):
        SendEmailParameters(
            **{
                **VALID_EMAIL,
                "recipient": recipient,
            }
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("subject", ""),
        ("subject", "Notes\r\nBcc:other@example.com"),
        ("subject", "Notes\x00"),
        ("body", ""),
        ("body", "   "),
        ("attachment_artifact_ids", ["invalid"]),
        ("attachment_artifact_ids", ["../secret.txt"]),
        ("attachment_reference", "invented attachment"),
        ("approved", True),
        ("requires_approval", False),
    ],
)
def test_invalid_email_parameters(field, value):

    with pytest.raises(ValidationError):
        SendEmailParameters.model_validate(
            {
                **VALID_EMAIL,
                field: value,
            }
        )


def test_valid_attachment_identifier():

    artifact_id = "550e8400-e29b-41d4-a716-446655440000"

    result = SendEmailParameters(
        **VALID_EMAIL,
        attachment_artifact_ids=[artifact_id],
    )

    assert str(
        result.attachment_artifact_ids[0]
    ) == artifact_id


def test_duplicate_attachment_identifiers():

    artifact_id = "550e8400-e29b-41d4-a716-446655440000"

    with pytest.raises(ValidationError):

        SendEmailParameters(
            **VALID_EMAIL,
            attachment_artifact_ids=[
                artifact_id,
                artifact_id,
            ],
        )


# --------------------------------------------------
# Calendar parameters
# --------------------------------------------------

def test_valid_calendar_availability():

    result = (
        CheckCalendarAvailabilityParameters.model_validate(
            VALID_TIME_RANGE
        )
    )

    assert result.timezone == "Asia/Kolkata"
    assert result.end_time > result.start_time


@pytest.mark.parametrize(
    "schema",
    [
        CreateCalendarEventParameters,
        GenerateCalendarFileParameters,
    ],
)
def test_valid_calendar_event(schema):

    result = schema.model_validate(VALID_EVENT)

    assert result.title == "Python Practice"
    assert result.timezone == "Asia/Kolkata"
    assert result.end_time > result.start_time


@pytest.mark.parametrize(
    "changes",
    [
        {"start_time": "2026-12-27T10:00:00"},
        {"end_time": "2026-12-27T11:00:00"},
        {"end_time": "2026-12-27T09:00:00+05:30"},
        {"end_time": "2026-12-27T10:00:00+05:30"},
        {"timezone": "Invalid/Timezone"},
        {"timezone": "America/New_York"},
        {"start_time": "2026-12-27T10:00:00+00:00"},
        {"title": ""},
        {"title": "   "},
        {"title": "x" * 201},
        {"calendar_id": "unverified-calendar"},
        {"requires_approval": False},
    ],
)
def test_invalid_calendar_event(changes):

    with pytest.raises(ValidationError):
        CreateCalendarEventParameters.model_validate(
            {
                **VALID_EVENT,
                **changes,
            }
        )
