
from dataclasses import FrozenInstanceError, replace

import pytest

from backend.app.core.enums import (
    ActionType,
    ConnectionProvider,
    Language,
    RiskLevel,
)
from backend.app.core.exceptions import KaryaError
from backend.app.schemas.tool_parameters import (
    GenerateDocumentParameters,
)
from backend.app.tools.base import ToolDefinition
from backend.app.tools.registry import (
    ToolRegistry,
    build_default_registry,
    tool_registry,
)


# --------------------------------------------------
# Registry initialization
# --------------------------------------------------

def test_registry_tool_count():

    assert len(tool_registry) == 7


def test_registry_covers_all_action_types():

    registered = {
        tool.action_type
        for tool in tool_registry.list_tools()
    }

    assert registered == set(ActionType)


@pytest.mark.parametrize(
    "action_type",
    list(ActionType),
)
def test_registered_action_lookup(action_type):

    assert tool_registry.contains(action_type)

    definition = tool_registry.get(action_type)

    assert definition.action_type == action_type


def test_string_action_lookup():

    definition = tool_registry.get(
        "generate_document"
    )

    assert definition.action_type == (
        ActionType.GENERATE_DOCUMENT
    )


def test_unknown_action_rejected():

    with pytest.raises(KaryaError) as error:

        tool_registry.get("execute_shell")

    assert error.value.code == (
        "UNSUPPORTED_ACTION_TYPE"
    )


def test_unknown_action_contains_false():

    assert not tool_registry.contains(
        "execute_shell"
    )


def test_unregistered_action_rejected():

    registry = ToolRegistry([])

    with pytest.raises(KaryaError) as error:

        registry.get(ActionType.SEND_EMAIL)

    assert error.value.code == "TOOL_NOT_REGISTERED"


def test_duplicate_registration_rejected():

    definition = tool_registry.get(
        ActionType.GENERATE_DOCUMENT
    )

    with pytest.raises(ValueError):

        ToolRegistry(
            [definition, definition]
        )


def test_definition_is_frozen():

    definition = tool_registry.get(
        ActionType.SEND_EMAIL
    )

    with pytest.raises(FrozenInstanceError):

        definition.requires_approval = False


# --------------------------------------------------
# Security policies
# --------------------------------------------------

@pytest.mark.parametrize(
    "action_type,risk,approval,connection,artifact",
    [
        (
            ActionType.GENERATE_DOCUMENT,
            RiskLevel.LOW,
            False,
            False,
            True,
        ),
        (
            ActionType.PREPARE_EMAIL,
            RiskLevel.LOW,
            False,
            False,
            True,
        ),
        (
            ActionType.CREATE_GMAIL_DRAFT,
            RiskLevel.MEDIUM,
            True,
            True,
            False,
        ),
        (
            ActionType.SEND_EMAIL,
            RiskLevel.HIGH,
            True,
            True,
            False,
        ),
        (
            ActionType.CHECK_CALENDAR_AVAILABILITY,
            RiskLevel.LOW,
            False,
            True,
            False,
        ),
        (
            ActionType.CREATE_CALENDAR_EVENT,
            RiskLevel.MEDIUM,
            True,
            True,
            False,
        ),
        (
            ActionType.GENERATE_CALENDAR_FILE,
            RiskLevel.LOW,
            False,
            False,
            True,
        ),
    ],
)
def test_tool_security_policy(
    action_type,
    risk,
    approval,
    connection,
    artifact,
):

    definition = tool_registry.get(action_type)

    assert definition.risk_level == risk
    assert definition.requires_approval == approval
    assert definition.requires_connection == connection
    assert definition.produces_artifact == artifact


@pytest.mark.parametrize(
    "action_type",
    [
        ActionType.CREATE_GMAIL_DRAFT,
        ActionType.SEND_EMAIL,
        ActionType.CREATE_CALENDAR_EVENT,
    ],
)
def test_external_write_requires_approval(action_type):

    definition = tool_registry.get(action_type)

    assert definition.external_side_effect
    assert definition.requires_approval

    assert definition.connection_provider == (
        ConnectionProvider.GOOGLE
    )


def test_calendar_availability_is_read_only():

    definition = tool_registry.get(
        ActionType.CHECK_CALENDAR_AVAILABILITY
    )

    assert definition.requires_connection
    assert not definition.external_side_effect
    assert not definition.requires_approval


def test_external_write_without_approval_rejected():

    definition = tool_registry.get(
        ActionType.CREATE_GMAIL_DRAFT
    )

    with pytest.raises(ValueError):

        replace(
            definition,
            requires_approval=False,
        )


def test_external_write_without_connection_rejected():

    definition = tool_registry.get(
        ActionType.CREATE_CALENDAR_EVENT
    )

    with pytest.raises(ValueError):

        replace(
            definition,
            connection_provider=None,
        )


def test_high_risk_without_approval_rejected():

    definition = tool_registry.get(
        ActionType.GENERATE_DOCUMENT
    )

    with pytest.raises(ValueError):

        replace(
            definition,
            risk_level=RiskLevel.HIGH,
        )


# --------------------------------------------------
# Parameter validation
# --------------------------------------------------

def test_registry_document_validation():

    result = tool_registry.validate_parameters(
        "generate_document",
        {"topic": "Python"},
    )

    assert isinstance(
        result,
        GenerateDocumentParameters,
    )

    assert result.topic == "Python"


@pytest.mark.parametrize(
    "language",
    list(Language),
)
def test_registry_workflow_language(language):

    result = tool_registry.validate_parameters(
        "generate_document",
        {"topics": ["Python", "OOP"]},
        workflow_language=language,
    )

    assert result.language == language


def test_registry_explicit_document_language():

    result = tool_registry.validate_parameters(
        "generate_document",
        {
            "topic": "Python",
            "language": "hi-IN",
        },
        workflow_language=Language.TELUGU,
    )

    assert result.language == Language.HINDI


def test_registry_does_not_mutate_input():

    parameters = {
        "topics": ["Python", "OOP"]
    }

    tool_registry.validate_parameters(
        "generate_document",
        parameters,
        workflow_language=Language.TELUGU,
    )

    assert parameters == {
        "topics": ["Python", "OOP"]
    }


@pytest.mark.parametrize(
    "parameters",
    [
        {},
        {"topic": ""},
        {"topic": "Python", "approved": True},
        {"topic": "Python", "file_path": "../secret"},
        {"topic": "Python", "risk_level": "low"},
        [],
        None,
        "Python",
    ],
)
def test_registry_invalid_parameters(parameters):

    with pytest.raises(KaryaError) as error:

        tool_registry.validate_parameters(
            "generate_document",
            parameters,
        )

    assert error.value.code == (
        "INVALID_TOOL_PARAMETERS"
    )

    assert error.value.status_code == 422


def test_registry_email_body_preservation():

    result = tool_registry.validate_parameters(
        "send_email",
        {
            "recipient": "friend@example.com",
            "subject": "Interview Notes",
            "body": "Python interview notes",
        },
    )

    assert result.body == "Python interview notes"


def test_validation_error_does_not_expose_input():

    private_value = "PRIVATE_TEST_VALUE"

    with pytest.raises(KaryaError) as error:

        tool_registry.validate_parameters(
            "send_email",
            {
                "recipient": private_value,
                "subject": "Notes",
                "body": "Python",
            },
        )

    assert private_value not in str(error.value)


# --------------------------------------------------
# Implementation availability
# --------------------------------------------------

@pytest.mark.parametrize(
    "action_type",
    list(ActionType),
)
def test_initial_tools_are_not_implemented(action_type):

    registry = build_default_registry()

    definition = registry.get(action_type)

    assert not definition.implemented

    with pytest.raises(KaryaError) as error:

        registry.require_implemented(action_type)

    assert error.value.code == "TOOL_NOT_IMPLEMENTED"
    assert error.value.status_code == 501


def test_implemented_tool_can_be_resolved():

    definition = replace(
        tool_registry.get(
            ActionType.GENERATE_DOCUMENT
        ),
        implemented=True,
    )

    registry = ToolRegistry([definition])

    result = registry.require_implemented(
        ActionType.GENERATE_DOCUMENT
    )

    assert result.implemented


# --------------------------------------------------
# Tool metadata
# --------------------------------------------------

def test_registry_metadata_count():

    metadata = tool_registry.list_metadata()

    assert len(metadata) == 7


def test_registry_metadata_contains_policy():

    definition = tool_registry.get(
        ActionType.SEND_EMAIL
    )

    metadata = definition.to_metadata()

    assert metadata["action_type"] == "send_email"
    assert metadata["risk_level"] == "high"
    assert metadata["requires_approval"] is True
    assert metadata["requires_connection"] is True
    assert metadata["connection_provider"] == "google"
    assert metadata["external_side_effect"] is True


def test_registry_metadata_contains_parameter_schema():

    definition = tool_registry.get(
        ActionType.GENERATE_DOCUMENT
    )

    metadata = definition.to_metadata()

    schema = metadata["parameter_schema"]

    assert schema["type"] == "object"
    assert "topic" in schema["properties"]
    assert "language" in schema["properties"]


def test_metadata_changes_do_not_modify_policy():

    definition = tool_registry.get(
        ActionType.SEND_EMAIL
    )

    metadata = definition.to_metadata()

    metadata["requires_approval"] = False

    assert definition.requires_approval is True
