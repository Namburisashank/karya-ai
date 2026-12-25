import json

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest

from backend.app.agent.context import (
    ClarificationExchange,
    PlanningContext,
)

from backend.app.agent.planner import AgentPlanner

from backend.app.core.enums import (
    ActionType,
    Language,
)

from backend.app.core.exceptions import (
    KaryaError,
    SarvamResponseError,
    SarvamServiceError,
)

from backend.app.schemas.planner import ExecutionPlan

from backend.app.schemas.agent import (
    AgentPlanningRequest,
)

from backend.app.services.llm_service import (
    LLMService,
)

from backend.app.services.structured_output import (
    StructuredOutputService,
)


def make_plan(language="en-IN"):

    return {
        "title": "Python interview preparation",
        "intent": "Prepare notes and email them.",
        "language": language,
        "summary": "Generate notes and prepare an email.",
        "missing_information": [],
        "actions": [
            {
                "sequence_number": 1,
                "action_type": "generate_document",
                "title": "Generate Python notes",
                "description": "Create interview notes.",
                "parameters": {
                    "topic": "Python interview preparation"
                },
                "depends_on": [],
            },
            {
                "sequence_number": 2,
                "action_type": "prepare_email",
                "title": "Prepare email",
                "description": "Prepare an email with notes.",
                "parameters": {
                    "recipient": "friend@example.com",
                    "subject": "Python interview notes",
                },
                "depends_on": [1],
            },
        ],
    }


def make_provider_response(
    content,
    finish_reason="stop",
):

    return SimpleNamespace(
        model="sarvam-105b",
        choices=[
            SimpleNamespace(
                finish_reason=finish_reason,
                message=SimpleNamespace(
                    content=content
                ),
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=700,
            completion_tokens=200,
            total_tokens=900,
            completion_tokens_details=SimpleNamespace(
                reasoning_tokens=0
            ),
        ),
    )


@pytest.fixture
def planner():

    return AgentPlanner(
        service=StructuredOutputService(
            service=LLMService()
        )
    )


@pytest.fixture
def mock_provider():

    with patch(
        "backend.app.services.llm_service.get_sarvam_client"
    ) as mock_get_client:

        client = MagicMock()

        mock_get_client.return_value = client

        completion = client.chat.completions_v2

        completion.return_value = make_provider_response(
            json.dumps(make_plan())
        )

        yield completion


def test_complete_planning_pipeline(
    planner,
    mock_provider,
):

    result = planner.plan(
        AgentPlanningRequest(
            request="Prepare Python notes and email them to friend@example.com."
        )
    )

    assert result.has_actionable_work is True
    assert result.requires_clarification is False
    assert len(result.plan.actions) == 2

    assert (
        result.plan.actions[0].action_type
        == ActionType.GENERATE_DOCUMENT
    )

    assert (
        result.plan.actions[1].action_type
        == ActionType.PREPARE_EMAIL
    )

    mock_provider.assert_called_once()


def test_action_dependencies_preserved(
    planner,
    mock_provider,
):

    result = planner.plan(
        AgentPlanningRequest(
            request="Prepare notes and an email to friend@example.com."
        )
    )

    assert result.plan.actions[0].depends_on == []
    assert result.plan.actions[1].depends_on == [1]


def test_provider_configuration(
    planner,
    mock_provider,
):

    planner.plan(
        AgentPlanningRequest(
            request="Prepare Python notes."
        )
    )

    options = mock_provider.call_args.kwargs

    assert options["temperature"] == 0.1
    assert options["max_tokens"] == 4096
    assert options["reasoning_effort"] == "low"

    response_format = options["response_format"]
    assert response_format["type"] == "json_schema"
    config = response_format["json_schema"]
    assert config["name"] == "karya_execution_plan"
    assert config["strict"] is True
    assert config["schema"] == ExecutionPlan.model_json_schema()


def test_usage_metadata_preserved(
    planner,
    mock_provider,
):

    result = planner.plan(
        AgentPlanningRequest(
            request="Prepare Python notes."
        )
    )

    assert result.metadata.model == "sarvam-105b"
    assert result.metadata.usage.prompt_tokens == 700
    assert result.metadata.usage.completion_tokens == 200
    assert result.metadata.usage.total_tokens == 900
    assert result.metadata.latency_ms >= 0


def test_temporal_context_reaches_provider(
    planner,
    mock_provider,
):

    planner.plan(
        AgentPlanningRequest(
            request="Prepare notes tomorrow.",
            context=PlanningContext(
                timezone_name="Asia/Kolkata"
            ),
        )
    )

    messages = mock_provider.call_args.kwargs["messages"]

    system_prompt = messages[0]["content"]

    temporal_json = system_prompt.split(
        "APPLICATION TEMPORAL CONTEXT:\n",
        1,
    )[1]

    context = json.loads(temporal_json)

    assert context["timezone"] == "Asia/Kolkata"
    assert "current_local_datetime" in context
    assert "current_local_date" in context
    assert "current_weekday" in context


def test_clarification_reaches_provider(
    planner,
    mock_provider,
):

    planner.plan(
        AgentPlanningRequest(
            request="Prepare notes and email them.",
            context=PlanningContext(
                clarifications=[
                    ClarificationExchange(
                        question="What is the email address?",
                        answer="friend@example.com",
                    )
                ]
            ),
        )
    )

    messages = mock_provider.call_args.kwargs["messages"]

    payload = json.loads(
        messages[1]["content"]
    )

    assert (
        payload["original_request"]
        == "Prepare notes and email them."
    )

    assert (
        payload["clarifications"][0]["answer"]
        == "friend@example.com"
    )


@pytest.mark.parametrize(
    "language,request_text",
    [
        (
            Language.ENGLISH,
            "Prepare Python notes.",
        ),
        (
            Language.TELUGU,
            "\u0c2a\u0c48\u0c25\u0c3e\u0c28\u0c4d "
            "\u0c28\u0c4b\u0c1f\u0c4d\u0c38\u0c4d "
            "\u0c24\u0c2f\u0c3e\u0c30\u0c41 "
            "\u0c1a\u0c47\u0c2f\u0c02\u0c21\u0c3f.",
        ),
        (
            Language.HINDI,
            "\u092a\u093e\u092f\u0925\u0928 "
            "\u0928\u094b\u091f\u094d\u0938 "
            "\u0924\u0948\u092f\u093e\u0930 "
            "\u0915\u0930\u0947\u0902\u0964",
        ),
    ],
    ids=["english", "telugu", "hindi"],
)
def test_multilingual_pipeline(
    planner,
    mock_provider,
    language,
    request_text,
):

    mock_provider.return_value = make_provider_response(
        json.dumps(
            make_plan(language.value)
        )
    )

    result = planner.plan(
        AgentPlanningRequest(
            request=request_text,
            language=language,
        )
    )

    messages = mock_provider.call_args.kwargs["messages"]

    assert messages[1]["content"] == request_text
    assert result.plan.language == language
    assert language.value in messages[0]["content"]


def test_partial_plan_with_missing_information(
    planner,
    mock_provider,
):

    payload = make_plan()

    payload["actions"] = payload["actions"][:1]

    payload["missing_information"] = [
        "What is the recipient email address?"
    ]

    mock_provider.return_value = make_provider_response(
        json.dumps(payload)
    )

    result = planner.plan(
        AgentPlanningRequest(
            request="Prepare notes and email them."
        )
    )

    assert result.requires_clarification is True
    assert result.has_actionable_work is True
    assert len(result.plan.actions) == 1


def test_clarification_only_pipeline(
    planner,
    mock_provider,
):

    payload = make_plan()

    payload["actions"] = []

    payload["missing_information"] = [
        "What date and time should be scheduled?"
    ]

    mock_provider.return_value = make_provider_response(
        json.dumps(payload)
    )

    result = planner.plan(
        AgentPlanningRequest(
            request="Schedule a meeting."
        )
    )

    assert result.requires_clarification is True
    assert result.has_actionable_work is False


def test_invalid_json_rejected(
    planner,
    mock_provider,
):

    mock_provider.return_value = make_provider_response(
        "This is not valid JSON."
    )

    with pytest.raises(SarvamResponseError):

        planner.plan(
            AgentPlanningRequest(
                request="Prepare Python notes."
            )
        )

    mock_provider.assert_called_once()


def test_unsupported_action_rejected(
    planner,
    mock_provider,
):

    payload = make_plan()

    payload["actions"][0]["action_type"] = (
        "execute_shell_command"
    )

    mock_provider.return_value = make_provider_response(
        json.dumps(payload)
    )

    with pytest.raises(SarvamResponseError):

        planner.plan(
            AgentPlanningRequest(
                request="Execute a shell command."
            )
        )


def test_ai_approval_injection_rejected(
    planner,
    mock_provider,
):

    payload = make_plan()

    payload["actions"][0]["requires_approval"] = False

    mock_provider.return_value = make_provider_response(
        json.dumps(payload)
    )

    with pytest.raises(SarvamResponseError):

        planner.plan(
            AgentPlanningRequest(
                request="Prepare Python notes."
            )
        )


def test_forward_dependency_rejected(
    planner,
    mock_provider,
):

    payload = make_plan()

    payload["actions"][0]["depends_on"] = [2]

    mock_provider.return_value = make_provider_response(
        json.dumps(payload)
    )

    with pytest.raises(SarvamResponseError):

        planner.plan(
            AgentPlanningRequest(
                request="Prepare Python notes."
            )
        )


def test_duplicate_json_keys_rejected(
    planner,
    mock_provider,
):

    mock_provider.return_value = make_provider_response(
        '{"title":"First","title":"Second"}'
    )

    with pytest.raises(SarvamResponseError):

        planner.plan(
            AgentPlanningRequest(
                request="Prepare Python notes."
            )
        )


def test_language_mismatch_rejected(
    planner,
    mock_provider,
):

    with pytest.raises(SarvamResponseError):

        planner.plan(
            AgentPlanningRequest(
                request="Prepare Python notes.",
                language=Language.TELUGU,
            )
        )


def test_truncated_response_rejected(
    planner,
    mock_provider,
):

    mock_provider.return_value = make_provider_response(
        json.dumps(make_plan()),
        finish_reason="length",
    )

    with pytest.raises(SarvamResponseError):

        planner.plan(
            AgentPlanningRequest(
                request="Prepare Python notes."
            )
        )

    mock_provider.assert_called_once()


def test_provider_timeout_handled(
    planner,
    mock_provider,
):

    mock_provider.side_effect = httpx.ReadTimeout(
        "Simulated timeout"
    )

    with pytest.raises(SarvamServiceError) as error:

        planner.plan(
            AgentPlanningRequest(
                request="Prepare Python notes."
            )
        )

    assert error.value.retryable is True
    assert error.value.status_code == 504

    mock_provider.assert_called_once()


def test_oversized_context_rejected_before_provider(
    planner,
    mock_provider,
):

    context = PlanningContext(
        clarifications=[
            ClarificationExchange(
                question="Q" * 2000,
                answer="A" * 5000,
            )
            for _ in range(5)
        ]
    )

    with pytest.raises(KaryaError) as error:

        planner.plan(
            AgentPlanningRequest(
                request="Prepare Python notes.",
                context=context,
            )
        )

    assert (
        error.value.code
        == "PLANNING_CONTEXT_TOO_LARGE"
    )

    assert error.value.status_code == 422

    mock_provider.assert_not_called()

def test_invented_recipient_removed_by_planner(planner, mock_provider):
    result = planner.plan(AgentPlanningRequest(
        request="Prepare Python notes and email them to my friend."
    ))
    assert result.has_actionable_work is True
    assert result.requires_clarification is True
    assert [a.action_type for a in result.plan.actions] == [ActionType.GENERATE_DOCUMENT]
    mock_provider.assert_called_once()
