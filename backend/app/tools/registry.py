
from collections.abc import Iterable
from types import MappingProxyType
from typing import Any

from pydantic import BaseModel, ValidationError

from ..core.enums import (
    ActionType,
    ConnectionProvider,
    Language,
    RiskLevel,
)
from ..core.exceptions import KaryaError
from ..schemas.tool_parameters import (
    CheckCalendarAvailabilityParameters,
    CreateCalendarEventParameters,
    CreateGmailDraftParameters,
    GenerateCalendarFileParameters,
    GenerateDocumentParameters,
    PrepareEmailParameters,
    SendEmailParameters,
)
from .base import ToolDefinition


class ToolRegistry:

    def __init__(
        self,
        definitions: Iterable[ToolDefinition],
    ):

        registered_tools = {}

        for definition in definitions:

            if definition.action_type in registered_tools:
                raise ValueError(
                    "Duplicate tool registration: "
                    f"{definition.action_type.value}"
                )

            registered_tools[
                definition.action_type
            ] = definition

        self._tools = MappingProxyType(
            registered_tools
        )

    def get(
        self,
        action_type: ActionType | str,
    ) -> ToolDefinition:

        try:
            normalized_type = ActionType(action_type)

        except (ValueError, TypeError):

            raise KaryaError(
                message="Unsupported action type.",
                code="UNSUPPORTED_ACTION_TYPE",
                status_code=422,
            ) from None

        definition = self._tools.get(
            normalized_type
        )

        if definition is None:

            raise KaryaError(
                message="Requested tool is not registered.",
                code="TOOL_NOT_REGISTERED",
                status_code=422,
            )

        return definition

    def contains(
        self,
        action_type: ActionType | str,
    ) -> bool:

        try:
            normalized_type = ActionType(action_type)

        except (ValueError, TypeError):
            return False

        return normalized_type in self._tools

    def list_tools(
        self,
    ) -> tuple[ToolDefinition, ...]:

        return tuple(
            self._tools.values()
        )

    def list_metadata(
        self,
    ) -> list[dict[str, Any]]:

        return [
            definition.to_metadata()
            for definition in self.list_tools()
        ]

    def validate_parameters(
        self,
        action_type: ActionType | str,
        parameters: dict[str, Any],
        *,
        workflow_language: Language | None = None,
    ) -> BaseModel:

        definition = self.get(action_type)

        if not isinstance(parameters, dict):

            raise KaryaError(
                message="Tool parameters must be an object.",
                code="INVALID_TOOL_PARAMETERS",
                status_code=422,
            )

        normalized = dict(parameters)

        if (
            definition.action_type
            == ActionType.GENERATE_DOCUMENT
            and workflow_language is not None
        ):

            normalized.setdefault(
                "language",
                workflow_language.value,
            )

        try:

            return definition.validate_parameters(
                normalized
            )

        except ValidationError:

            raise KaryaError(
                message=(
                    "Tool parameters failed validation."
                ),
                code="INVALID_TOOL_PARAMETERS",
                status_code=422,
            ) from None

    def require_implemented(
        self,
        action_type: ActionType | str,
    ) -> ToolDefinition:

        definition = self.get(action_type)

        if not definition.implemented:

            raise KaryaError(
                message=(
                    "The requested tool is not "
                    "implemented yet."
                ),
                code="TOOL_NOT_IMPLEMENTED",
                status_code=501,
            )

        return definition

    def __len__(self) -> int:

        return len(self._tools)


def build_default_registry() -> ToolRegistry:

    definitions = [

        ToolDefinition(
            action_type=ActionType.GENERATE_DOCUMENT,
            name="Generate Document",
            description=(
                "Generate a downloadable document "
                "from a topic and requested sections."
            ),
            parameter_schema=GenerateDocumentParameters,
            risk_level=RiskLevel.LOW,
            requires_approval=False,
            produces_artifact=True,
        ),

        ToolDefinition(
            action_type=ActionType.PREPARE_EMAIL,
            name="Prepare Email",
            description=(
                "Prepare a local email draft "
                "without sending it."
            ),
            parameter_schema=PrepareEmailParameters,
            risk_level=RiskLevel.LOW,
            requires_approval=False,
            produces_artifact=True,
        ),

        ToolDefinition(
            action_type=ActionType.CREATE_GMAIL_DRAFT,
            name="Create Gmail Draft",
            description=(
                "Create a draft in the user's "
                "connected Gmail account."
            ),
            parameter_schema=CreateGmailDraftParameters,
            risk_level=RiskLevel.MEDIUM,
            requires_approval=True,
            connection_provider=ConnectionProvider.GOOGLE,
            external_side_effect=True,
        ),

        ToolDefinition(
            action_type=ActionType.SEND_EMAIL,
            name="Send Email",
            description=(
                "Send an email using the user's "
                "connected Gmail account."
            ),
            parameter_schema=SendEmailParameters,
            risk_level=RiskLevel.HIGH,
            requires_approval=True,
            connection_provider=ConnectionProvider.GOOGLE,
            external_side_effect=True,
        ),

        ToolDefinition(
            action_type=ActionType.CHECK_CALENDAR_AVAILABILITY,
            name="Check Calendar Availability",
            description=(
                "Read availability from the user's "
                "connected Google Calendar."
            ),
            parameter_schema=(
                CheckCalendarAvailabilityParameters
            ),
            risk_level=RiskLevel.LOW,
            requires_approval=False,
            connection_provider=ConnectionProvider.GOOGLE,
        ),

        ToolDefinition(
            action_type=ActionType.CREATE_CALENDAR_EVENT,
            name="Create Calendar Event",
            description=(
                "Create an event in the user's "
                "connected Google Calendar."
            ),
            parameter_schema=CreateCalendarEventParameters,
            risk_level=RiskLevel.MEDIUM,
            requires_approval=True,
            connection_provider=ConnectionProvider.GOOGLE,
            external_side_effect=True,
        ),

        ToolDefinition(
            action_type=ActionType.GENERATE_CALENDAR_FILE,
            name="Generate Calendar File",
            description=(
                "Generate a downloadable calendar file "
                "without modifying an external calendar."
            ),
            parameter_schema=GenerateCalendarFileParameters,
            risk_level=RiskLevel.LOW,
            requires_approval=False,
            produces_artifact=True,
        ),

    ]

    registry = ToolRegistry(definitions)

    registered_types = {
        definition.action_type
        for definition in registry.list_tools()
    }

    if registered_types != set(ActionType):

        raise RuntimeError(
            "Default registry does not cover "
            "all supported action types."
        )

    return registry


tool_registry = build_default_registry()
