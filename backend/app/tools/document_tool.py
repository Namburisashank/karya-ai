from dataclasses import replace
from pathlib import Path

from sqlalchemy import select

from ..core.enums import ActionType, Language
from ..core.exceptions import KaryaError
from ..models import Workflow, User

from ..schemas.execution import ToolExecutionResult

from ..schemas.tool_parameters import (
    GenerateDocumentParameters,
)

from ..services.artifact_service import ArtifactService

from ..services.document_content_service import (
    document_content_service,
)

from ..services.docx_builder import docx_builder

from ..services.workflow_executor import WorkflowExecutor

from .dispatcher import ToolDispatcher
from .email_tool import PrepareEmailTool
from .gmail_tool import GmailTool
from .calendar_tool import CalendarTool
from .registry import ToolRegistry, tool_registry


class GenerateDocumentTool:

    def __init__(
        self,
        session_factory,
        artifact_root: Path,
        content_service=None,
    ):

        self.session_factory = session_factory

        self.content_service = (
            content_service
            if content_service is not None
            else document_content_service
        )

        self.artifact_service = ArtifactService(
            artifact_root=artifact_root,
        )

    def execute(self, context, parameters):

        parameters = GenerateDocumentParameters.model_validate(
            parameters.model_dump(mode="python")
        )

        with self.session_factory() as db:

            language = db.scalar(
                select(Workflow.language)
                .join(User, Workflow.user_id == User.id)
                .where(
                    Workflow.id == context.workflow_id,
                    Workflow.user_id == context.user_id,
                    Workflow.status == "running",
                    User.is_active.is_(True),
                )
            )

        if language is None:

            raise KaryaError(
                "Workflow is not available.",
                "WORKFLOW_NOT_ELIGIBLE",
                409,
            )

        parameters = GenerateDocumentParameters.model_validate(
            {
                **parameters.model_dump(mode="python"),
                "language": Language(language),
            }
        )

        generation = self.content_service.generate(parameters)

        document_bytes = docx_builder.build(
            generation.document,
        )

        artifact_id = self.artifact_service.store_document(
            self.session_factory,
            context=context,
            content=document_bytes,
            filename="Karya-document.docx",
        )

        return ToolExecutionResult(
            success=True,
            message="Document generated successfully.",
            artifact_ids=[artifact_id],
            data={
                "title": generation.document.title,
                "language": generation.document.language.value,
                "model": generation.model,
                "latency_ms": generation.latency_ms,
            },
        )


def build_document_executor(
    session_factory,
    artifact_root: Path,
    content_service=None,
):

    registry = ToolRegistry([
        replace(definition, implemented=True)
        if definition.action_type in {
            ActionType.GENERATE_DOCUMENT,
            ActionType.PREPARE_EMAIL,
            ActionType.CREATE_GMAIL_DRAFT,
            ActionType.SEND_EMAIL,
            ActionType.CHECK_CALENDAR_AVAILABILITY,
            ActionType.CREATE_CALENDAR_EVENT,
        }
        else definition
        for definition in tool_registry.list_tools()
    ])

    tool = GenerateDocumentTool(
        session_factory=session_factory,
        artifact_root=artifact_root,
        content_service=content_service,
    )

    email_tool = PrepareEmailTool(
        session_factory=session_factory,
        artifact_root=artifact_root,
    )

    gmail_tool = GmailTool(
        session_factory=session_factory,
        artifact_root=artifact_root,
    )

    calendar_tool = CalendarTool(
        session_factory=session_factory,
    )

    dispatcher = ToolDispatcher(
        registry=registry,
        handlers={
            ActionType.GENERATE_DOCUMENT: tool.execute,
            ActionType.PREPARE_EMAIL: email_tool.execute,
            ActionType.CREATE_GMAIL_DRAFT: gmail_tool.create_draft,
            ActionType.SEND_EMAIL: gmail_tool.send_email,
            ActionType.CHECK_CALENDAR_AVAILABILITY:
                calendar_tool.check_availability,
            ActionType.CREATE_CALENDAR_EVENT:
                calendar_tool.create_event,
        },
    )

    return WorkflowExecutor(
        artifact_root=artifact_root,
        dispatcher=dispatcher,
    )
