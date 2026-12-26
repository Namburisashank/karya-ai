from cryptography.fernet import Fernet, InvalidToken

from ..core.config import get_settings
from ..core.exceptions import KaryaError


class TokenEncryption:

    def __init__(self, key: str | None = None):

        if key is None:
            key = (
                get_settings()
                .GOOGLE_TOKEN_ENCRYPTION_KEY
                .get_secret_value()
            )

        try:
            self._cipher = Fernet(key.encode("ascii"))

        except (ValueError, TypeError, UnicodeError):
            raise KaryaError(
                "Token encryption is not configured correctly.",
                "TOKEN_ENCRYPTION_CONFIGURATION_ERROR",
                503,
            ) from None

    def encrypt(self, token: str) -> str:

        if not isinstance(token, str) or not token.strip():
            raise KaryaError(
                "Invalid token.",
                "INVALID_TOKEN",
                422,
            )

        return self._cipher.encrypt(
            token.encode("utf-8")
        ).decode("ascii")

    def decrypt(self, encrypted_token: str) -> str:

        try:
            return self._cipher.decrypt(
                encrypted_token.encode("ascii")
            ).decode("utf-8")

        except (InvalidToken, ValueError, TypeError, UnicodeError, AttributeError):
            raise KaryaError(
                "Stored credentials could not be decrypted.",
                "TOKEN_DECRYPTION_FAILED",
                503,
            ) from None
