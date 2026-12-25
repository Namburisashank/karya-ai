
import pytest

from pydantic import ValidationError

from backend.app.schemas.planner import ExecutionPlan


def make_action(
    sequence_number=1,
    action_type="generate_document",
    depends_on=None,
    **extra,
):

    return {
        "sequence_number": sequence_number,
        "action_type": action_type,
        "title": "Test action",
        "description": "Execute a test action.",
        "parameters": {},
        "depends_on": (
            depends_on if depends_on is not None else []
        ),
        **extra,
    }


def make_plan(actions, missing_information=None):

    return {
        "title": "Interview preparation",
        "intent": "Prepare for an interview.",
        "language": "en-IN",
        "summary": "Execute the preparation plan.",
        "missing_information": (
            missing_information
            if missing_information is not None
            else []
        ),
        "actions": actions,
    }


def test_valid_execution_plan():

    plan = ExecutionPlan.model_validate(
        make_plan([
            make_action(1),
            make_action(
                2,
                "create_calendar_event",
                [1],
            ),
        ])
    )

    assert len(plan.actions) == 2
    assert plan.actions[1].depends_on == [1]


def test_duplicate_sequence_numbers():

    with pytest.raises(ValidationError):

        ExecutionPlan.model_validate(
            make_plan([
                make_action(1),
                make_action(1),
            ])
        )


def test_invalid_sequence_order():

    with pytest.raises(ValidationError):

        ExecutionPlan.model_validate(
            make_plan([
                make_action(1),
                make_action(3),
            ])
        )


def test_unknown_dependency():

    with pytest.raises(ValidationError):

        ExecutionPlan.model_validate(
            make_plan([
                make_action(1, depends_on=[5]),
            ])
        )


def test_self_dependency():

    with pytest.raises(ValidationError):

        ExecutionPlan.model_validate(
            make_plan([
                make_action(1, depends_on=[1]),
            ])
        )


def test_forward_dependency():

    with pytest.raises(ValidationError):

        ExecutionPlan.model_validate(
            make_plan([
                make_action(1, depends_on=[2]),
                make_action(2),
            ])
        )


def test_duplicate_dependencies():

    with pytest.raises(ValidationError):

        ExecutionPlan.model_validate(
            make_plan([
                make_action(1),
                make_action(2, depends_on=[1, 1]),
            ])
        )


def test_unsupported_action_type():

    with pytest.raises(ValidationError):

        ExecutionPlan.model_validate(
            make_plan([
                make_action(
                    1,
                    "execute_shell_command",
                ),
            ])
        )


def test_ai_cannot_override_approval():

    with pytest.raises(ValidationError):

        ExecutionPlan.model_validate(
            make_plan([
                make_action(
                    1,
                    "send_email",
                    requires_approval=False,
                ),
            ])
        )


def test_ai_cannot_fake_execution_status():

    with pytest.raises(ValidationError):

        ExecutionPlan.model_validate(
            make_plan([
                make_action(
                    1,
                    status="completed",
                ),
            ])
        )


def test_empty_plan_rejected():

    with pytest.raises(ValidationError):

        ExecutionPlan.model_validate(
            make_plan([])
        )


def test_clarification_only_plan():

    plan = ExecutionPlan.model_validate(
        make_plan(
            [],
            ["What is your interview date?"],
        )
    )

    assert len(plan.actions) == 0
    assert len(plan.missing_information) == 1


def test_action_limit():

    with pytest.raises(ValidationError):

        ExecutionPlan.model_validate(
            make_plan([
                make_action(i)
                for i in range(1, 12)
            ])
        )
