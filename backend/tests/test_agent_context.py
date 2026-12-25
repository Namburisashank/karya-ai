
import json
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from backend.app.agent.context import (
    ClarificationExchange,
    PlanningContext,
    build_temporal_context,
    build_user_context,
)

from backend.app.schemas.agent import AgentPlanningRequest
from backend.app.core.enums import Language


TELUGU_REQUEST = (
    "\u0c2a\u0c48\u0c25\u0c3e\u0c28\u0c4d "
    "\u0c28\u0c4b\u0c1f\u0c4d\u0c38\u0c4d "
    "\u0c24\u0c2f\u0c3e\u0c30\u0c41 "
    "\u0c1a\u0c47\u0c2f\u0c02\u0c21\u0c3f."
)

HINDI_REQUEST = (
    "\u092a\u093e\u092f\u0925\u0928 "
    "\u0928\u094b\u091f\u094d\u0938 "
    "\u0924\u0948\u092f\u093e\u0930 "
    "\u0915\u0930\u0947\u0902\u0964"
)

TELUGU_QUESTION = (
    "\u0c0f "
    "\u0c38\u0c2e\u0c2f\u0c02\u0c32\u0c4b?"
)

TELUGU_ANSWER = (
    "\u0c09\u0c26\u0c2f\u0c02 "
    "10 "
    "\u0c17\u0c02\u0c1f\u0c32\u0c15\u0c41"
)


def test_default_timezone():
    context = PlanningContext()
    assert context.timezone_name == "Asia/Kolkata"


def test_default_clarifications():
    context = PlanningContext()
    assert context.clarifications == []


def test_invalid_timezone_rejected():
    with pytest.raises(ValidationError):
        PlanningContext(
            timezone_name="Invalid/Timezone"
        )


def test_valid_timezone_accepted():
    context = PlanningContext(
        timezone_name="America/New_York"
    )

    assert context.timezone_name == "America/New_York"


def test_temporal_context():
    context = PlanningContext()

    now = datetime(
        2026, 12, 25, 10, 0,
        tzinfo=timezone.utc,
    )

    result = json.loads(
        build_temporal_context(
            context,
            now=now,
        )
    )

    assert result["timezone"] == "Asia/Kolkata"

    assert (
        result["current_local_datetime"]
        == "2026-12-25T15:30:00+05:30"
    )

    assert result["current_local_date"] == "2026-12-25"
    assert result["current_weekday"] == "Friday"


def test_timezone_date_rollover():
    now = datetime(
        2026, 12, 24, 20, 0,
        tzinfo=timezone.utc,
    )

    result = json.loads(
        build_temporal_context(
            PlanningContext(),
            now=now,
        )
    )

    assert result["current_local_date"] == "2026-12-25"


def test_naive_datetime_rejected():
    with pytest.raises(ValueError):
        build_temporal_context(
            PlanningContext(),
            now=datetime(2026, 12, 25),
        )


def test_original_request_preserved():
    request_text = "Prepare Python interview notes."

    result = build_user_context(
        request_text,
        PlanningContext(),
    )

    assert result == request_text


@pytest.mark.parametrize(
    "request_text",
    [
        "Prepare Python interview notes.",
        TELUGU_REQUEST,
        HINDI_REQUEST,
    ],
    ids=["english", "telugu", "hindi"],
)
def test_multilingual_request_preserved(request_text):
    result = build_user_context(
        request_text,
        PlanningContext(),
    )

    assert result == request_text


def test_clarification_context():
    context = PlanningContext(
        clarifications=[
            ClarificationExchange(
                question="What is the email address?",
                answer="friend@example.com",
            )
        ]
    )

    result = json.loads(
        build_user_context(
            "Prepare notes and email them.",
            context,
        )
    )

    assert (
        result["original_request"]
        == "Prepare notes and email them."
    )

    assert (
        result["clarifications"][0]["answer"]
        == "friend@example.com"
    )


def test_multiple_clarifications():
    context = PlanningContext(
        clarifications=[
            ClarificationExchange(
                question="What date?",
                answer="December 26",
            ),
            ClarificationExchange(
                question="What time?",
                answer="10 AM",
            ),
        ]
    )

    result = json.loads(
        build_user_context(
            "Schedule interview preparation.",
            context,
        )
    )

    assert len(result["clarifications"]) == 2


def test_telugu_clarification_preserved():
    context = PlanningContext(
        clarifications=[
            ClarificationExchange(
                question=TELUGU_QUESTION,
                answer=TELUGU_ANSWER,
            )
        ]
    )

    result = json.loads(
        build_user_context(
            TELUGU_REQUEST,
            context,
        )
    )

    assert result["original_request"] == TELUGU_REQUEST

    assert (
        result["clarifications"][0]["question"]
        == TELUGU_QUESTION
    )

    assert (
        result["clarifications"][0]["answer"]
        == TELUGU_ANSWER
    )

    assert any(
        0x0C00 <= ord(char) <= 0x0C7F
        for char in result["clarifications"][0]["answer"]
    )


def test_empty_clarification_rejected():
    with pytest.raises(ValidationError):
        ClarificationExchange(
            question="What time?",
            answer=" ",
        )


def test_clarification_limit():
    exchange = ClarificationExchange(
        question="What time?",
        answer="10 AM",
    )

    with pytest.raises(ValidationError):
        PlanningContext(
            clarifications=[exchange] * 11
        )


def test_unexpected_context_fields_rejected():
    with pytest.raises(ValidationError):
        PlanningContext(
            execute_immediately=True
        )


def test_agent_request_default_context():
    request = AgentPlanningRequest(
        request="Prepare Python notes."
    )

    assert request.context.timezone_name == "Asia/Kolkata"


def test_agent_request_telugu_context():
    request = AgentPlanningRequest(
        request=TELUGU_REQUEST,
        language=Language.TELUGU,
        context=PlanningContext(
            clarifications=[
                ClarificationExchange(
                    question=TELUGU_QUESTION,
                    answer="Python functions",
                )
            ]
        ),
    )

    assert request.language == Language.TELUGU
    assert request.request == TELUGU_REQUEST

    assert (
        request.context.clarifications[0].answer
        == "Python functions"
    )


def test_independent_default_contexts():
    first = AgentPlanningRequest(
        request="Prepare Python notes."
    )

    second = AgentPlanningRequest(
        request="Prepare Java notes."
    )

    first.context.clarifications.append(
        ClarificationExchange(
            question="Which topic?",
            answer="Functions",
        )
    )

    assert second.context.clarifications == []
