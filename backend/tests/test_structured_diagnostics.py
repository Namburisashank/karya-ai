
import logging

import pytest

from pydantic import BaseModel

from backend.app.core.exceptions import (
    SarvamResponseError,
)

from backend.app.services.structured_output import (
    StructuredOutputService,
)


class SampleSchema(BaseModel):

    count: int


def test_diagnostics_disabled_by_default(caplog):

    service = StructuredOutputService()

    with caplog.at_level(logging.WARNING):

        with pytest.raises(SarvamResponseError):

            service.parse(
                '{"count":"invalid"}',
                SampleSchema,
            )

    assert "Schema validation failed" not in caplog.text


def test_diagnostics_reports_invalid_field(caplog):

    service = StructuredOutputService(
        diagnostics=True
    )

    with caplog.at_level(logging.WARNING):

        with pytest.raises(SarvamResponseError):

            service.parse(
                '{"count":"invalid"}',
                SampleSchema,
            )

    assert "Schema validation failed" in caplog.text
    assert "SampleSchema" in caplog.text
    assert "count" in caplog.text
    assert "int_parsing" in caplog.text


def test_diagnostics_does_not_log_input_value(caplog):

    service = StructuredOutputService(
        diagnostics=True
    )

    sensitive_value = "private-test-value-12345"

    with caplog.at_level(logging.WARNING):

        with pytest.raises(SarvamResponseError):

            service.parse(
                '{"count":"' + sensitive_value + '"}',
                SampleSchema,
            )

    assert sensitive_value not in caplog.text


def test_diagnostics_does_not_weaken_validation():

    service = StructuredOutputService(
        diagnostics=True
    )

    with pytest.raises(SarvamResponseError):

        service.parse(
            '{"count":"invalid"}',
            SampleSchema,
        )


def test_valid_response_with_diagnostics():

    service = StructuredOutputService(
        diagnostics=True
    )

    result = service.parse(
        '{"count":10}',
        SampleSchema,
    )

    assert result.count == 10
