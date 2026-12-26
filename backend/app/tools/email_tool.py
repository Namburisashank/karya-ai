from pathlib import Path

from sqlalchemy import select

from ..core.enums import ActionStatus, ActionType, ArtifactType
from ..core.exceptions import KaryaError
from ..models import Action, Artifact, Workflow, User
from ..schemas.execution import ToolExecutionResult
from ..schemas.tool_parameters import PrepareEmailParameters
from ..services.artifact_service import ArtifactService
from ..services.email_builder import email_builder


class PrepareEmailTool:

    def __init__(self, session_factory, artifact_root: Path):
        self.session_factory = session_factory
        self.artifact_service = ArtifactService(
            artifact_root=artifact_root,
        )

    def execute(self, context, parameters):

        parameters = PrepareEmailParameters.model_validate(
            parameters.model_dump(mode="python")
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
                    Action.status == ActionStatus.RUNNING.value,
                    Action.action_type == ActionType.PREPARE_EMAIL.value,
                    Action.attempt_count == 1,
                    Action.idempotency_key == context.idempotency_key,
                )
            )

            if action is None:
                raise KaryaError(
                    "Email action is not eligible.",
                    "ACTION_NOT_AVAILABLE",
                    409,
                )

            for artifact_id in parameters.attachment_artifact_ids:

                artifact_id = str(artifact_id)

                artifact = db.scalar(
                    select(Artifact)
                    .join(Action, Action.id == Artifact.action_id)
                    .where(
                        Artifact.id == artifact_id,
                        Artifact.artifact_type == ArtifactType.DOCUMENT.value,
                        Action.workflow_id == context.workflow_id,
                        Action.id.in_(action.depends_on),
                        Action.sequence_number < action.sequence_number,
                        Action.action_type == ActionType.GENERATE_DOCUMENT.value,
                        Action.status == ActionStatus.COMPLETED.value,
                    )
                )

                if artifact is None:
                    raise KaryaError(
                        "Document attachment is unavailable.",
                        "INVALID_ATTACHMENT_REFERENCE",
                        422,
                    )

                verified = self.artifact_service.read_verified_document(
                    db,
                    user_id=context.user_id,
                    artifact_id=artifact_id,
                )

                attachments.append(verified)

        email_bytes = email_builder.build(
            parameters,
            attachments,
        )

        artifact_id = self.artifact_service.store_email(
            self.session_factory,
            context=context,
            content=email_bytes,
            filename="Karya-email-draft.eml",
        )

        return ToolExecutionResult(
            success=True,
            message="Email draft prepared locally. No email was sent.",
            artifact_ids=[artifact_id],
            data={
                "recipient": parameters.recipient,
                "subject": parameters.subject,
                "attachment_count": len(attachments),
                "sent": False,
                "delivery_status": "local_draft",
            },
        )
