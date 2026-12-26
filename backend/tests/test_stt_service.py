import unittest

from types import SimpleNamespace
from unittest.mock import Mock

from backend.app.core.exceptions import (
    KaryaError,
    SarvamResponseError,
)
from backend.app.services.stt_service import (
    SpeechToTextService,
    MAX_AUDIO_BYTES,
)


class SpeechToTextTests(unittest.TestCase):

    def setUp(self):

        self.client = Mock()

        self.client.speech_to_text.transcribe.return_value = (
            SimpleNamespace(
                transcript="Prepare my interview notes.",
                language_code="en-IN",
            )
        )

        self.service = SpeechToTextService(
            client=self.client
        )

    def transcribe(self, **overrides):

        params = {
            "audio": b"test-audio",
            "content_type": "audio/wav",
            "language": "en-IN",
        }

        params.update(overrides)

        return self.service.transcribe(**params)

    def test_successful_transcription(self):

        result = self.transcribe()

        self.assertEqual(
            result.transcript,
            "Prepare my interview notes.",
        )

        self.assertEqual(
            result.language_code, "en-IN"
        )

    def test_provider_parameters(self):

        self.transcribe()

        kwargs = (
            self.client.speech_to_text
            .transcribe.call_args.kwargs
        )

        self.assertEqual(
            kwargs["mode"], "transcribe"
        )

        self.assertEqual(
            kwargs["input_audio_codec"], "wav"
        )

        self.assertFalse(
            kwargs["with_timestamps"]
        )

    def test_telugu_transcription(self):

        text = (
            "\u0c28\u0c3e "
            "\u0c2a\u0c28\u0c3f"
        )

        self.client.speech_to_text.transcribe.return_value = (
            SimpleNamespace(
                transcript=text,
                language_code="te-IN",
            )
        )

        result = self.transcribe(
            language="te-IN"
        )

        self.assertEqual(result.transcript, text)
        self.assertEqual(result.language_code, "te-IN")

    def test_automatic_language_detection(self):

        self.transcribe(language="unknown")

        kwargs = (
            self.client.speech_to_text
            .transcribe.call_args.kwargs
        )

        self.assertEqual(
            kwargs["language_code"], "unknown"
        )

    def test_empty_audio_rejected(self):

        with self.assertRaises(KaryaError) as ctx:
            self.transcribe(audio=b"")

        self.assertEqual(
            ctx.exception.code, "EMPTY_AUDIO"
        )

        self.client.speech_to_text.transcribe.assert_not_called()

    def test_oversized_audio_rejected(self):

        with self.assertRaises(KaryaError) as ctx:

            self.transcribe(
                audio=b"x" * (MAX_AUDIO_BYTES + 1)
            )

        self.assertEqual(
            ctx.exception.code, "AUDIO_TOO_LARGE"
        )

        self.client.speech_to_text.transcribe.assert_not_called()

    def test_unsupported_format_rejected(self):

        with self.assertRaises(KaryaError) as ctx:

            self.transcribe(
                content_type="application/pdf"
            )

        self.assertEqual(
            ctx.exception.code,
            "UNSUPPORTED_AUDIO_FORMAT",
        )

        self.client.speech_to_text.transcribe.assert_not_called()

    def test_unsupported_language_rejected(self):

        with self.assertRaises(KaryaError):

            self.transcribe(language="fr-FR")

        self.client.speech_to_text.transcribe.assert_not_called()

    def test_empty_provider_transcript_rejected(self):

        self.client.speech_to_text.transcribe.return_value = (
            SimpleNamespace(
                transcript=" ",
                language_code="en-IN",
            )
        )

        with self.assertRaises(SarvamResponseError):
            self.transcribe()

    def test_browser_webm_audio(self):

        self.transcribe(
            content_type="audio/webm;codecs=opus"
        )

        kwargs = (
            self.client.speech_to_text
            .transcribe.call_args.kwargs
        )

        self.assertEqual(
            kwargs["input_audio_codec"], "webm"
        )


if __name__ == "__main__":
    unittest.main()
