"""Register a claimed document action's artifact and return only verified bytes.

No HTTP API is exposed here. Callers must use backend-authenticated identities.
Files are not visible to users until the action successfully finalizes.
"""
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.enums import ActionStatus, ActionType, ArtifactType, WorkflowStatus
from ..core.exceptions import KaryaError
from ..models import Action, Artifact, User, Workflow
from ..tools.dispatcher import ToolContext
from .artifact_storage import ArtifactStorage, StoredDocument


@dataclass(frozen=True, slots=True)
class VerifiedDocument:
    artifact_id: str
    filename: str
    mime_type: str
    file_size: int
    checksum_sha256: str
    content: bytes


def _metadata(row: Artifact) -> StoredDocument:
    return StoredDocument(
        id=row.id, filename=row.filename, storage_path=row.storage_path,
        mime_type=row.mime_type, file_size=row.file_size,
        checksum_sha256=row.checksum_sha256,
    )


class ArtifactService:
    def __init__(self, *, artifact_root: Path):
        self.storage = ArtifactStorage(artifact_root)

    def store_document(
        self, session_factory: Callable[[], Session], *,
        context: ToolContext, content: bytes, filename: str = "document.docx",
    ) -> str:
        """Register exactly one document for an already-claimed local action.

        Owns its transaction, since handlers run after the dispatcher commits
        the execution claim. The executor subsequently verifies the proof and
        persists the action result. A crash before finalization is not success.
        """
        stored = None
        with session_factory() as db:
            action = db.scalar(
                select(Action)
                .join(Workflow, Workflow.id == Action.workflow_id)
                .join(User, User.id == Workflow.user_id)
                .where(
                    Action.id == context.action_id,
                    Action.workflow_id == context.workflow_id,
                    Workflow.user_id == context.user_id,
                    User.is_active.is_(True),
                    Workflow.status == WorkflowStatus.RUNNING.value,
                    Action.status == ActionStatus.RUNNING.value,
                    Action.action_type == ActionType.GENERATE_DOCUMENT.value,
                    Action.attempt_count == 1,
                    Action.idempotency_key == context.idempotency_key,
                )
            )
            if (
                action is None or action.started_at is None
                or action.completed_at is not None or action.result is not None
                or action.rejected_at is not None
                or action.requires_approval or action.risk_level != "low"
                or action.approval_payload_hash is not None
                or action.approved_at is not None or action.approved_by_user_id is not None
                or action.external_reference_id is not None or action.error_message is not None
            ):
                raise KaryaError("Document action is not eligible for storage.",
                                 "ARTIFACT_ACTION_NOT_ELIGIBLE", 409)
            if db.scalar(select(Artifact.id).where(Artifact.action_id == action.id).limit(1)):
                raise KaryaError("Action already has a registered artifact.", "ARTIFACT_ALREADY_EXISTS", 409)

            try:
                stored = self.storage.write_document(content, filename=filename)
                # Confirm file integrity before registration.
                self.storage.read_document(stored)
                db.add(Artifact(
                    id=stored.id, action_id=action.id,
                    artifact_type=ArtifactType.DOCUMENT.value,
                    filename=stored.filename, storage_path=stored.storage_path,
                    mime_type=stored.mime_type, file_size=stored.file_size,
                    checksum_sha256=stored.checksum_sha256,
                ))
                db.commit()
            except Exception:
                try:
                    db.rollback()
                finally:
                    if stored is not None:
                        self.storage.discard_document(stored)
                raise
        return stored.id

    def read_verified_document(
        self, db: Session, *, user_id: str, artifact_id: str,
    ) -> VerifiedDocument:
        """Read only an owned, finalized artifact named in a successful result."""
        def not_found():
            return KaryaError("Artifact not found.", "ARTIFACT_NOT_FOUND", 404)
        try:
            artifact_id = str(UUID(artifact_id))
        except (ValueError, TypeError, AttributeError):
            raise not_found() from None
        result = db.execute(
            select(Artifact, Action)
            .join(Action, Artifact.action_id == Action.id)
            .join(Workflow, Action.workflow_id == Workflow.id)
            .join(User, Workflow.user_id == User.id)
            .where(
                Artifact.id == artifact_id,
                Artifact.artifact_type == ArtifactType.DOCUMENT.value,
                Action.action_type == ActionType.GENERATE_DOCUMENT.value,
                Action.status == ActionStatus.COMPLETED.value,
                Workflow.user_id == user_id, User.is_active.is_(True),
            )
        ).one_or_none()
        if result is None:
            raise not_found()
        artifact, action = result
        data = action.result
        if (
            action.completed_at is None or action.attempt_count != 1
            or not isinstance(data, dict) or data.get("success") is not True
            or not isinstance(data.get("artifact_ids"), list)
            or artifact.id not in data["artifact_ids"]
        ):
            raise not_found()
        content = self.storage.read_document(_metadata(artifact))
        return VerifiedDocument(
            artifact_id=artifact.id, filename=artifact.filename,
            mime_type=artifact.mime_type, file_size=artifact.file_size,
            checksum_sha256=artifact.checksum_sha256, content=content,
        )

    def store_email(
        self, session_factory: Callable[[], Session], *,
        context: ToolContext, content: bytes, filename: str = "draft.eml",
    ) -> str:
        """Register exactly one document for an already-claimed local action.

        Owns its transaction, since handlers run after the dispatcher commits
        the execution claim. The executor subsequently verifies the proof and
        persists the action result. A crash before finalization is not success.
        """
        stored = None
        with session_factory() as db:
            action = db.scalar(
                select(Action)
                .join(Workflow, Workflow.id == Action.workflow_id)
                .join(User, User.id == Workflow.user_id)
                .where(
                    Action.id == context.action_id,
                    Action.workflow_id == context.workflow_id,
                    Workflow.user_id == context.user_id,
                    User.is_active.is_(True),
                    Workflow.status == WorkflowStatus.RUNNING.value,
                    Action.status == ActionStatus.RUNNING.value,
                    Action.action_type == ActionType.PREPARE_EMAIL.value,
                    Action.attempt_count == 1,
                    Action.idempotency_key == context.idempotency_key,
                )
            )
            if (
                action is None or action.started_at is None
                or action.completed_at is not None or action.result is not None
                or action.rejected_at is not None
                or action.requires_approval or action.risk_level != "low"
                or action.approval_payload_hash is not None
                or action.approved_at is not None or action.approved_by_user_id is not None
                or action.external_reference_id is not None or action.error_message is not None
            ):
                raise KaryaError("Email action is not eligible for storage.",
                                 "ARTIFACT_ACTION_NOT_ELIGIBLE", 409)
            if db.scalar(select(Artifact.id).where(Artifact.action_id == action.id).limit(1)):
                raise KaryaError("Action already has a registered artifact.", "ARTIFACT_ALREADY_EXISTS", 409)

            try:
                stored = self.storage.write_email(content, filename=filename)
                # Confirm file integrity before registration.
                self.storage.read_email(stored)
                db.add(Artifact(
                    id=stored.id, action_id=action.id,
                    artifact_type=ArtifactType.EMAIL_DRAFT.value,
                    filename=stored.filename, storage_path=stored.storage_path,
                    mime_type=stored.mime_type, file_size=stored.file_size,
                    checksum_sha256=stored.checksum_sha256,
                ))
                db.commit()
            except Exception:
                try:
                    db.rollback()
                finally:
                    if stored is not None:
                        self.storage.discard_email(stored)
                raise
        return stored.id

    def read_verified_email(
        self, db: Session, *, user_id: str, artifact_id: str,
    ) -> VerifiedDocument:
        """Read only an owned, finalized artifact named in a successful result."""
        def not_found():
            return KaryaError("Artifact not found.", "ARTIFACT_NOT_FOUND", 404)
        try:
            artifact_id = str(UUID(artifact_id))
        except (ValueError, TypeError, AttributeError):
            raise not_found() from None
        result = db.execute(
            select(Artifact, Action)
            .join(Action, Artifact.action_id == Action.id)
            .join(Workflow, Action.workflow_id == Workflow.id)
            .join(User, Workflow.user_id == User.id)
            .where(
                Artifact.id == artifact_id,
                Artifact.artifact_type == ArtifactType.EMAIL_DRAFT.value,
                Action.action_type == ActionType.PREPARE_EMAIL.value,
                Action.status == ActionStatus.COMPLETED.value,
                Workflow.user_id == user_id, User.is_active.is_(True),
            )
        ).one_or_none()
        if result is None:
            raise not_found()
        artifact, action = result
        data = action.result
        if (
            action.completed_at is None or action.attempt_count != 1
            or not isinstance(data, dict) or data.get("success") is not True
            or not isinstance(data.get("artifact_ids"), list)
            or artifact.id not in data["artifact_ids"]
        ):
            raise not_found()
        content = self.storage.read_email(_metadata(artifact))
        return VerifiedDocument(
            artifact_id=artifact.id, filename=artifact.filename,
            mime_type=artifact.mime_type, file_size=artifact.file_size,
            checksum_sha256=artifact.checksum_sha256, content=content,
        )
