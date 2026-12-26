import base64
import io
import unittest
import wave

from types import SimpleNamespace
from unittest.mock import Mock

from pydantic import ValidationError

from backend.app.core.exceptions import SarvamResponseError
from backend.app.schemas.voice import SynthesisRequest
from backend.app.services.tts_service import (
    TextToSpeechService,
    SPEAKERS,
)
from backend.app.services.stt_service import (
    SpeechToTextService,
)


def make_test_wav():

    buffer = io.BytesIO()

    with wave.open(buffer, "wb") as audio:

        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b"\x00\x00" * 1600)

    return buffer.getvalue()


class TextToSpeechTests(unittest.TestCase):

    def setUp(self):

        self.client = Mock()
        self.audio = make_test_wav()

        self.client.text_to_speech.convert.return_value = (
            SimpleNamespace(
                audios=[
                    base64.b64encode(
                        self.audio
                    ).decode("ascii")
                ]
            )
        )

        self.service = TextToSpeechService(
            client=self.client
        )

    def synthesize(self, language="en-IN"):

        return self.service.synthesize(
            SynthesisRequest(
                text="Your notes are ready.",
                language=language,
            )
        )

    def test_successful_synthesis(self):

        result = self.synthesize()

        self.assertEqual(result.audio, self.audio)
        self.assertEqual(result.language_code, "en-IN")
        self.assertGreaterEqual(result.latency_ms, 0)

    def test_english_speaker(self):

        result = self.synthesize("en-IN")

        self.assertEqual(
            result.speaker, SPEAKERS["en-IN"]
        )

    def test_telugu_speaker(self):

        result = self.synthesize("te-IN")

        self.assertEqual(
            result.speaker, SPEAKERS["te-IN"]
        )

    def test_hindi_speaker(self):

        result = self.synthesize("hi-IN")

        self.assertEqual(
            result.speaker, SPEAKERS["hi-IN"]
        )

    def test_provider_parameters(self):

        self.synthesize("te-IN")

        kwargs = (
            self.client.text_to_speech
            .convert.call_args.kwargs
        )

        self.assertEqual(
            kwargs["language_code"], "te-IN"
        )

        self.assertEqual(
            kwargs["speaker"],
            SPEAKERS["te-IN"],
        )

        self.assertEqual(
            kwargs["output_audio_codec"], "wav"
        )

    def test_blank_text_rejected(self):

        with self.assertRaises(ValidationError):

            SynthesisRequest(text="   ")

        self.client.text_to_speech.convert.assert_not_called()

    def test_long_text_rejected(self):

        with self.assertRaises(ValidationError):

            SynthesisRequest(text="x" * 1001)

    def test_unsupported_language_rejected(self):

        with self.assertRaises(ValidationError):

            SynthesisRequest(
                text="Hello",
                language="fr-FR",
            )

    def test_empty_audio_response_rejected(self):

        self.client.text_to_speech.convert.return_value = (
            SimpleNamespace(audios=[])
        )

        with self.assertRaises(SarvamResponseError):
            self.synthesize()

    def test_invalid_base64_rejected(self):

        self.client.text_to_speech.convert.return_value = (
            SimpleNamespace(audios=["%%%invalid%%%"])
        )

        with self.assertRaises(SarvamResponseError):
            self.synthesize()

    def test_invalid_wav_rejected(self):

        encoded = base64.b64encode(
            b"not-a-wav-file"
        ).decode("ascii")

        self.client.text_to_speech.convert.return_value = (
            SimpleNamespace(audios=[encoded])
        )

        with self.assertRaises(SarvamResponseError):
            self.synthesize()

    def test_multiple_audio_chunks_rejected(self):

        self.client.text_to_speech.convert.return_value = (
            SimpleNamespace(audios=["abc", "def"])
        )

        with self.assertRaises(SarvamResponseError):
            self.synthesize()


class M4ACompatibilityTests(unittest.TestCase):

    def setUp(self):

        self.client = Mock()

        self.client.speech_to_text.transcribe.return_value = (
            SimpleNamespace(
                transcript="Test recording",
                language_code="en-IN",
            )
        )

        self.service = SpeechToTextService(
            client=self.client
        )

    def check_format(self, content_type):

        result = self.service.transcribe(
            audio=b"test-audio",
            content_type=content_type,
            language="en-IN",
        )

        self.assertEqual(
            result.transcript,
            "Test recording",
        )

        kwargs = (
            self.client.speech_to_text
            .transcribe.call_args.kwargs
        )

        self.assertEqual(
            kwargs["input_audio_codec"], "mp4"
        )

    def test_audio_x_m4a(self):
        self.check_format("audio/x-m4a")

    def test_audio_m4a(self):
        self.check_format("audio/m4a")

    def test_audio_mp4(self):
        self.check_format("audio/mp4")


if __name__ == "__main__":
    unittest.main()
