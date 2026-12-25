
from unittest.mock import patch

import httpx
import pytest

from pydantic import SecretStr

from backend.app.core.exceptions import (
    KaryaError,
    SarvamServiceError,
    SarvamResponseError,
)

from backend.app.services.sarvam_client import (
    get_sarvam_client,
    handle_sarvam_errors,
)


@pytest.fixture(autouse=True)
def clear_client_cache():

    get_sarvam_client.cache_clear()

    yield

    get_sarvam_client.cache_clear()


def test_application_exception():

    error = KaryaError(
        message="Test error",
        code="TEST_ERROR",
        status_code=400,
    )

    assert error.message == "Test error"
    assert error.code == "TEST_ERROR"
    assert error.status_code == 400
    assert error.retryable is False


def test_sarvam_response_error():

    error = SarvamResponseError()

    assert error.code == "SARVAM_INVALID_RESPONSE"
    assert error.status_code == 502


@patch(
    "backend.app.services.sarvam_client.SarvamAI"
)
@patch(
    "backend.app.services.sarvam_client.get_settings"
)
def test_client_initialization(
    mock_settings,
    mock_sarvam,
):

    settings = mock_settings.return_value

    settings.SARVAM_API_KEY = SecretStr(
        "test-api-key"
    )

    settings.SARVAM_TIMEOUT_SECONDS = 60.0

    client = get_sarvam_client()

    mock_sarvam.assert_called_once_with(
        api_subscription_key="test-api-key",
        timeout=60.0,
        follow_redirects=False,
    )

    assert client is mock_sarvam.return_value


@patch(
    "backend.app.services.sarvam_client.SarvamAI"
)
@patch(
    "backend.app.services.sarvam_client.get_settings"
)
def test_client_is_cached(
    mock_settings,
    mock_sarvam,
):

    settings = mock_settings.return_value

    settings.SARVAM_API_KEY = SecretStr(
        "test-api-key"
    )

    settings.SARVAM_TIMEOUT_SECONDS = 60.0

    first = get_sarvam_client()
    second = get_sarvam_client()

    assert first is second

    mock_sarvam.assert_called_once()


@patch(
    "backend.app.services.sarvam_client.get_settings"
)
def test_empty_api_key_rejected(mock_settings):

    mock_settings.return_value.SARVAM_API_KEY = (
        SecretStr("")
    )

    with pytest.raises(SarvamServiceError) as exc:

        get_sarvam_client()

    assert (
        exc.value.code
        == "SARVAM_CONFIGURATION_ERROR"
    )


def test_successful_error_context():

    with handle_sarvam_errors():

        result = "success"

    assert result == "success"


def test_timeout_handling():

    with pytest.raises(SarvamServiceError) as exc:

        with handle_sarvam_errors():

            raise httpx.ReadTimeout(
                "Internal timeout details"
            )

    assert exc.value.code == "SARVAM_TIMEOUT"
    assert exc.value.status_code == 504
    assert exc.value.retryable is True


def test_network_error_handling():

    with pytest.raises(SarvamServiceError) as exc:

        with handle_sarvam_errors():

            raise httpx.ConnectError(
                "Internal network details"
            )

    assert exc.value.code == "SARVAM_NETWORK_ERROR"
    assert exc.value.retryable is True


def test_existing_service_error_preserved():

    original = SarvamServiceError(
        message="Test service error",
        code="TEST_SERVICE_ERROR",
    )

    with pytest.raises(SarvamServiceError) as exc:

        with handle_sarvam_errors():

            raise original

    assert exc.value is original


def test_sensitive_error_details_hidden():

    with pytest.raises(SarvamServiceError) as exc:

        with handle_sarvam_errors():

            raise httpx.ConnectError(
                "Sensitive internal information"
            )

    assert (
        "Sensitive internal information"
        not in str(exc.value)
    )


def test_unexpected_programming_error_not_hidden():

    with pytest.raises(TypeError):

        with handle_sarvam_errors():

            raise TypeError("Programming error")
