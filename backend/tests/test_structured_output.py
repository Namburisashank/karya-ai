import json

from unittest.mock import Mock, patch

import pytest

from backend.app.core.exceptions import (
    SarvamResponseError,
)

from backend.app.schemas.llm import (
    LLMMessage,
    LLMCompletionRequest,
    LLMCompletionResponse,
)

from backend.app.schemas.planner import (
    ExecutionPlan,
)

from backend.app.services.structured_output import (
    StructuredOutputService,
)

from backend.app.services.llm_service import (
    LLMService,
)


@pytest.fixture
def service():

    return StructuredOutputService()


def make_plan():

    return {
        "title": "Interview preparation",
        "intent": "Prepare Python interview notes.",
        "language": "en-IN",
        "summary": "Generate interview preparation notes.",
        "missing_information": [],
        "actions": [
            {
                "sequence_number": 1,
                "action_type": "generate_document",
                "title": "Generate interview notes",
                "description": "Create Python interview notes.",
                "parameters": {
                    "topic": "Python",
                },
                "depends_on": [],
            }
        ],
    }


def test_valid_structured_plan(service):

    result = service.parse(
        json.dumps(make_plan()),
        ExecutionPlan,
    )

    assert isinstance(result, ExecutionPlan)
    assert len(result.actions) == 1

    assert (
        result.actions[0].action_type.value
        == "generate_document"
    )


def test_invalid_json_rejected(service):

    with pytest.raises(SarvamResponseError):

        service.parse(
            "{invalid-json}",
            ExecutionPlan,
        )


def test_empty_json_rejected(service):

    with pytest.raises(SarvamResponseError):

        service.parse(
            "",
            ExecutionPlan,
        )


@pytest.mark.parametrize(
    "content",
    ["[]", "null", "123", '"hello"'],
)
def test_non_object_json_rejected(
    service,
    content,
):

    with pytest.raises(SarvamResponseError):

        service.parse(
            content,
            ExecutionPlan,
        )


def test_missing_required_fields(service):

    with pytest.raises(SarvamResponseError):

        service.parse(
            "{}",
            ExecutionPlan,
        )


def test_duplicate_json_keys_rejected(service):

    with pytest.raises(SarvamResponseError):

        service.parse(
            '{"title":"First","title":"Second"}',
            ExecutionPlan,
        )


@pytest.mark.parametrize(
    "constant",
    ["NaN", "Infinity", "-Infinity"],
)
def test_invalid_json_constants(
    service,
    constant,
):

    with pytest.raises(SarvamResponseError):

        service.parse(
            '{"value":' + constant + '}',
            ExecutionPlan,
        )


def test_markdown_wrapped_json_rejected(service):

    content = (
        "```json\n"
        + json.dumps(make_plan())
        + "\n```"
    )

    with pytest.raises(SarvamResponseError):

        service.parse(
            content,
            ExecutionPlan,
        )


def test_unsupported_action_rejected(service):

    plan = make_plan()

    plan["actions"][0]["action_type"] = (
        "execute_shell_command"
    )

    with pytest.raises(SarvamResponseError):

        service.parse(
            json.dumps(plan),
            ExecutionPlan,
        )


def test_approval_override_rejected(service):

    plan = make_plan()

    plan["actions"][0]["requires_approval"] = False

    with pytest.raises(SarvamResponseError):

        service.parse(
            json.dumps(plan),
            ExecutionPlan,
        )


def test_invalid_dependency_rejected(service):

    plan = make_plan()

    plan["actions"][0]["depends_on"] = [1]

    with pytest.raises(SarvamResponseError):

        service.parse(
            json.dumps(plan),
            ExecutionPlan,
        )


def test_oversized_response_rejected(service):

    content = "a" * (
        service.MAX_RESPONSE_LENGTH + 1
    )

    with pytest.raises(SarvamResponseError):

        service.parse(
            content,
            ExecutionPlan,
        )


def test_structured_generation():

    mock_llm = Mock(spec=LLMService)

    mock_llm.complete.return_value = (
        LLMCompletionResponse(
            content=json.dumps(make_plan()),
            model="sarvam-105b",
            finish_reason="stop",
            latency_ms=100,
        )
    )

    service = StructuredOutputService(
        service=mock_llm,
    )

    request = LLMCompletionRequest(
        messages=[
            LLMMessage(
                role="user",
                content="Return a JSON interview plan.",
            )
        ]
    )

    result = service.generate(
        request,
        ExecutionPlan,
    )

    assert isinstance(
        result.data,
        ExecutionPlan,
    )

    assert result.completion.latency_ms == 100

    sent_request = (
        mock_llm.complete.call_args.args[0]
    )

    assert sent_request.response_format == "json_schema"
    config = sent_request.json_schema_config
    assert config is not None
    assert config.name == "karya_execution_plan"
    assert config.strict is True
    assert config.schema_definition == ExecutionPlan.model_json_schema()
    assert request.json_schema_config is None

    assert request.response_format == "text"

    mock_llm.complete.assert_called_once()


@patch(
    "backend.app.services.llm_service.get_settings"
)
@patch(
    "backend.app.services.llm_service.get_sarvam_client"
)
def test_json_format_forwarded_to_sdk(
    mock_client,
    mock_settings,
):

    settings = mock_settings.return_value

    settings.SARVAM_LLM_MODEL = "sarvam-105b"
    settings.SARVAM_TEMPERATURE = 0.3
    settings.SARVAM_MAX_TOKENS = 4096

    from types import SimpleNamespace

    client = mock_client.return_value

    client.chat.completions_v2.return_value = (
        SimpleNamespace(
            model="sarvam-105b",
            choices=[
                SimpleNamespace(
                    finish_reason="stop",
                    message=SimpleNamespace(
                        content=json.dumps(make_plan()),
                    ),
                )
            ],
            usage=None,
        )
    )

    request = LLMCompletionRequest(
        messages=[
            LLMMessage(
                role="user",
                content="Return a JSON plan.",
            )
        ],
        response_format="json_object",
    )

    LLMService().complete(request)

    kwargs = (
        client.chat.completions_v2
        .call_args.kwargs
    )

    assert kwargs["response_format"] == {
        "type": "json_object",
    }
