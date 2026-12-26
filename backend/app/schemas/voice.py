from typing import Literal

from pydantic import Field

from .common import ResponseSchema


VoiceLanguage = Literal[
    "unknown", "en-IN", "te-IN", "hi-IN"
]


class TranscriptionResponse(ResponseSchema):

    transcript: str = Field(
        min_length=1,
        max_length=10000,
    )

    language_code: str
    model: str
    latency_ms: int = Field(ge=0)


from .common import RequestSchema
from ..core.enums import Language


class SynthesisRequest(RequestSchema):

    text: str = Field(
        min_length=1,
        max_length=1000,
    )

    language: Language = Language.ENGLISH
