
from unittest.mock import Mock

import pytest

from pydantic import ValidationError

from backend.app.agent.planner import AgentPlanner

from backend.app.agent.prompts import (
    PLANNER_PROMPT_VERSION,
)

from backend.app.core.enums import (
    Language,
    InputType,
    ActionType,
)

from backend.app.core.exceptions import (
    SarvamResponseError,
    SarvamServiceError,
)

from backend.app.schemas.agent import (
    AgentPlanningRequest,
    AgentPlanningResponse,
)

from backend.app.schemas.llm import (
    LLMCompletionResponse,
    LLMTokenUsage,
)

from backend.app.schemas.planner import (
    ExecutionPlan,
    PlannedAction,
)

from backend.app.services.structured_output import (
    StructuredOutputService,
    StructuredCompletionResult,
)


@pytest.fixture
def mock_service():

    return Mock(
        spec=StructuredOutputService
    )


@pytest.fixture
def planner(mock_service):

    return AgentPlanner(
        service=mock_service
    )


def make_action():

    return PlannedAction(
        sequence_number=1,
        action_type=ActionType.GENERATE_DOCUMENT,
        title="Generate Python notes",
        description="Create Python interview notes.",
        parameters={
            "topic": "Python interview preparation",
        },
        depends_on=[],
    )


def make_result(
    language=Language.ENGLISH,
    actions=None,
    missing_information=None,
):

    if actions is None:

        actions = [make_action()]

    if missing_information is None:

        missing_information = []

    plan = ExecutionPlan(
        title="Interview preparation",
        intent="Prepare Python interview notes.",
        language=language,
        summary="Propose creating interview notes.",
        actions=actions,
        missing_information=missing_information,
    )

    completion = LLMCompletionResponse(
        content=plan.model_dump_json(),
        model="sarvam-105b",
        finish_reason="stop",
        latency_ms=1200,
        usage=LLMTokenUsage(
            prompt_tokens=700,
            completion_tokens=150,
            total_tokens=850,
            reasoning_tokens=0,
        ),
    )

    return StructuredCompletionResult(
        data=plan,
        completion=completion,
    )


def test_successful_planning(
    planner,
    mock_service,
):

    mock_service.generate.return_value = (
        make_result()
    )

    result = planner.plan(
        AgentPlanningRequest(
            request="Prepare Python interview notes."
        )
    )

    assert isinstance(
        result,
        AgentPlanningResponse,
    )

    assert len(result.plan.actions) == 1

    assert result.has_actionable_work is True

    assert result.requires_clarification is False


def test_correct_schema_used(
    planner,
    mock_service,
):

    mock_service.generate.return_value = (
        make_result()
    )

    planner.plan(
        AgentPlanningRequest(
            request="Prepare Python notes."
        )
    )

    kwargs = (
        mock_service.generate.call_args.kwargs
    )

    assert kwargs["schema"] is ExecutionPlan


def test_user_request_preserved(
    planner,
    mock_service,
):

    mock_service.generate.return_value = (
        make_result()
    )

    user_request = "Prepare Python interview notes."

    planner.plan(
        AgentPlanningRequest(
            request=user_request
        )
    )

    llm_request = (
        mock_service.generate
        .call_args.kwargs["request"]
    )

    assert len(llm_request.messages) == 2

    assert llm_request.messages[0].role == "system"

    assert llm_request.messages[1].role == "user"

    assert (
        llm_request.messages[1].content
        == user_request
    )


def test_planner_model_configuration(
    planner,
    mock_service,
):

    mock_service.generate.return_value = (
        make_result()
    )

    planner.plan(
        AgentPlanningRequest(
            request="Prepare Python notes."
        )
    )

    llm_request = (
        mock_service.generate
        .call_args.kwargs["request"]
    )

    assert llm_request.temperature == 0.1

    assert llm_request.max_tokens == 4096

    assert llm_request.reasoning_effort == "low"

    assert llm_request.response_format == (
        "json_object"
    )


def test_metadata_preserved(
    planner,
    mock_service,
):

    mock_service.generate.return_value = (
        make_result()
    )

    result = planner.plan(
        AgentPlanningRequest(
            request="Prepare Python notes."
        )
    )

    assert result.metadata.model == "sarvam-105b"

    assert result.metadata.latency_ms == 1200

    assert result.metadata.usage.total_tokens == 850

    assert (
        result.metadata.prompt_version
        == PLANNER_PROMPT_VERSION
    )


@pytest.mark.parametrize(
    "language",
    [
        Language.ENGLISH,
        Language.TELUGU,
        Language.HINDI,
    ],
)
def test_supported_languages(
    planner,
    mock_service,
    language,
):

    mock_service.generate.return_value = (
        make_result(language=language)
    )

    result = planner.plan(
        AgentPlanningRequest(
            request="Prepare Python notes.",
            language=language,
        )
    )

    assert result.plan.language == language

    llm_request = (
        mock_service.generate
        .call_args.kwargs["request"]
    )

    assert (
        "REQUESTED LANGUAGE:\n"
        + language.value
    ) in llm_request.messages[0].content


def test_language_mismatch_rejected(
    planner,
    mock_service,
):

    mock_service.generate.return_value = (
        make_result(
            language=Language.ENGLISH
        )
    )

    with pytest.raises(SarvamResponseError):

        planner.plan(
            AgentPlanningRequest(
                request="Prepare Python notes.",
                language=Language.TELUGU,
            )
        )


def test_partial_plan_with_clarification(
    planner,
    mock_service,
):

    mock_service.generate.return_value = (
        make_result(
            missing_information=[
                "What is the recipient email address?"
            ]
        )
    )

    result = planner.plan(
        AgentPlanningRequest(
            request="Prepare notes and email them."
        )
    )

    assert result.requires_clarification is True

    assert result.has_actionable_work is True

    assert len(result.plan.actions) == 1


def test_clarification_without_actions(
    planner,
    mock_service,
):

    mock_service.generate.return_value = (
        make_result(
            actions=[],
            missing_information=[
                "Who should receive the email?",
                "What should the email contain?",
            ],
        )
    )

    result = planner.plan(
        AgentPlanningRequest(
            request="Send an email."
        )
    )

    assert result.requires_clarification is True

    assert result.has_actionable_work is False

    assert result.plan.actions == []


def test_voice_input_accepted(
    planner,
    mock_service,
):

    mock_service.generate.return_value = (
        make_result()
    )

    result = planner.plan(
        AgentPlanningRequest(
            request="Prepare Python notes.",
            input_type=InputType.VOICE,
        )
    )

    assert result.has_actionable_work is True


def test_provider_error_propagated(
    planner,
    mock_service,
):

    mock_service.generate.side_effect = (
        SarvamServiceError(
            message="AI service unavailable.",
            code="SARVAM_PROVIDER_ERROR",
            status_code=503,
            retryable=True,
        )
    )

    with pytest.raises(SarvamServiceError) as exc:

        planner.plan(
            AgentPlanningRequest(
                request="Prepare Python notes."
            )
        )

    assert exc.value.retryable is True

    assert exc.value.code == (
        "SARVAM_PROVIDER_ERROR"
    )


def test_no_automatic_retry(
    planner,
    mock_service,
):

    mock_service.generate.side_effect = (
        SarvamResponseError()
    )

    with pytest.raises(SarvamResponseError):

        planner.plan(
            AgentPlanningRequest(
                request="Prepare Python notes."
            )
        )

    mock_service.generate.assert_called_once()


@pytest.mark.parametrize(
    "request_text",
    [
        "",
        "  ",
        "Hi",
        "a" * 10001,
    ],
)
def test_invalid_request_rejected(request_text):

    with pytest.raises(ValidationError):

        AgentPlanningRequest(
            request=request_text
        )


def test_invalid_language_rejected():

    with pytest.raises(ValidationError):

        AgentPlanningRequest(
            request="Prepare Python notes.",
            language="unsupported",
        )


def test_unexpected_fields_rejected():

    with pytest.raises(ValidationError):

        AgentPlanningRequest(
            request="Prepare Python notes.",
            execute_immediately=True,
        )
