from datetime import datetime, timedelta, timezone

import httpx

from sqlalchemy import update

from ..core.config import get_settings
from ..core.exceptions import KaryaError
from ..models import Connection
from .google_connection import google_connection_service
from .google_oauth import GOOGLE_SCOPES, GOOGLE_TOKEN_URL
from .token_encryption import TokenEncryption


class GoogleCredentialsService:

    REFRESH_BUFFER_SECONDS = 120

    def __init__(self, connection_service=None, encryption=None):
        self.connection_service = (
            connection_service or google_connection_service
        )
        self.encryption = encryption

    def _encryption(self):
        return self.encryption or TokenEncryption()

    @staticmethod
    def _utc(value):
        if value is None:
            return None

        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)

        return value.astimezone(timezone.utc)

    def _refresh(self, refresh_token):

        settings = get_settings()

        try:
            with httpx.Client(
                timeout=15.0,
                follow_redirects=False,
            ) as client:

                response = client.post(
                    GOOGLE_TOKEN_URL,
                    data={
                        "client_id": settings.GOOGLE_CLIENT_ID,
                        "client_secret": (
                            settings.GOOGLE_CLIENT_SECRET
                            .get_secret_value()
                        ),
                        "refresh_token": refresh_token,
                        "grant_type": "refresh_token",
                    },
                )

                if response.status_code == 400:
                    if response.json().get("error") == "invalid_grant":
                        raise KaryaError(
                            "Reconnect your Google account.",
                            "GOOGLE_RECONNECTION_REQUIRED",
                            409,
                        )

                response.raise_for_status()

                return response.json()

        except KaryaError:
            raise

        except Exception:
            raise KaryaError(
                "Google credentials could not be refreshed.",
                "GOOGLE_TOKEN_REFRESH_FAILED",
                502,
            ) from None

    def get_access_token(
        self,
        db,
        *,
        user_id: str,
        expected_connection_id: str,
    ) -> str:

        connection = (
            self.connection_service.get_connected_account(
                db,
                user_id=user_id,
            )
        )

        if connection.id != expected_connection_id:
            raise KaryaError(
                "The connected Google account has changed.",
                "GOOGLE_ACCOUNT_CHANGED",
                409,
            )

        encryption = self._encryption()
        now = datetime.now(timezone.utc)

        expires_at = self._utc(
            connection.token_expires_at
        )

        if (
            expires_at is not None
            and expires_at > now + timedelta(
                seconds=self.REFRESH_BUFFER_SECONDS
            )
        ):
            return encryption.decrypt(
                connection.encrypted_access_token
            )

        old_access = connection.encrypted_access_token
        old_refresh = connection.encrypted_refresh_token

        refresh_token = encryption.decrypt(old_refresh)

        payload = self._refresh(refresh_token)

        try:
            access_token = payload["access_token"]
            expires_in = payload["expires_in"]

            if (
                not isinstance(access_token, str)
                or not access_token.strip()
                or len(access_token) > 32768
                or type(expires_in) is not int
                or not 1 <= expires_in <= 86400
                or payload.get("token_type", "").lower() != "bearer"
            ):
                raise ValueError()

            if "scope" in payload:

                scopes = set(payload["scope"].split())

                if "email" in scopes:
                    scopes.remove("email")
                    scopes.add(
                        "https://www.googleapis.com/auth/userinfo.email"
                    )

                if scopes != set(GOOGLE_SCOPES):
                    raise ValueError()

            new_refresh = payload.get(
                "refresh_token",
                refresh_token,
            )

            if (
                not isinstance(new_refresh, str)
                or not new_refresh.strip()
                or len(new_refresh) > 32768
            ):
                raise ValueError()

        except Exception:
            raise KaryaError(
                "Google returned invalid credentials.",
                "GOOGLE_INVALID_TOKEN_RESPONSE",
                502,
            ) from None

        result = db.execute(
            update(Connection)
            .where(
                Connection.id == expected_connection_id,
                Connection.user_id == user_id,
                Connection.status == "connected",
                Connection.encrypted_access_token == old_access,
                Connection.encrypted_refresh_token == old_refresh,
            )
            .values(
                encrypted_access_token=encryption.encrypt(
                    access_token
                ),
                encrypted_refresh_token=encryption.encrypt(
                    new_refresh
                ),
                token_expires_at=now + timedelta(
                    seconds=expires_in
                ),
                updated_at=datetime.now(timezone.utc),
            )
            .execution_options(synchronize_session=False)
        )

        if result.rowcount != 1:
            raise KaryaError(
                "Google connection changed during refresh.",
                "GOOGLE_CONNECTION_CONFLICT",
                409,
            )

        db.flush()
        db.expire(connection)

        return access_token


google_credentials_service = GoogleCredentialsService()
