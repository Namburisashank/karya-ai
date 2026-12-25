
from time import perf_counter

from ..core.config import get_settings

from ..core.exceptions import (
    SarvamResponseError,
)

from ..schemas.llm import (
    LLMCompletionRequest,
    LLMCompletionResponse,
    LLMTokenUsage,
)

from .sarvam_client import (
    get_sarvam_client,
    handle_sarvam_errors,
)


class LLMService:

    def complete(
        self,
        request: LLMCompletionRequest,
    ) -> LLMCompletionResponse:

        settings = get_settings()

        client = get_sarvam_client()

        temperature = (
            request.temperature
            if request.temperature is not None
            else settings.SARVAM_TEMPERATURE
        )

        max_tokens = (
            request.max_tokens
            if request.max_tokens is not None
            else settings.SARVAM_MAX_TOKENS
        )

        messages = [
            message.model_dump()
            for message in request.messages
        ]

        completion_options = {
            "model": settings.SARVAM_LLM_MODEL,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "reasoning_effort": request.reasoning_effort,
        }

        if request.response_format == "json_object":

            completion_options["response_format"] = {
                "type": "json_object",
            }

        started_at = perf_counter()

        with handle_sarvam_errors():

            response = client.chat.completions_v2(
                **completion_options
            )

        latency_ms = int(
            (perf_counter() - started_at) * 1000
        )

        choices = getattr(
            response,
            "choices",
            None,
        )

        if not choices:

            raise SarvamResponseError(
                "The AI provider returned no choices."
            )

        choice = choices[0]

        finish_reason = getattr(
            choice,
            "finish_reason",
            None,
        )

        if finish_reason == "length":

            raise SarvamResponseError(
                "The AI response exceeded its token limit."
            )

        if finish_reason != "stop":

            raise SarvamResponseError(
                "The AI response did not finish normally."
            )

        message = getattr(
            choice,
            "message",
            None,
        )

        content = getattr(
            message,
            "content",
            None,
        )

        if not isinstance(content, str):

            raise SarvamResponseError(
                "The AI provider returned invalid content."
            )

        content = content.strip()

        if not content:

            raise SarvamResponseError(
                "The AI provider returned empty content."
            )

        usage = self._extract_usage(response)

        return LLMCompletionResponse(
            content=content,
            model=(
                getattr(response, "model", None)
                or settings.SARVAM_LLM_MODEL
            ),
            finish_reason=finish_reason,
            usage=usage,
            latency_ms=latency_ms,
        )

    @staticmethod
    def _extract_usage(
        response,
    ) -> LLMTokenUsage:

        usage = getattr(
            response,
            "usage",
            None,
        )

        if usage is None:

            return LLMTokenUsage()

        completion_details = getattr(
            usage,
            "completion_tokens_details",
            None,
        )

        return LLMTokenUsage(
            prompt_tokens=getattr(
                usage,
                "prompt_tokens",
                None,
            ),
            completion_tokens=getattr(
                usage,
                "completion_tokens",
                None,
            ),
            total_tokens=getattr(
                usage,
                "total_tokens",
                None,
            ),
            reasoning_tokens=getattr(
                completion_details,
                "reasoning_tokens",
                None,
            ),
        )


llm_service = LLMService()
