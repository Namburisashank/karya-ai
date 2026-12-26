from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch

from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.core.exceptions import KaryaError
from backend.app.db.base import Base
from backend.app.models import User, Connection

from backend.app.services.google_oauth import (
    GOOGLE_SCOPES,
    GoogleOAuthGrant,
)
from backend.app.services.google_connection import (
    GoogleConnectionService,
)
from backend.app.services.google_credentials import (
    GoogleCredentialsService,
)
from backend.app.services.token_encryption import TokenEncryption


class GoogleCredentialsTests(TestCase):

    def setUp(self):

        self.engine = create_engine("sqlite:///:memory:")
        self.addCleanup(self.engine.dispose)

        Base.metadata.create_all(self.engine)

        self.factory = sessionmaker(
            bind=self.engine,
            expire_on_commit=False,
        )

        self.encryption = TokenEncryption(
            Fernet.generate_key().decode("ascii")
        )

        self.connections = GoogleConnectionService(
            encryption=self.encryption
        )

        self.service = GoogleCredentialsService(
            connection_service=self.connections,
            encryption=self.encryption,
        )

        with self.factory() as db:

            user = User(
                email="owner@example.invalid",
                full_name="Test Owner",
            )

            db.add(user)
            db.flush()

            self.user_id = user.id

            connection = self.connections.save_grant(
                db,
                GoogleOAuthGrant(
                    user_id=user.id,
                    subject="google-test-account",
                    email="owner@example.com",
                    scopes=GOOGLE_SCOPES,
                    expires_at=(
                        datetime.now(timezone.utc)
                        + timedelta(hours=1)
                    ),
                    access_token="original-access-token",
                    refresh_token="original-refresh-token",
                ),
            )

            self.connection_id = connection.id

            db.commit()

    def expire(self, db):

        connection = db.get(
            Connection,
            self.connection_id,
        )

        connection.token_expires_at = (
            datetime.now(timezone.utc)
            - timedelta(minutes=5)
        )

        db.flush()

    def token(self, db):

        return self.service.get_access_token(
            db,
            user_id=self.user_id,
            expected_connection_id=self.connection_id,
        )

    def payload(self):

        return {
            "access_token": "new-access-token",
            "expires_in": 3600,
            "token_type": "Bearer",
        }

    def test_valid_token_reused(self):

        with self.factory() as db:
            with patch.object(
                self.service, "_refresh"
            ) as refresh:

                self.assertEqual(
                    self.token(db),
                    "original-access-token",
                )

                refresh.assert_not_called()

    def test_expired_token_refreshed(self):

        with self.factory() as db:

            self.expire(db)

            with patch.object(
                self.service,
                "_refresh",
                return_value=self.payload(),
            ) as refresh:

                self.assertEqual(
                    self.token(db),
                    "new-access-token",
                )

                refresh.assert_called_once_with(
                    "original-refresh-token"
                )

            db.commit()

            connection = db.get(
                Connection, self.connection_id
            )

            self.assertEqual(
                self.encryption.decrypt(
                    connection.encrypted_access_token
                ),
                "new-access-token",
            )

            self.assertEqual(
                self.encryption.decrypt(
                    connection.encrypted_refresh_token
                ),
                "original-refresh-token",
            )

    def test_rotated_refresh_token_saved(self):

        with self.factory() as db:

            self.expire(db)

            payload = self.payload()
            payload["refresh_token"] = "rotated-token"

            with patch.object(
                self.service,
                "_refresh",
                return_value=payload,
            ):
                self.token(db)

            db.commit()

            connection = db.get(
                Connection, self.connection_id
            )

            self.assertEqual(
                self.encryption.decrypt(
                    connection.encrypted_refresh_token
                ),
                "rotated-token",
            )

    def test_wrong_account_rejected(self):

        with self.factory() as db:

            with self.assertRaises(KaryaError):

                self.service.get_access_token(
                    db,
                    user_id=self.user_id,
                    expected_connection_id="wrong-account",
                )

    def test_invalid_refresh_response_rejected(self):

        with self.factory() as db:

            self.expire(db)

            with patch.object(
                self.service,
                "_refresh",
                return_value={},
            ):
                with self.assertRaises(KaryaError):
                    self.token(db)

    def test_changed_scopes_rejected(self):

        with self.factory() as db:

            self.expire(db)

            payload = self.payload()
            payload["scope"] = "openid"

            with patch.object(
                self.service,
                "_refresh",
                return_value=payload,
            ):
                with self.assertRaises(KaryaError):
                    self.token(db)

    def test_disconnected_account_rejected(self):

        with self.factory() as db:

            self.connections.disconnect(
                db,
                user_id=self.user_id,
                connection_id=self.connection_id,
            )

            with self.assertRaises(KaryaError):
                self.token(db)

    def test_other_user_rejected(self):

        with self.factory() as db:

            with self.assertRaises(KaryaError):

                self.service.get_access_token(
                    db,
                    user_id="another-user",
                    expected_connection_id=self.connection_id,
                )
