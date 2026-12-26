from pathlib import Path
from ..services.google_lock import serialized_google_operation

from sqlalchemy import select

from ..agent.execution_policy import hashes_match
from ..core.enums import ActionType
from ..core.exceptions import KaryaError
from ..models import Action, Workflow, User
from ..schemas.execution import ToolExecutionResult
from ..schemas.tool_parameters import PrepareEmailParameters
from ..services.artifact_service import ArtifactService
from ..services.execution_context import load_snapshot
from .registry import tool_registry
from ..services.email_builder import email_builder
from ..services.gmail_service import gmail_service
from ..services.google_connection import google_connection_service
from ..services.google_credentials import google_credentials_service


class GmailTool:

    def __init__(
        self,
        session_factory,
        artifact_root: Path,
        service=None,
        credentials_service=None,
    ):

        self.session_factory = session_factory

        self.artifact_service = ArtifactService(
            artifact_root=artifact_root,
        )

        self.service = (
            service if service is not None else gmail_service
        )

        self.credentials_service = (
            credentials_service
            if credentials_service is not None
            else google_credentials_service
        )

    def create_draft(self, context, parameters):

        return self._execute(
            context,
            parameters,
            ActionType.CREATE_GMAIL_DRAFT,
        )

    def send_email(self, context, parameters):

        return self._execute(
            context,
            parameters,
            ActionType.SEND_EMAIL,
        )

    @serialized_google_operation
    def _execute(self, context, parameters, action_type):

        parameters = PrepareEmailParameters.model_validate(
            parameters.model_dump(mode="python")
        )

        if (
            not context.connection_id
            or not context.connection_email
            or not context.approval_digest
        ):
            raise KaryaError(
                "Google approval is unavailable.",
                "APPROVAL_REQUIRED",
                409,
            )

        attachments = []

        with self.session_factory() as db:

            action = db.scalar(
                select(Action)
                .join(Workflow, Workflow.id == Action.workflow_id)
                .join(User, User.id == Workflow.user_id)
                .where(
                    Action.id == context.action_id,
                    Action.workflow_id == context.workflow_id,
                    Workflow.user_id == context.user_id,
                    User.is_active.is_(True),
                    Workflow.status == "running",
                    Action.status == "running",
                    Action.action_type == action_type.value,
                    Action.attempt_count == 1,
                    Action.idempotency_key == context.idempotency_key,
                    Action.approved_by_user_id == context.user_id,
                    Action.approved_at.is_not(None),
                    Action.requires_approval.is_(True),
                    Action.completed_at.is_(None),
                )
            )

            if (
                action is None
                or action.result is not None
                or action.external_reference_id is not None
                or action.rejected_at is not None
                or action.started_at is None
                or not hashes_match(
                    action.approval_payload_hash,
                    context.approval_digest,
                )
            ):
                raise KaryaError(
                    "Gmail action is not approved.",
                    "APPROVAL_REQUIRED",
                    409,
                )

            snapshot = load_snapshot(
                db,
                user_id=context.user_id,
                workflow_id=context.workflow_id,
                action_id=context.action_id,
                registry=tool_registry,
                verify_claimed=True,
            )

            if (
                not hashes_match(
                    snapshot.digest,
                    context.approval_digest,
                )
                or snapshot.parameters.model_dump(mode="json")
                != parameters.model_dump(mode="json")
                or snapshot.attachment_details
                != context.attachment_manifest
                or snapshot.connection_id != context.connection_id
                or snapshot.connection_email != context.connection_email
            ):
                raise KaryaError(
                    "Approved execution inputs changed.",
                    "APPROVAL_PAYLOAD_MISMATCH",
                    409,
                )

            connection = (
                google_connection_service.get_connected_account(
                    db,
                    user_id=context.user_id,
                )
            )

            if (
                connection.id != context.connection_id
                or connection.account_email != context.connection_email
            ):
                raise KaryaError(
                    "The approved Google account changed.",
                    "GOOGLE_ACCOUNT_CHANGED",
                    409,
                )

            manifest = {
                item["id"]: item
                for item in context.attachment_manifest
            }

            expected_ids = {
                str(item)
                for item in parameters.attachment_artifact_ids
            }

            if set(manifest) != expected_ids:
                raise KaryaError(
                    "Approved attachments changed.",
                    "INVALID_ATTACHMENT_REFERENCE",
                    409,
                )

            for artifact_id in parameters.attachment_artifact_ids:

                artifact_id = str(artifact_id)
                approved = manifest[artifact_id]

                if approved["action_id"] not in action.depends_on:
                    raise KaryaError(
                        "Attachment dependency is invalid.",
                        "INVALID_ATTACHMENT_REFERENCE",
                        409,
                    )

                verified = (
                    self.artifact_service.read_verified_document(
                        db,
                        user_id=context.user_id,
                        artifact_id=artifact_id,
                    )
                )

                if (
                    verified.checksum_sha256
                    != approved["checksum_sha256"]
                    or verified.file_size != approved["file_size"]
                    or verified.filename != approved["filename"]
                    or verified.mime_type != approved["mime_type"]
                ):
                    raise KaryaError(
                        "Approved attachment content changed.",
                        "ATTACHMENT_VERIFICATION_FAILED",
                        409,
                    )

                attachments.append(verified)

            email_bytes = email_builder.build(
                parameters,
                attachments,
            )

            access_token = (
                self.credentials_service.get_access_token(
                    db,
                    user_id=context.user_id,
                    expected_connection_id=context.connection_id,
                )
            )

            db.commit()

        if action_type == ActionType.CREATE_GMAIL_DRAFT:

            result = self.service.create_draft(
                access_token=access_token,
                content=email_bytes,
            )

            reference = result["draft_id"]

            message = (
                "Gmail draft created successfully. "
                "No email was sent."
            )

        else:

            result = self.service.send_email(
                access_token=access_token,
                content=email_bytes,
            )

            reference = result["message_id"]

            message = "Email accepted by Gmail."

        return ToolExecutionResult(
            success=True,
            message=message,
            external_reference_id=reference,
            data={
                **result,
                "recipient": parameters.recipient,
                "subject": parameters.subject,
                "attachment_count": len(attachments),
                "connection_id": context.connection_id,
                "account_email": context.connection_email,
            },
        )
