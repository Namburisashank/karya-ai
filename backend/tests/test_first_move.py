
from dataclasses import replace
from uuid import uuid4

import pytest

from backend.app.agent.first_move import FirstMoveEngine
from backend.app.core.enums import (
    ActionStatus,
    ActionType,
    Language,
    RiskLevel,
    WorkflowStatus,
)
from backend.app.models.action import Action
from backend.app.models.workflow import Workflow
from backend.app.schemas.first_move import (
    FirstMoveReason,
    FirstMoveSkipReason,
)
from backend.app.tools.registry import (
    ToolRegistry,
    tool_registry,
)


@pytest.fixture
def workflow():

    return Workflow(
        id=str(uuid4()),
        user_id=str(uuid4()),
        title="Python Preparation",
        original_request="Prepare Python notes",
        language=Language.ENGLISH.value,
        status=WorkflowStatus.READY.value,
        missing_information=[],
    )


@pytest.fixture
def engine():

    definitions = [
        replace(
            definition,
            implemented=True,
        )
        for definition in tool_registry.list_tools()
    ]

    return FirstMoveEngine(
        ToolRegistry(definitions)
    )


def make_action(
    workflow,
    sequence_number=1,
    action_type=ActionType.GENERATE_DOCUMENT,
    **overrides,
):

    definition = tool_registry.get(action_type)

    values = {
        "id": str(uuid4()),
        "workflow_id": workflow.id,
        "sequence_number": sequence_number,
        "action_type": action_type.value,
        "title": definition.name,
        "description": definition.description,
        "status": ActionStatus.PENDING.value,
        "risk_level": definition.risk_level.value,
        "requires_approval": definition.requires_approval,
        "parameters": {"topic": "Python"},
        "depends_on": [],
        "is_first_move": False,
        "attempt_count": 0,
        "idempotency_key": uuid4().hex + uuid4().hex,
    }

    values.update(overrides)

    return Action(**values)


def test_select_safe_document(engine, workflow):

    action = make_action(workflow)

    result = engine.select(workflow, [action])

    assert result.selected
    assert result.action_id == action.id
    assert result.reason == FirstMoveReason.SELECTED
    assert result.normalized_parameters["topic"] == "Python"


def test_select_earliest_action(engine, workflow):

    first = make_action(workflow, 1)
    second = make_action(workflow, 2)

    result = engine.select(
        workflow,
        [second, first],
    )

    assert result.action_id == first.id


def test_no_actions(engine, workflow):

    result = engine.select(workflow, [])

    assert not result.selected
    assert result.reason == FirstMoveReason.NO_ACTIONS


@pytest.mark.parametrize(
    "status",
    [
        WorkflowStatus.PENDING,
        WorkflowStatus.PLANNING,
        WorkflowStatus.RUNNING,
        WorkflowStatus.COMPLETED,
        WorkflowStatus.PARTIALLY_COMPLETED,
        WorkflowStatus.FAILED,
        WorkflowStatus.CANCELLED,
    ],
)
def test_ineligible_workflow(
    engine,
    workflow,
    status,
):

    workflow.status = status.value

    result = engine.select(
        workflow,
        [make_action(workflow)],
    )

    assert not result.selected
    assert result.reason == (
        FirstMoveReason.WORKFLOW_NOT_ELIGIBLE
    )


@pytest.mark.parametrize(
    "status",
    [
        WorkflowStatus.NEEDS_INPUT,
        WorkflowStatus.AWAITING_APPROVAL,
    ],
)
def test_independent_action_during_wait(
    engine,
    workflow,
    status,
):

    workflow.status = status.value

    result = engine.select(
        workflow,
        [make_action(workflow)],
    )

    assert result.selected


@pytest.mark.parametrize(
    "action_type",
    [
        ActionType.CREATE_GMAIL_DRAFT,
        ActionType.SEND_EMAIL,
        ActionType.CREATE_CALENDAR_EVENT,
    ],
)
def test_external_write_not_selected(
    engine,
    workflow,
    action_type,
):

    action = make_action(
        workflow,
        action_type=action_type,
    )

    result = engine.select(workflow, [action])

    assert not result.selected
    assert result.skipped_actions[0].reason == (
        FirstMoveSkipReason.APPROVAL_REQUIRED
    )


def test_registry_approval_cannot_be_bypassed(
    engine,
    workflow,
):

    action = make_action(
        workflow,
        action_type=ActionType.SEND_EMAIL,
        requires_approval=False,
        risk_level=RiskLevel.LOW.value,
    )

    result = engine.select(workflow, [action])

    assert not result.selected
    assert result.skipped_actions[0].reason == (
        FirstMoveSkipReason.APPROVAL_REQUIRED
    )


def test_skip_external_select_local(
    engine,
    workflow,
):

    external = make_action(
        workflow,
        1,
        ActionType.SEND_EMAIL,
    )

    local = make_action(workflow, 2)

    result = engine.select(
        workflow,
        [external, local],
    )

    assert result.selected
    assert result.action_id == local.id
    assert len(result.skipped_actions) == 1


def test_connection_required(engine, workflow):

    action = make_action(
        workflow,
        action_type=(
            ActionType.CHECK_CALENDAR_AVAILABILITY
        ),
    )

    result = engine.select(workflow, [action])

    assert not result.selected
    assert result.skipped_actions[0].reason == (
        FirstMoveSkipReason.CONNECTION_REQUIRED
    )


def test_real_registry_blocks_unimplemented_tool(
    workflow,
):

    engine = FirstMoveEngine()

    result = engine.select(
        workflow,
        [make_action(workflow)],
    )

    assert not result.selected
    assert result.skipped_actions[0].reason == (
        FirstMoveSkipReason.TOOL_NOT_IMPLEMENTED
    )


def test_empty_registry_is_not_replaced(workflow):

    engine = FirstMoveEngine(ToolRegistry([]))

    result = engine.select(
        workflow,
        [make_action(workflow)],
    )

    assert not result.selected
    assert result.skipped_actions[0].reason == (
        FirstMoveSkipReason.UNSUPPORTED_TOOL
    )


def test_invalid_parameters(engine, workflow):

    action = make_action(
        workflow,
        parameters={"topic": ""},
    )

    result = engine.select(workflow, [action])

    assert not result.selected
    assert result.skipped_actions[0].reason == (
        FirstMoveSkipReason.INVALID_PARAMETERS
    )


def test_invalid_action_then_valid_action(
    engine,
    workflow,
):

    invalid = make_action(
        workflow,
        1,
        parameters={},
    )

    valid = make_action(workflow, 2)

    result = engine.select(
        workflow,
        [invalid, valid],
    )

    assert result.action_id == valid.id


def test_unknown_dependency(engine, workflow):

    action = make_action(
        workflow,
        depends_on=[str(uuid4())],
    )

    result = engine.select(workflow, [action])

    assert not result.selected
    assert result.skipped_actions[0].reason == (
        FirstMoveSkipReason.INVALID_DEPENDENCY
    )


def test_pending_dependency(engine, workflow):

    first = make_action(
        workflow,
        1,
        requires_approval=True,
    )

    second = make_action(
        workflow,
        2,
        depends_on=[first.id],
    )

    result = engine.select(
        workflow,
        [first, second],
    )

    assert not result.selected
    assert result.skipped_actions[1].reason == (
        FirstMoveSkipReason.DEPENDENCY_NOT_COMPLETED
    )


def test_forward_dependency(engine, workflow):

    second = make_action(
        workflow,
        2,
        requires_approval=True,
    )

    first = make_action(
        workflow,
        1,
        depends_on=[second.id],
    )

    result = engine.select(
        workflow,
        [first, second],
    )

    assert not result.selected
    assert result.skipped_actions[0].reason == (
        FirstMoveSkipReason.INVALID_DEPENDENCY
    )


def test_cross_workflow_action_rejected(
    engine,
    workflow,
):

    action = make_action(
        workflow,
        workflow_id=str(uuid4()),
    )

    result = engine.select(workflow, [action])

    assert not result.selected


def test_duplicate_sequence_rejected(
    engine,
    workflow,
):

    first = make_action(workflow, 1)
    second = make_action(workflow, 1)

    result = engine.select(
        workflow,
        [first, second],
    )

    assert not result.selected


@pytest.mark.parametrize(
    "changes",
    [
        {"is_first_move": True},
        {"attempt_count": 1},
        {"status": ActionStatus.RUNNING.value},
        {"status": ActionStatus.COMPLETED.value},
        {"status": ActionStatus.FAILED.value},
    ],
)
def test_prevent_repeated_first_move(
    engine,
    workflow,
    changes,
):

    first = make_action(
        workflow,
        1,
        **changes,
    )

    second = make_action(workflow, 2)

    result = engine.select(
        workflow,
        [first, second],
    )

    assert not result.selected
    assert result.reason == (
        FirstMoveReason.FIRST_MOVE_ALREADY_STARTED
    )


@pytest.mark.parametrize(
    "language",
    list(Language),
)
def test_workflow_language(
    engine,
    workflow,
    language,
):

    workflow.language = language.value

    result = engine.select(
        workflow,
        [make_action(workflow)],
    )

    assert result.selected
    assert (
        result.normalized_parameters["language"]
        == language.value
    )


def test_selection_does_not_mutate_action(
    engine,
    workflow,
):

    action = make_action(workflow)

    result = engine.select(workflow, [action])

    assert result.selected
    assert action.status == ActionStatus.PENDING.value
    assert action.is_first_move is False
    assert action.attempt_count == 0
    assert action.parameters == {"topic": "Python"}
    assert action.result is None


def test_high_risk_action_rejected(engine, workflow):

    action = make_action(
        workflow,
        risk_level=RiskLevel.HIGH.value,
    )

    result = engine.select(workflow, [action])

    assert not result.selected
    assert result.skipped_actions[0].reason == (
        FirstMoveSkipReason.UNSAFE_RISK_LEVEL
    )


def test_rejected_action_not_selected(
    engine,
    workflow,
):

    action = make_action(
        workflow,
        status=ActionStatus.REJECTED.value,
    )

    result = engine.select(workflow, [action])

    assert not result.selected
    assert result.skipped_actions[0].reason == (
        FirstMoveSkipReason.INVALID_STATUS
    )
