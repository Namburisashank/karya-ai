import base64
import re

import httpx

from ..core.exceptions import KaryaError


class GmailService:

    BASE_URL = "https://gmail.googleapis.com/gmail/v1/users/me"
    MAX_MESSAGE_BYTES = 25 * 1024 * 1024

    @staticmethod
    def _validate_id(value):

        if (
            not isinstance(value, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,255}", value)
        ):
            raise KaryaError(
                "Gmail returned an invalid reference.",
                "GMAIL_INVALID_RESPONSE",
                502,
            )

        return value

    def _encode_message(self, content):

        if (
            not isinstance(content, bytes)
            or not content
            or len(content) > self.MAX_MESSAGE_BYTES
        ):
            raise KaryaError(
                "Invalid email content.",
                "INVALID_EMAIL_CONTENT",
                422,
            )

        return base64.urlsafe_b64encode(
            content
        ).decode("ascii")

    def _post(self, endpoint, access_token, payload):

        if endpoint not in ("/drafts", "/messages/send"):
            raise KaryaError(
                "Unsupported Gmail operation.",
                "GMAIL_OPERATION_NOT_ALLOWED",
                422,
            )

        if (
            not isinstance(access_token, str)
            or not access_token.strip()
            or len(access_token) > 32768
            or "\r" in access_token
            or "\n" in access_token
        ):
            raise KaryaError(
                "Google credentials are unavailable.",
                "GOOGLE_CONNECTION_REQUIRED",
                409,
            )

        try:

            with httpx.Client(
                timeout=30.0,
                follow_redirects=False,
                transport=httpx.HTTPTransport(retries=0),
            ) as client:

                response = client.post(
                    self.BASE_URL + endpoint,
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )

                if response.status_code == 401:
                    raise KaryaError(
                        "Google authorization expired.",
                        "GOOGLE_RECONNECTION_REQUIRED",
                        409,
                    )

                if response.status_code == 403:
                    raise KaryaError(
                        "Gmail permission was denied.",
                        "GMAIL_PERMISSION_DENIED",
                        403,
                    )

                if response.status_code == 429:
                    raise KaryaError(
                        "Gmail request limit reached.",
                        "GMAIL_RATE_LIMIT",
                        429,
                    )

                if response.status_code >= 500:
                    raise KaryaError(
                        "Gmail operation could not be confirmed.",
                        "GMAIL_OUTCOME_UNKNOWN",
                        502,
                    )

                response.raise_for_status()

                try:
                    result = response.json()
                except ValueError:
                    raise KaryaError(
                        "Gmail returned an unverifiable response.",
                        "GMAIL_OUTCOME_UNKNOWN",
                        502,
                    ) from None

                if not isinstance(result, dict):
                    raise KaryaError(
                        "Gmail returned an invalid response.",
                        "GMAIL_INVALID_RESPONSE",
                        502,
                    )

                return result

        except KaryaError:
            raise

        except httpx.RequestError:
            raise KaryaError(
                "Gmail operation could not be confirmed. Do not retry automatically.",
                "GMAIL_OUTCOME_UNKNOWN",
                502,
            ) from None

        except Exception:
            raise KaryaError(
                "Gmail request failed.",
                "GMAIL_REQUEST_FAILED",
                502,
            ) from None

    def create_draft(self, *, access_token, content):

        raw = self._encode_message(content)

        result = self._post(
            "/drafts",
            access_token,
            {"message": {"raw": raw}},
        )

        draft_id = self._validate_id(result.get("id"))

        message = result.get("message")

        if not isinstance(message, dict):
            raise KaryaError(
                "Gmail draft could not be verified.",
                "GMAIL_INVALID_RESPONSE",
                502,
            )

        message_id = self._validate_id(message.get("id"))

        return {
            "draft_id": draft_id,
            "message_id": message_id,
            "delivery_status": "gmail_draft",
            "sent": False,
        }

    def send_email(self, *, access_token, content):

        raw = self._encode_message(content)

        result = self._post(
            "/messages/send",
            access_token,
            {"raw": raw},
        )

        message_id = self._validate_id(result.get("id"))

        return {
            "message_id": message_id,
            "delivery_status": "gmail_accepted",
            "sent": True,
        }


gmail_service = GmailService()
