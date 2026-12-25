
from contextlib import contextmanager
from functools import lru_cache

import httpx

from sarvamai import (
    SarvamAI,
    UnauthorizedError,
    ForbiddenError,
    PaymentRequiredError,
    TooManyRequestsError,
    BadRequestError,
    UnprocessableEntityError,
    NotFoundError,
    RequestTimeoutError,
    GatewayTimeoutError,
    InternalServerError,
    ServiceUnavailableError,
    BadGatewayError,
    ContentTooLargeError,
)

from ..core.config import get_settings
from ..core.exceptions import SarvamServiceError


@lru_cache(maxsize=1)
def get_sarvam_client() -> SarvamAI:

    settings = get_settings()

    api_key = (
        settings.SARVAM_API_KEY
        .get_secret_value()
        .strip()
    )

    if not api_key:

        raise SarvamServiceError(
            message="AI service is not configured.",
            code="SARVAM_CONFIGURATION_ERROR",
            status_code=503,
        )

    return SarvamAI(
        api_subscription_key=api_key,
        timeout=settings.SARVAM_TIMEOUT_SECONDS,
        follow_redirects=False,
    )


@contextmanager
def handle_sarvam_errors():

    try:

        yield

    except SarvamServiceError:

        raise

    except (UnauthorizedError, ForbiddenError):

        raise SarvamServiceError(
            message="AI service authentication failed.",
            code="SARVAM_AUTH_ERROR",
            status_code=503,
        ) from None

    except PaymentRequiredError:

        raise SarvamServiceError(
            message="AI service credits are unavailable.",
            code="SARVAM_CREDITS_EXHAUSTED",
            status_code=503,
        ) from None

    except TooManyRequestsError:

        raise SarvamServiceError(
            message=(
                "The AI service is busy. "
                "Please try again shortly."
            ),
            code="SARVAM_RATE_LIMIT",
            status_code=429,
            retryable=True,
        ) from None

    except (
        RequestTimeoutError,
        GatewayTimeoutError,
        httpx.TimeoutException,
    ):

        raise SarvamServiceError(
            message="The AI service request timed out.",
            code="SARVAM_TIMEOUT",
            status_code=504,
            retryable=True,
        ) from None

    except (
        BadRequestError,
        UnprocessableEntityError,
        ContentTooLargeError,
    ):

        raise SarvamServiceError(
            message="The AI provider rejected the request.",
            code="SARVAM_INVALID_REQUEST",
            status_code=502,
        ) from None

    except NotFoundError:

        raise SarvamServiceError(
            message="The requested AI resource is unavailable.",
            code="SARVAM_RESOURCE_NOT_FOUND",
            status_code=502,
        ) from None

    except (
        InternalServerError,
        ServiceUnavailableError,
        BadGatewayError,
    ):

        raise SarvamServiceError(
            message="The AI service is temporarily unavailable.",
            code="SARVAM_PROVIDER_ERROR",
            status_code=503,
            retryable=True,
        ) from None

    except httpx.RequestError:

        raise SarvamServiceError(
            message="Unable to connect to the AI service.",
            code="SARVAM_NETWORK_ERROR",
            status_code=503,
            retryable=True,
        ) from None
