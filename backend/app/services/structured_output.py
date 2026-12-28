
import json
import logging
import re

from dataclasses import dataclass
from typing import Generic, TypeVar

from pydantic import BaseModel, ValidationError

from ..core.exceptions import SarvamResponseError

from ..schemas.llm import (
    LLMCompletionRequest,
    LLMCompletionResponse,
    LLMJsonSchema,
)

from .llm_service import (
    LLMService,
    llm_service,
)


logger = logging.getLogger(__name__)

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
        diagnostics: bool = False,
    ):

        self.service = (
            service
            if service is not None
            else llm_service
        )

        self.diagnostics = diagnostics

    @staticmethod
    def build_schema_config(
        schema: type[SchemaType],
    ) -> LLMJsonSchema:

        schema_name = re.sub(
            r"(?<!^)(?=[A-Z])",
            "_",
            schema.__name__,
        ).lower()

        schema_name = re.sub(
            r"[^a-zA-Z0-9_-]",
            "_",
            schema_name,
        )

        schema_name = (
            f"karya_{schema_name}"
        )[:64]

        return LLMJsonSchema(
            name=schema_name,
            description=(
                "A structured response for Karya AI "
                f"following the {schema.__name__} schema."
            ),
            schema_definition=schema.model_json_schema(),
            strict=True,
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

        except (ValueError, RecursionError):

            raise SarvamResponseError(
                "The AI provider returned invalid JSON."
            ) from None

        if not isinstance(payload, dict):

            raise SarvamResponseError(
                "The AI response must be a JSON object."
            )

        try:

            return schema.model_validate(payload)

        except ValidationError as error:

            if self.diagnostics:

                errors = error.errors(
                    include_input=False,
                    include_context=False,
                    include_url=False,
                )

                for item in errors:

                    location = ".".join(
                        str(part)
                        for part in item["loc"]
                    )

                    logger.warning(
                        "Schema validation failed: "
                        "schema=%s field=%r error_type=%s",
                        schema.__name__,
                        location or "root",
                        item["type"],
                    )

            raise SarvamResponseError(
                "The AI response failed schema validation."
            ) from None

    def generate(
        self,
        request: LLMCompletionRequest,
        schema: type[SchemaType],
    ) -> StructuredCompletionResult[SchemaType]:

        schema_config = self.build_schema_config(
            schema
        )

        request_data = request.model_dump()

        request_data.update(
            {
                "response_format": "json_schema",
                "json_schema_config": (
                    schema_config.model_dump()
                ),
            }
        )

        structured_request = (
            LLMCompletionRequest.model_validate(
                request_data
            )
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


structured_output_service = StructuredOutputService(diagnostics=True)
