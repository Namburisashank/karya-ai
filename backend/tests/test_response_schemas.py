
from datetime import datetime, timezone

import pytest

from pydantic import ValidationError

from backend.app.schemas.artifact import ArtifactResponse
from backend.app.schemas.connection import ConnectionResponse
from backend.app.schemas.user import (
    UserResponse,
    UserUpdateRequest,
)
from backend.app.schemas.workflow_detail import (
    WorkflowDetailResponse,
)


NOW = datetime.now(timezone.utc)


def make_artifact():

    return {
        "id": "artifact-1",
        "action_id": "action-1",
        "artifact_type": "document",
        "filename": "interview.docx",
        "mime_type": (
            "application/vnd.openxmlformats-"
            "officedocument.wordprocessingml.document"
        ),
        "file_size": 1024,
        "checksum_sha256": "a" * 64,
        "created_at": NOW,
        "updated_at": NOW,
        "storage_path": "private/interview.docx",
    }


def make_connection():

    return {
        "id": "connection-1",
        "provider": "google",
        "account_email": "user@example.com",
        "status": "connected",
        "scopes": ["calendar"],
        "created_at": NOW,
        "updated_at": NOW,
        "encrypted_access_token": "test-secret",
        "encrypted_refresh_token": "test-secret",
        "provider_account_id": "private-account-id",
        "user_id": "private-user-id",
    }


def test_valid_artifact_response():

    artifact = ArtifactResponse.model_validate(
        make_artifact()
    )

    assert artifact.filename == "interview.docx"
    assert artifact.file_size == 1024


def test_artifact_storage_path_is_hidden():

    artifact = ArtifactResponse.model_validate(
        make_artifact()
    )

    assert "storage_path" not in artifact.model_dump()


def test_negative_artifact_size_rejected():

    data = make_artifact()
    data["file_size"] = -1

    with pytest.raises(ValidationError):

        ArtifactResponse.model_validate(data)


def test_invalid_artifact_checksum_rejected():

    data = make_artifact()
    data["checksum_sha256"] = "invalid"

    with pytest.raises(ValidationError):

        ArtifactResponse.model_validate(data)


def test_valid_connection_response():

    connection = ConnectionResponse.model_validate(
        make_connection()
    )

    assert connection.provider.value == "google"
    assert connection.status.value == "connected"


def test_connection_credentials_are_hidden():

    connection = ConnectionResponse.model_validate(
        make_connection()
    )

    response = connection.model_dump()

    assert "encrypted_access_token" not in response
    assert "encrypted_refresh_token" not in response
    assert "provider_account_id" not in response
    assert "user_id" not in response


def test_valid_user_update():

    request = UserUpdateRequest(
        full_name="Test User",
        preferred_language="te-IN",
    )

    assert request.full_name == "Test User"
    assert request.preferred_language.value == "te-IN"


def test_user_cannot_change_account_status():

    with pytest.raises(ValidationError):

        UserUpdateRequest(
            is_active=False,
        )


def test_user_cannot_change_identity():

    with pytest.raises(ValidationError):

        UserUpdateRequest(
            email="another@example.com",
        )


def test_google_subject_is_hidden():

    user = UserResponse.model_validate({
        "id": "user-1",
        "email": "user@example.com",
        "full_name": "Test User",
        "preferred_language": "en-IN",
        "is_active": True,
        "created_at": NOW,
        "updated_at": NOW,
        "google_subject": "private-google-id",
    })

    assert "google_subject" not in user.model_dump()


def test_workflow_detail_response():

    workflow = WorkflowDetailResponse(
        id="workflow-1",
        title="Interview preparation",
        original_request="Prepare interview notes",
        input_type="text",
        language="en-IN",
        status="pending",
        created_at=NOW,
        updated_at=NOW,
    )

    assert workflow.actions == []
    assert workflow.artifacts == []
    assert workflow.execution_logs == []
    assert workflow.total_actions == 0


def test_negative_workflow_count_rejected():

    with pytest.raises(ValidationError):

        WorkflowDetailResponse(
            id="workflow-1",
            title="Interview preparation",
            original_request="Prepare interview notes",
            input_type="text",
            language="en-IN",
            status="pending",
            created_at=NOW,
            updated_at=NOW,
            completed_actions=-1,
        )
