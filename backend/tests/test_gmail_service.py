import base64

from unittest import TestCase
from unittest.mock import patch

import httpx

from backend.app.core.exceptions import KaryaError
from backend.app.services.gmail_service import GmailService


class GmailServiceTests(TestCase):

    def setUp(self):

        self.service = GmailService()
        self.token = "synthetic-access-token"

        self.content = (
            b"To: friend@example.invalid\r\n"
            b"Subject: Test\r\n"
            b"\r\n"
            b"Test email."
        )

    def draft(self):

        return self.service.create_draft(
            access_token=self.token,
            content=self.content,
        )

    def send(self):

        return self.service.send_email(
            access_token=self.token,
            content=self.content,
        )

    def test_create_draft(self):

        with patch.object(
            self.service,
            "_post",
            return_value={
                "id": "draft123",
                "message": {"id": "message123"},
            },
        ) as post:

            result = self.draft()

            self.assertEqual(result["draft_id"], "draft123")
            self.assertEqual(result["message_id"], "message123")
            self.assertFalse(result["sent"])

            endpoint, token, payload = post.call_args.args

            self.assertEqual(endpoint, "/drafts")
            self.assertEqual(token, self.token)

            self.assertEqual(
                base64.urlsafe_b64decode(
                    payload["message"]["raw"]
                ),
                self.content,
            )

    def test_send_email(self):

        with patch.object(
            self.service,
            "_post",
            return_value={"id": "sent123"},
        ) as post:

            result = self.send()

            self.assertEqual(result["message_id"], "sent123")
            self.assertTrue(result["sent"])

            endpoint, token, payload = post.call_args.args

            self.assertEqual(endpoint, "/messages/send")
            self.assertEqual(token, self.token)

            self.assertEqual(
                base64.urlsafe_b64decode(payload["raw"]),
                self.content,
            )

    def test_missing_draft_id(self):

        with patch.object(
            self.service,
            "_post",
            return_value={"message": {"id": "message123"}},
        ):
            with self.assertRaises(KaryaError):
                self.draft()

    def test_missing_draft_message(self):

        with patch.object(
            self.service,
            "_post",
            return_value={"id": "draft123"},
        ):
            with self.assertRaises(KaryaError):
                self.draft()

    def test_missing_sent_message_id(self):

        with patch.object(
            self.service,
            "_post",
            return_value={},
        ):
            with self.assertRaises(KaryaError):
                self.send()

    def test_invalid_reference(self):

        with patch.object(
            self.service,
            "_post",
            return_value={"id": "../invalid"},
        ):
            with self.assertRaises(KaryaError):
                self.send()

    def test_empty_content(self):

        with self.assertRaises(KaryaError):
            self.service.send_email(
                access_token=self.token,
                content=b"",
            )

    def test_oversized_content(self):

        with patch.object(
            self.service,
            "MAX_MESSAGE_BYTES",
            5,
        ):
            with self.assertRaises(KaryaError):
                self.send()

    def test_unsupported_endpoint(self):

        with self.assertRaises(KaryaError):
            self.service._post(
                "/unsupported",
                self.token,
                {},
            )

    def test_missing_access_token(self):

        with self.assertRaises(KaryaError):
            self.service._post(
                "/drafts",
                "",
                {},
            )

    def test_timeout_is_not_retried(self):

        with patch(
            "backend.app.services.gmail_service.httpx.Client"
        ) as client:

            post = client.return_value.__enter__.return_value.post

            post.side_effect = httpx.ReadTimeout(
                "Synthetic timeout"
            )

            with self.assertRaises(KaryaError) as error:
                self.send()

            self.assertEqual(
                error.exception.code,
                "GMAIL_OUTCOME_UNKNOWN",
            )

            post.assert_called_once()

    def test_google_http_errors(self):

        cases = {
            401: "GOOGLE_RECONNECTION_REQUIRED",
            403: "GMAIL_PERMISSION_DENIED",
            429: "GMAIL_RATE_LIMIT",
            500: "GMAIL_OUTCOME_UNKNOWN",
        }

        for status, expected in cases.items():

            with self.subTest(status=status):

                with patch(
                    "backend.app.services.gmail_service.httpx.Client"
                ) as client:

                    post = (
                        client.return_value
                        .__enter__.return_value.post
                    )

                    post.return_value = httpx.Response(
                        status,
                        json={"error": "synthetic"},
                    )

                    with self.assertRaises(KaryaError) as error:
                        self.send()

                    self.assertEqual(
                        error.exception.code,
                        expected,
                    )

                    post.assert_called_once()
