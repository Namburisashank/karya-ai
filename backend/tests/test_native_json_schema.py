import pytest
from pydantic import ValidationError

from backend.app.schemas.llm import (
    LLMCompletionRequest, LLMMessage, LLMJsonSchema,
)
from backend.app.schemas.planner import ExecutionPlan
from backend.app.services.llm_service import LLMService
from backend.app.services.structured_output import StructuredOutputService


@pytest.fixture
def messages():
    return [LLMMessage(role="user", content="Prepare Python notes.")]


@pytest.fixture
def config():
    return StructuredOutputService.build_schema_config(ExecutionPlan)


def test_native_schema_payload(messages, config):
    request = LLMCompletionRequest(messages=messages,
        response_format="json_schema", json_schema_config=config)
    assert LLMService._build_response_format(request) == {
        "type": "json_schema",
        "json_schema": {
            "name": config.name,
            "description": config.description,
            "schema": ExecutionPlan.model_json_schema(),
            "strict": True,
        },
    }


def test_missing_schema_config_rejected(messages):
    with pytest.raises(ValidationError):
        LLMCompletionRequest(messages=messages, response_format="json_schema")


@pytest.mark.parametrize("mode", ["text", "json_object"])
def test_unexpected_schema_config_rejected(messages, config, mode):
    with pytest.raises(ValidationError):
        LLMCompletionRequest(messages=messages, response_format=mode,
                             json_schema_config=config)


@pytest.mark.parametrize("name", ["", "invalid name", "a/b", "a" * 65])
def test_invalid_schema_name_rejected(name):
    with pytest.raises(ValidationError):
        LLMJsonSchema(name=name, schema_definition={"type": "object"})


def test_empty_schema_rejected():
    with pytest.raises(ValidationError):
        LLMJsonSchema(name="valid_name", schema_definition={})


def test_text_format_unchanged(messages):
    assert LLMService._build_response_format(LLMCompletionRequest(messages=messages)) is None


def test_json_object_format_unchanged(messages):
    request = LLMCompletionRequest(messages=messages, response_format="json_object")
    assert LLMService._build_response_format(request) == {"type": "json_object"}


def test_schema_description_optional(messages):
    config = LLMJsonSchema(name="example", schema_definition={"type": "object"})
    request = LLMCompletionRequest(messages=messages, response_format="json_schema",
                                   json_schema_config=config)
    assert "description" not in LLMService._build_response_format(request)["json_schema"]
