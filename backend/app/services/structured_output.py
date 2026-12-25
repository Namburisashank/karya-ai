
import json

from dataclasses import dataclass
from typing import Generic, TypeVar

from pydantic import BaseModel, ValidationError

from ..core.exceptions import SarvamResponseError

from ..schemas.llm import (
    LLMCompletionRequest,
    LLMCompletionResponse,
)

from .llm_service import LLMService, llm_service


SchemaType = TypeVar(
    "SchemaType",
    bound=BaseModel,
)


@dataclass(frozen=True)
class StructuredCompletionResult(Generic[SchemaType]):

    data: SchemaType

    completion: LLMCompletionResponse


def reject_duplicate_keys(pairs):

    result = {}

    for key, value in pairs:

        if key in result:

            raise ValueError(
                "Duplicate JSON object key."
            )

        result[key] = value

    return result


def reject_invalid_constant(value):

    raise ValueError(
        "Invalid JSON numeric constant."
    )


class StructuredOutputService:

    MAX_RESPONSE_LENGTH = 100000

    def __init__(
        self,
        service: LLMService | None = None,
    ):

        self.service = (
            service
            if service is not None
            else llm_service
        )

    def parse(
        self,
        content: str,
        schema: type[SchemaType],
    ) -> SchemaType:

        if len(content) > self.MAX_RESPONSE_LENGTH:

            raise SarvamResponseError(
                "The structured AI response is too large."
            )

        try:

            payload = json.loads(
                content,
                object_pairs_hook=reject_duplicate_keys,
                parse_constant=reject_invalid_constant,
            )

        except (
            ValueError,
            RecursionError,
        ):

            raise SarvamResponseError(
                "The AI provider returned invalid JSON."
            ) from None

        if not isinstance(payload, dict):

            raise SarvamResponseError(
                "The AI response must be a JSON object."
            )

        try:

            return schema.model_validate(payload)

        except ValidationError:

            raise SarvamResponseError(
                "The AI response failed schema validation."
            ) from None

    def generate(
        self,
        request: LLMCompletionRequest,
        schema: type[SchemaType],
    ) -> StructuredCompletionResult[SchemaType]:

        structured_request = request.model_copy(
            update={
                "response_format": "json_object",
            }
        )

        completion = self.service.complete(
            structured_request
        )

        validated_data = self.parse(
            completion.content,
            schema,
        )

        return StructuredCompletionResult(
            data=validated_data,
            completion=completion,
        )


structured_output_service = StructuredOutputService()
