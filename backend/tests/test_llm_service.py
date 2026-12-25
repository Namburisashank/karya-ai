
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest

from pydantic import ValidationError

from backend.app.core.exceptions import (
    SarvamResponseError,
    SarvamServiceError,
)

from backend.app.schemas.llm import (
    LLMMessage,
    LLMCompletionRequest,
)

from backend.app.services.llm_service import (
    LLMService,
)


@pytest.fixture
def service():

    return LLMService()


@pytest.fixture
def request_data():

    return LLMCompletionRequest(
        messages=[
            LLMMessage(
                role="system",
                content="You are Karya AI.",
            ),
            LLMMessage(
                role="user",
                content="Prepare interview notes.",
            ),
        ]
    )


@pytest.fixture
def mock_client():

    with patch(
        "backend.app.services.llm_service."
        "get_sarvam_client"
    ) as mock:

        yield mock.return_value


@pytest.fixture
def mock_settings():

    with patch(
        "backend.app.services.llm_service."
        "get_settings"
    ) as mock:

        settings = mock.return_value

        settings.SARVAM_LLM_MODEL = "sarvam-105b"
        settings.SARVAM_TEMPERATURE = 0.3
        settings.SARVAM_MAX_TOKENS = 4096

        yield settings


def make_response(
    content="Interview preparation plan.",
    finish_reason="stop",
    include_usage=True,
):

    usage = None

    if include_usage:

        usage = SimpleNamespace(
            prompt_tokens=30,
            completion_tokens=100,
            total_tokens=130,
            completion_tokens_details=(
                SimpleNamespace(
                    reasoning_tokens=40,
                )
            ),
        )

    return SimpleNamespace(
        model="sarvam-105b",
        choices=[
            SimpleNamespace(
                finish_reason=finish_reason,
                message=SimpleNamespace(
                    content=content,
                ),
            )
        ],
        usage=usage,
    )


def test_successful_completion(
    service,
    request_data,
    mock_client,
    mock_settings,
):

    mock_client.chat.completions_v2.return_value = (
        make_response()
    )

    result = service.complete(request_data)

    assert result.content == (
        "Interview preparation plan."
    )

    assert result.model == "sarvam-105b"
    assert result.finish_reason == "stop"
    assert result.latency_ms >= 0


def test_token_usage_extraction(
    service,
    request_data,
    mock_client,
    mock_settings,
):

    mock_client.chat.completions_v2.return_value = (
        make_response()
    )

    result = service.complete(request_data)

    assert result.usage.prompt_tokens == 30
    assert result.usage.completion_tokens == 100
    assert result.usage.total_tokens == 130
    assert result.usage.reasoning_tokens == 40


def test_default_model_configuration(
    service,
    request_data,
    mock_client,
    mock_settings,
):

    mock_client.chat.completions_v2.return_value = (
        make_response()
    )

    service.complete(request_data)

    kwargs = (
        mock_client.chat.completions_v2
        .call_args.kwargs
    )

    assert kwargs["model"] == "sarvam-105b"
    assert kwargs["temperature"] == 0.3
    assert kwargs["max_tokens"] == 4096
    assert kwargs["reasoning_effort"] == "low"


def test_custom_model_configuration(
    service,
    mock_client,
    mock_settings,
):

    request = LLMCompletionRequest(
        messages=[
            LLMMessage(
                role="user",
                content="Prepare a detailed plan.",
            )
        ],
        temperature=0.0,
        max_tokens=2048,
        reasoning_effort="medium",
    )

    mock_client.chat.completions_v2.return_value = (
        make_response()
    )

    service.complete(request)

    kwargs = (
        mock_client.chat.completions_v2
        .call_args.kwargs
    )

    assert kwargs["temperature"] == 0.0
    assert kwargs["max_tokens"] == 2048
    assert kwargs["reasoning_effort"] == "medium"


def test_missing_usage(
    service,
    request_data,
    mock_client,
    mock_settings,
):

    mock_client.chat.completions_v2.return_value = (
        make_response(include_usage=False)
    )

    result = service.complete(request_data)

    assert result.usage.total_tokens is None
    assert result.usage.reasoning_tokens is None


def test_empty_choices_rejected(
    service,
    request_data,
    mock_client,
    mock_settings,
):

    mock_client.chat.completions_v2.return_value = (
        SimpleNamespace(choices=[])
    )

    with pytest.raises(SarvamResponseError):

        service.complete(request_data)


@pytest.mark.parametrize(
    "content",
    [None, "", "   ", 123],
)
def test_invalid_content_rejected(
    service,
    request_data,
    mock_client,
    mock_settings,
    content,
):

    mock_client.chat.completions_v2.return_value = (
        make_response(content=content)
    )

    with pytest.raises(SarvamResponseError):

        service.complete(request_data)


def test_truncated_response_rejected(
    service,
    request_data,
    mock_client,
    mock_settings,
):

    mock_client.chat.completions_v2.return_value = (
        make_response(finish_reason="length")
    )

    with pytest.raises(SarvamResponseError):

        service.complete(request_data)


def test_unexpected_finish_reason_rejected(
    service,
    request_data,
    mock_client,
    mock_settings,
):

    mock_client.chat.completions_v2.return_value = (
        make_response(finish_reason="tool_calls")
    )

    with pytest.raises(SarvamResponseError):

        service.complete(request_data)


def test_provider_timeout(
    service,
    request_data,
    mock_client,
    mock_settings,
):

    mock_client.chat.completions_v2.side_effect = (
        httpx.ReadTimeout("Test timeout")
    )

    with pytest.raises(SarvamServiceError) as exc:

        service.complete(request_data)

    assert exc.value.code == "SARVAM_TIMEOUT"

    mock_client.chat.completions_v2.assert_called_once()


def test_empty_messages_rejected():

    with pytest.raises(ValidationError):

        LLMCompletionRequest(messages=[])


def test_invalid_message_role_rejected():

    with pytest.raises(ValidationError):

        LLMMessage(
            role="administrator",
            content="Test message",
        )


def test_invalid_temperature_rejected():

    with pytest.raises(ValidationError):

        LLMCompletionRequest(
            messages=[
                LLMMessage(
                    role="user",
                    content="Test message",
                )
            ],
            temperature=2.0,
        )


def test_invalid_token_limit_rejected():

    with pytest.raises(ValidationError):

        LLMCompletionRequest(
            messages=[
                LLMMessage(
                    role="user",
                    content="Test message",
                )
            ],
            max_tokens=0,
        )
