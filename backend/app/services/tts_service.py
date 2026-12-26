import base64
import binascii

from dataclasses import dataclass
from time import perf_counter

from ..core.config import get_settings
from ..core.exceptions import SarvamResponseError
from ..schemas.voice import SynthesisRequest
from .sarvam_client import (
    get_sarvam_client,
    handle_sarvam_errors,
)


MAX_TTS_AUDIO_BYTES = 10 * 1024 * 1024

SPEAKERS = {
    "en-IN": "simran_en_customer",
    "te-IN": "kavitha_te_conversation",
    "hi-IN": "simran_hi_assistant",
}


@dataclass(frozen=True, slots=True)
class SynthesisResult:

    audio: bytes
    language_code: str
    model: str
    speaker: str
    latency_ms: int


class TextToSpeechService:

    def __init__(self, client=None):
        self.client = client

    def synthesize(
        self,
        request: SynthesisRequest,
    ) -> SynthesisResult:

        request = SynthesisRequest.model_validate(
            request.model_dump()
        )

        settings = get_settings()

        client = (
            self.client
            if self.client is not None
            else get_sarvam_client()
        )

        language = request.language.value
        speaker = SPEAKERS[language]

        started = perf_counter()

        with handle_sarvam_errors():

            response = client.text_to_speech.convert(
                text=request.text,
                language_code=language,
                speaker=speaker,
                model=settings.SARVAM_TTS_MODEL,
                output_audio_codec="wav",
            )

        audios = getattr(response, "audios", None)

        if (
            not isinstance(audios, list)
            or len(audios) != 1
            or not isinstance(audios[0], str)
            or not audios[0]
        ):
            raise SarvamResponseError(
                "No valid speech audio was returned."
            )

        encoded = audios[0]

        max_encoded_size = (
            (MAX_TTS_AUDIO_BYTES + 2) // 3
        ) * 4

        if len(encoded) > max_encoded_size:
            raise SarvamResponseError(
                "Generated speech exceeds the size limit."
            )

        try:

            audio = base64.b64decode(
                encoded,
                validate=True,
            )

        except (ValueError, binascii.Error):

            raise SarvamResponseError(
                "Invalid encoded speech audio."
            ) from None

        if (
            len(audio) < 44
            or len(audio) > MAX_TTS_AUDIO_BYTES
            or audio[:4] != b"RIFF"
            or audio[8:12] != b"WAVE"
        ):
            raise SarvamResponseError(
                "Invalid WAV audio was returned."
            )

        return SynthesisResult(
            audio=audio,
            language_code=language,
            model=settings.SARVAM_TTS_MODEL,
            speaker=speaker,
            latency_ms=int(
                (perf_counter() - started) * 1000
            ),
        )


tts_service = TextToSpeechService()
