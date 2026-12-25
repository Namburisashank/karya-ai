import json

import pytest

from backend.app.agent.prompts import (
    PLANNER_OUTPUT_EXAMPLE,
    PLANNER_PROMPT_VERSION,
    build_planner_system_prompt,
    planner_output_example,
)
from backend.app.core.enums import ActionType, Language
from backend.app.schemas.planner import ExecutionPlan


def prompt(language=Language.ENGLISH):
    return build_planner_system_prompt(language)


def extract_example(language=Language.ENGLISH):
    return json.loads(
        prompt(language).split("VALID OUTPUT EXAMPLE:\n", 1)[1]
        .split("\n\nFINAL OUTPUT INSTRUCTIONS:", 1)[0]
    )


def test_prompt_version():
    assert PLANNER_PROMPT_VERSION == "1.2.0"


def test_example_validates():
    assert len(ExecutionPlan.model_validate(PLANNER_OUTPUT_EXAMPLE).actions) == 2


def test_example_top_level_fields():
    assert set(PLANNER_OUTPUT_EXAMPLE) == {
        "title", "intent", "language", "summary", "missing_information", "actions"
    }


def test_example_action_fields():
    for action in PLANNER_OUTPUT_EXAMPLE["actions"]:
        assert set(action) == {
            "sequence_number", "action_type", "title", "description",
            "parameters", "depends_on"
        }


def test_example_dependencies():
    assert PLANNER_OUTPUT_EXAMPLE["actions"][0]["depends_on"] == []
    assert PLANNER_OUTPUT_EXAMPLE["actions"][1]["depends_on"] == [1]


def test_embedded_schema():
    text = prompt().split("EXECUTION PLAN JSON SCHEMA:\n", 1)[1]
    assert json.loads(text.split("\n\nVALID OUTPUT EXAMPLE:", 1)[0]) == ExecutionPlan.model_json_schema()


def test_embedded_example():
    assert extract_example() == PLANNER_OUTPUT_EXAMPLE


def test_input_output_separation():
    text = prompt()
    assert "input-only fields." in text
    assert "Never return original_request or clarifications as output fields." in text


def test_example_copying_prohibited():
    assert "The example demonstrates structure only." in prompt()
    assert "Do not copy its topic, recipient" in prompt()


@pytest.mark.parametrize("language", list(Language))
def test_supported_language(language):
    assert "REQUESTED LANGUAGE:\n" + language.value in prompt(language)
    assert extract_example(language) == planner_output_example(language)
    assert ExecutionPlan.model_validate(extract_example(language)).language == language


def test_backend_authorization():
    assert "controlled exclusively by the backend." in prompt()
    assert "Never assign approval decisions," in prompt()


def test_no_send_instruction():
    assert "never include a send_email action." in prompt()


def test_missing_information_rules():
    text = prompt()
    assert "Never invent missing information." in text
    assert "include those actions even when another part" in text


def test_supported_action_types():
    assert all(action.value in prompt() for action in ActionType)
