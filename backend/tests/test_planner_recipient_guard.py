import json
from types import SimpleNamespace

import pytest

from backend.app.agent.context import ClarificationExchange, PlanningContext
from backend.app.agent.prompts import planner_output_example
from backend.app.agent.recipient_guard import guard_email_recipients, find_email_addresses
from backend.app.core.enums import ActionType, Language
from backend.app.schemas.agent import AgentPlanningRequest
from backend.app.schemas.planner import ExecutionPlan
from backend.scripts.verify_agent_planner import SCENARIOS, validate_result


def make_plan(parameters=None, action_type="prepare_email", language=Language.ENGLISH):
    payload = planner_output_example(language)
    payload["actions"][1]["action_type"] = action_type
    payload["actions"][1]["parameters"] = (
        {"recipient": "friend@example.com"} if parameters is None else parameters
    )
    return ExecutionPlan.model_validate(payload)


def make_request(text="Prepare notes and email them to my friend.", **kwargs):
    return AgentPlanningRequest(request=text, **kwargs)


def test_invented_recipient_preserves_document():
    plan = guard_email_recipients(make_plan(), make_request())
    assert [a.action_type for a in plan.actions] == [ActionType.GENERATE_DOCUMENT]
    assert plan.missing_information


def test_explicit_recipient_is_preserved():
    plan = make_plan()
    assert guard_email_recipients(
        plan, make_request("Prepare notes for friend@example.com.")
    ) == plan


def test_clarification_answer_is_valid_source():
    plan = make_plan()
    request = make_request(context=PlanningContext(clarifications=[
        ClarificationExchange(question="Which address?", answer="friend@example.com")
    ]))
    assert guard_email_recipients(plan, request) == plan


def test_clarification_question_is_not_source():
    plan = guard_email_recipients(make_plan(), make_request(
        context=PlanningContext(clarifications=[
            ClarificationExchange(question="Is it friend@example.com?", answer="I am not sure.")
        ])
    ))
    assert len(plan.actions) == 1
    assert plan.missing_information


def test_ungrounded_cc_is_rejected():
    plan = make_plan({"to": "friend@example.com", "cc": ["other@example.com"]})
    guarded = guard_email_recipients(plan, make_request("Email friend@example.com."))
    assert len(guarded.actions) == 1


def test_ungrounded_email_in_other_parameter_is_rejected():
    plan = make_plan({"delivery": {"address": "invented@example.com"}})
    assert len(guard_email_recipients(plan, make_request()).actions) == 1


@pytest.mark.parametrize("action_type", ["send_email", "create_gmail_draft"])
def test_external_email_needs_recipient(action_type):
    plan = make_plan({}, action_type=action_type)
    guarded = guard_email_recipients(plan, make_request())
    assert len(guarded.actions) == 1
    assert guarded.missing_information


def test_unaddressed_local_draft_allowed():
    plan = make_plan({"subject": "Study notes"})
    assert guard_email_recipients(plan, make_request("Prepare an email draft.")) == plan


def test_removed_dependencies_and_renumbering():
    data = make_plan().model_dump(mode="json")
    data["actions"] += [
        {**data["actions"][0], "sequence_number": 3, "depends_on": [2]},
        {**data["actions"][0], "sequence_number": 4, "depends_on": [1]},
        {**data["actions"][0], "sequence_number": 5, "depends_on": [4]},
    ]
    guarded = guard_email_recipients(ExecutionPlan.model_validate(data), make_request())
    assert [a.sequence_number for a in guarded.actions] == [1, 2, 3]
    assert [a.depends_on for a in guarded.actions] == [[], [1], [2]]


def test_entire_email_only_plan_becomes_clarification():
    data = make_plan(action_type="send_email").model_dump(mode="json")
    data["actions"] = [{**data["actions"][1], "sequence_number": 1, "depends_on": []}]
    guarded = guard_email_recipients(ExecutionPlan.model_validate(data), make_request())
    assert guarded.actions == []
    assert guarded.missing_information


@pytest.mark.parametrize("language,low,high", [
    (Language.TELUGU, 0x0C00, 0x0C7F),
    (Language.HINDI, 0x0900, 0x097F),
])
def test_localized_prompt_example(language, low, high):
    plan = ExecutionPlan.model_validate(planner_output_example(language))
    assert plan.language == language
    fields = [plan.title, plan.intent, plan.summary]
    fields += [a.title for a in plan.actions] + [a.description for a in plan.actions]
    assert all(any(low <= ord(c) <= high and c.isalpha() for c in field) for field in fields)
    assert not find_email_addresses(json.dumps(plan.model_dump(mode="json")))


def test_verifier_detects_invented_address():
    plan = make_plan({"recipient": "unknown@example.com"})
    result = SimpleNamespace(plan=plan, requires_clarification=False, has_actionable_work=True)
    checks = validate_result(result, SCENARIOS["english"])
    assert not checks["no_invented_email_addresses"]
    assert not checks["explicit_recipient_preserved"]


def test_verifier_detects_english_content_for_telugu():
    data = make_plan({}).model_dump(mode="json")
    data["language"] = Language.TELUGU.value
    data["actions"] = data["actions"][:1]
    result = SimpleNamespace(plan=ExecutionPlan.model_validate(data),
                             requires_clarification=False, has_actionable_work=True)
    assert not validate_result(result, SCENARIOS["telugu"])["native_script_present"]
