
from typing import Literal

from pydantic import Field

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
    ] = "text"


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
