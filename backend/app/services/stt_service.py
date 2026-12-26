from time import perf_counter

from ..core.config import get_settings
from ..core.exceptions import (
    KaryaError,
    SarvamResponseError,
)
from ..schemas.voice import (
    VoiceLanguage,
    TranscriptionResponse,
)
from .sarvam_client import (
    get_sarvam_client,
    handle_sarvam_errors,
)


MAX_AUDIO_BYTES = 10 * 1024 * 1024

SUPPORTED_AUDIO = {
    "audio/wav": ("wav", "recording.wav"),
    "audio/x-wav": ("wav", "recording.wav"),
    "audio/webm": ("webm", "recording.webm"),
    "audio/mpeg": ("mp3", "recording.mp3"),
    "audio/mp4": ("mp4", "recording.m4a"),
    "audio/x-m4a": ("mp4", "recording.m4a"),
    "audio/m4a": ("mp4", "recording.m4a"),
    "audio/ogg": ("ogg", "recording.ogg"),
}

SUPPORTED_LANGUAGES = {
    "unknown", "en-IN", "te-IN", "hi-IN"
}


class SpeechToTextService:

    def __init__(self, client=None):
        self.client = client

    def transcribe(
        self,
        *,
        audio: bytes,
        content_type: str,
        language: VoiceLanguage = "unknown",
    ) -> TranscriptionResponse:

        if not isinstance(audio, bytes) or not audio:
            raise KaryaError(
                message="Audio recording is empty.",
                code="EMPTY_AUDIO",
                status_code=422,
            )

        if len(audio) > MAX_AUDIO_BYTES:
            raise KaryaError(
                message="Audio exceeds the 10 MB limit.",
                code="AUDIO_TOO_LARGE",
                status_code=413,
            )

        content_type = (
            content_type.split(";", 1)[0]
            .strip()
            .lower()
        )

        if content_type not in SUPPORTED_AUDIO:
            raise KaryaError(
                message="Unsupported audio format.",
                code="UNSUPPORTED_AUDIO_FORMAT",
                status_code=415,
            )

        if language not in SUPPORTED_LANGUAGES:
            raise KaryaError(
                message="Unsupported voice language.",
                code="UNSUPPORTED_VOICE_LANGUAGE",
                status_code=422,
            )

        codec, filename = SUPPORTED_AUDIO[content_type]

        settings = get_settings()

        client = (
            self.client
            if self.client is not None
            else get_sarvam_client()
        )

        started = perf_counter()

        with handle_sarvam_errors():

            response = client.speech_to_text.transcribe(
                file=(filename, audio, content_type),
                model=settings.SARVAM_STT_MODEL,
                mode="transcribe",
                language_code=language,
                input_audio_codec=codec,
                with_timestamps=False,
            )

        transcript = getattr(
            response, "transcript", None
        )

        if (
            not isinstance(transcript, str)
            or not transcript.strip()
            or len(transcript.strip()) > 10000
        ):
            raise SarvamResponseError(
                "No valid speech transcript was returned."
            )

        detected_language = getattr(
            response, "language_code", None
        )

        if not isinstance(detected_language, str):
            detected_language = "unknown"

        return TranscriptionResponse(
            transcript=transcript.strip(),
            language_code=detected_language,
            model=settings.SARVAM_STT_MODEL,
            latency_ms=int(
                (perf_counter() - started) * 1000
            ),
        )


stt_service = SpeechToTextService()
