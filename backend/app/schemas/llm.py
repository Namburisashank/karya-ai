
from typing import Any, Literal

from pydantic import Field, model_validator

from .common import RequestSchema, ResponseSchema


class LLMMessage(RequestSchema):

    role: Literal[
        "system",
        "user",
        "assistant",
    ]

    content: str = Field(
        min_length=1,
        max_length=30000,
    )


class LLMJsonSchema(RequestSchema):

    name: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-zA-Z0-9_-]+$",
    )

    description: str | None = Field(
        default=None,
        max_length=1000,
    )

    schema_definition: dict[str, Any] = Field(
        min_length=1,
    )

    strict: bool = True


class LLMCompletionRequest(RequestSchema):

    messages: list[LLMMessage] = Field(
        min_length=1,
        max_length=30,
    )

    temperature: float | None = Field(
        default=None,
        ge=0,
        le=1,
    )

    max_tokens: int | None = Field(
        default=None,
        ge=1,
        le=8192,
    )

    reasoning_effort: Literal[
        "none",
        "low",
        "medium",
        "high",
    ] = "low"

    response_format: Literal[
        "text",
        "json_object",
        "json_schema",
    ] = "text"

    json_schema_config: LLMJsonSchema | None = None

    @model_validator(mode="after")
    def validate_response_format(self):

        if self.response_format == "json_schema":

            if self.json_schema_config is None:

                raise ValueError(
                    "JSON schema configuration is required "
                    "for json_schema response format."
                )

        elif self.json_schema_config is not None:

            raise ValueError(
                "JSON schema configuration is only allowed "
                "with json_schema response format."
            )

        return self


class LLMTokenUsage(ResponseSchema):

    prompt_tokens: int | None = Field(
        default=None,
        ge=0,
    )

    completion_tokens: int | None = Field(
        default=None,
        ge=0,
    )

    total_tokens: int | None = Field(
        default=None,
        ge=0,
    )

    reasoning_tokens: int | None = Field(
        default=None,
        ge=0,
    )


class LLMCompletionResponse(ResponseSchema):

    content: str = Field(min_length=1)

    model: str

    finish_reason: str

    usage: LLMTokenUsage = Field(
        default_factory=LLMTokenUsage,
    )

    latency_ms: int = Field(ge=0)
