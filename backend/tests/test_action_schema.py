
import pytest

from pydantic import ValidationError

from backend.app.schemas.action import (
    ActionApprovalRequest,
)
from backend.app.schemas.execution import (
    ToolExecutionResult,
)


VALID_HASH = "a" * 64


def test_valid_approval():

    request = ActionApprovalRequest(
        decision="approve",
        payload_hash=VALID_HASH,
    )

    assert request.decision == "approve"


def test_valid_rejection():

    request = ActionApprovalRequest(
        decision="reject",
        payload_hash=VALID_HASH,
        reason="Change the email recipient.",
    )

    assert request.decision == "reject"


def test_invalid_approval_decision():

    with pytest.raises(ValidationError):

        ActionApprovalRequest(
            decision="execute",
            payload_hash=VALID_HASH,
        )


def test_invalid_payload_hash():

    with pytest.raises(ValidationError):

        ActionApprovalRequest(
            decision="approve",
            payload_hash="invalid-hash",
        )


def test_missing_payload_hash():

    with pytest.raises(ValidationError):

        ActionApprovalRequest(
            decision="approve",
        )


def test_client_cannot_assign_approver():

    with pytest.raises(ValidationError):

        ActionApprovalRequest(
            decision="approve",
            payload_hash=VALID_HASH,
            approved_by_user_id="another-user",
        )


def test_client_cannot_override_status():

    with pytest.raises(ValidationError):

        ActionApprovalRequest(
            decision="approve",
            payload_hash=VALID_HASH,
            status="completed",
        )


def test_successful_tool_execution():

    result = ToolExecutionResult(
        success=True,
        message="Document generated successfully.",
        data={"filename": "interview.docx"},
    )

    assert result.success is True
    assert result.error_code is None


def test_failed_tool_execution():

    result = ToolExecutionResult(
        success=False,
        message="External service unavailable.",
        error_code="SERVICE_UNAVAILABLE",
        retryable=True,
    )

    assert result.success is False
    assert result.retryable is True


def test_failure_requires_error_code():

    with pytest.raises(ValidationError):

        ToolExecutionResult(
            success=False,
            message="Execution failed.",
        )


def test_success_cannot_contain_error_code():

    with pytest.raises(ValidationError):

        ToolExecutionResult(
            success=True,
            message="Execution successful.",
            error_code="UNKNOWN_ERROR",
        )


def test_success_cannot_be_retryable():

    with pytest.raises(ValidationError):

        ToolExecutionResult(
            success=True,
            message="Execution successful.",
            retryable=True,
        )
