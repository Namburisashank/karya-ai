
import pytest

from uuid import uuid4

from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.db.base import Base

from backend.app.models import (
    User,
    Connection,
    Workflow,
    Action,
    Artifact,
    ExecutionLog,
)

from backend.app.schemas.workflow import WorkflowResponse
from backend.app.schemas.artifact import ArtifactResponse


@pytest.fixture
def db():

    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record):

        cursor = connection.cursor()

        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


def create_user(db):

    user = User(
        email="test@example.com",
        full_name="Test User",
    )

    db.add(user)
    db.flush()

    return user


def create_workflow(db, user):

    workflow = Workflow(
        user_id=user.id,
        title="Interview preparation",
        original_request="Prepare Python interview notes",
    )

    db.add(workflow)
    db.flush()

    return workflow


def create_action(db, workflow, sequence_number=1):

    action = Action(
        workflow_id=workflow.id,
        sequence_number=sequence_number,
        action_type="generate_document",
        title="Generate interview notes",
        description="Create interview preparation notes.",
        idempotency_key=uuid4().hex,
        requires_approval=False,
    )

    db.add(action)
    db.flush()

    return action


def create_artifact(db, action):

    artifact = Artifact(
        action_id=action.id,
        artifact_type="document",
        filename="interview.docx",
        storage_path="test/interview.docx",
        mime_type=(
            "application/vnd.openxmlformats-"
            "officedocument.wordprocessingml.document"
        ),
        file_size=1024,
        checksum_sha256="a" * 64,
    )

    db.add(artifact)
    db.flush()

    return artifact


def test_create_user(db):

    user = create_user(db)

    assert user.id is not None
    assert user.is_active is True
    assert user.preferred_language == "en-IN"
    assert user.created_at is not None


def test_duplicate_email_rejected(db):

    create_user(db)

    with pytest.raises(IntegrityError):

        create_user(db)

    db.rollback()


def test_create_workflow(db):

    user = create_user(db)
    workflow = create_workflow(db, user)

    assert workflow.user_id == user.id
    assert workflow.status == "pending"
    assert workflow.missing_information == []


def test_invalid_workflow_owner_rejected(db):

    workflow = Workflow(
        user_id=str(uuid4()),
        title="Invalid workflow",
        original_request="Test invalid owner",
    )

    db.add(workflow)

    with pytest.raises(IntegrityError):
        db.flush()

    db.rollback()


def test_create_action(db):

    user = create_user(db)
    workflow = create_workflow(db, user)
    action = create_action(db, workflow)

    assert action.workflow_id == workflow.id
    assert action.status == "pending"
    assert action.attempt_count == 0
    assert action.depends_on == []


def test_duplicate_action_sequence_rejected(db):

    user = create_user(db)
    workflow = create_workflow(db, user)

    create_action(db, workflow)

    with pytest.raises(IntegrityError):

        create_action(db, workflow)

    db.rollback()


def test_duplicate_idempotency_key_rejected(db):

    user = create_user(db)
    workflow = create_workflow(db, user)

    first = create_action(db, workflow, 1)
    second = create_action(db, workflow, 2)

    second.idempotency_key = first.idempotency_key

    with pytest.raises(IntegrityError):
        db.flush()

    db.rollback()


def test_invalid_action_sequence_rejected(db):

    user = create_user(db)
    workflow = create_workflow(db, user)

    with pytest.raises(IntegrityError):

        create_action(db, workflow, 0)

    db.rollback()


def test_create_artifact(db):

    user = create_user(db)
    workflow = create_workflow(db, user)
    action = create_action(db, workflow)

    artifact = create_artifact(db, action)

    assert artifact.action_id == action.id
    assert artifact.file_size == 1024


def test_negative_artifact_size_rejected(db):

    user = create_user(db)
    workflow = create_workflow(db, user)
    action = create_action(db, workflow)

    artifact = create_artifact(db, action)

    artifact.file_size = -1

    with pytest.raises(IntegrityError):
        db.flush()

    db.rollback()


def test_create_execution_log(db):

    user = create_user(db)
    workflow = create_workflow(db, user)
    action = create_action(db, workflow)

    log = ExecutionLog(
        workflow_id=workflow.id,
        action_id=action.id,
        event_type="action_started",
        message="Test action started.",
    )

    db.add(log)
    db.flush()

    assert log.id is not None
    assert log.level == "info"
    assert log.details == {}


def test_create_connection(db):

    user = create_user(db)

    connection = Connection(
        user_id=user.id,
        provider_account_id="test-google-account",
        account_email=user.email,
    )

    db.add(connection)
    db.flush()

    assert connection.provider == "google"
    assert connection.status == "disconnected"
    assert connection.scopes == []


def test_workflow_orm_serialization(db):

    user = create_user(db)
    workflow = create_workflow(db, user)

    response = WorkflowResponse.model_validate(workflow)

    assert response.id == workflow.id
    assert response.status.value == "pending"
    assert response.created_at.tzinfo is not None


def test_artifact_orm_serialization(db):

    user = create_user(db)
    workflow = create_workflow(db, user)
    action = create_action(db, workflow)

    artifact = create_artifact(db, action)

    response = ArtifactResponse.model_validate(artifact)

    assert response.filename == artifact.filename
    assert "storage_path" not in response.model_dump()


def test_user_delete_cascades(db):

    user = create_user(db)
    workflow = create_workflow(db, user)
    action = create_action(db, workflow)

    create_artifact(db, action)

    log = ExecutionLog(
        workflow_id=workflow.id,
        action_id=action.id,
        event_type="test_event",
        message="Test execution log.",
    )

    connection = Connection(
        user_id=user.id,
        provider_account_id="test-account",
        account_email=user.email,
    )

    db.add_all([log, connection])
    db.commit()

    db.delete(user)
    db.commit()

    for model in (
        User,
        Connection,
        Workflow,
        Action,
        Artifact,
        ExecutionLog,
    ):

        records = db.scalars(select(model)).all()

        assert records == []
