from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest import TestCase

from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.core.exceptions import KaryaError
from backend.app.db.base import Base
from backend.app.models import User
from backend.app.services.google_oauth import (
    GOOGLE_SCOPES,
    GoogleOAuthGrant,
)
from backend.app.services.google_connection import (
    GoogleConnectionService,
)
from backend.app.services.token_encryption import TokenEncryption


class GoogleConnectionTests(TestCase):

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

        self.service = GoogleConnectionService(
            encryption=self.encryption
        )

        with self.factory() as db:

            owner = User(
                email="owner@example.invalid",
                full_name="Owner",
            )

            other = User(
                email="other@example.invalid",
                full_name="Other",
            )

            db.add_all([owner, other])
            db.commit()

            self.owner = owner.id
            self.other = other.id

        self.grant = GoogleOAuthGrant(
            user_id=self.owner,
            subject="google-account-123",
            email="owner@example.com",
            scopes=GOOGLE_SCOPES,
            expires_at=(
                datetime.now(timezone.utc)
                + timedelta(hours=1)
            ),
            access_token="synthetic-access-token",
            refresh_token="synthetic-refresh-token",
        )

    def save(self, grant=None):

        with self.factory() as db:
            connection = self.service.save_grant(
                db, grant or self.grant
            )
            db.commit()
            return connection

    def test_tokens_encrypted_at_rest(self):

        connection = self.save()

        self.assertNotEqual(
            connection.encrypted_access_token,
            self.grant.access_token,
        )

        self.assertEqual(
            self.encryption.decrypt(
                connection.encrypted_access_token
            ),
            self.grant.access_token,
        )

        self.assertEqual(
            self.encryption.decrypt(
                connection.encrypted_refresh_token
            ),
            self.grant.refresh_token,
        )

    def test_connection_is_active(self):

        connection = self.save()

        self.assertEqual(connection.status, "connected")
        self.assertEqual(connection.user_id, self.owner)
        self.assertEqual(
            connection.provider_account_id,
            self.grant.subject,
        )

    def test_reconnect_updates_existing_record(self):

        first = self.save()

        second = self.save(
            replace(
                self.grant,
                access_token="new-access-token",
            )
        )

        self.assertEqual(first.id, second.id)

        self.assertEqual(
            self.encryption.decrypt(
                second.encrypted_access_token
            ),
            "new-access-token",
        )

    def test_switch_account_disconnects_old_account(self):

        first = self.save()

        second = self.save(
            replace(
                self.grant,
                subject="different-google-account",
                email="different@example.com",
            )
        )

        with self.factory() as db:

            accounts = self.service.list_connections(
                db, user_id=self.owner
            )

            old = next(
                item for item in accounts
                if item.id == first.id
            )

            self.assertEqual(old.status, "disconnected")
            self.assertIsNone(old.encrypted_access_token)
            self.assertIsNone(old.encrypted_refresh_token)

            active = self.service.get_connected_account(
                db, user_id=self.owner
            )

            self.assertEqual(active.id, second.id)

    def test_other_user_cannot_list_connection(self):

        self.save()

        with self.factory() as db:

            self.assertEqual(
                self.service.list_connections(
                    db, user_id=self.other
                ),
                [],
            )

    def test_other_user_cannot_disconnect(self):

        connection = self.save()

        with self.factory() as db:

            with self.assertRaises(KaryaError):
                self.service.disconnect(
                    db,
                    user_id=self.other,
                    connection_id=connection.id,
                )

    def test_disconnect_removes_credentials(self):

        connection = self.save()

        with self.factory() as db:

            disconnected = self.service.disconnect(
                db,
                user_id=self.owner,
                connection_id=connection.id,
            )

            db.commit()

            self.assertEqual(
                disconnected.status,
                "disconnected",
            )

            self.assertIsNone(
                disconnected.encrypted_access_token
            )

            self.assertIsNone(
                disconnected.encrypted_refresh_token
            )

            self.assertEqual(disconnected.scopes, [])

    def test_incomplete_scopes_rejected(self):

        with self.assertRaises(KaryaError):
            self.save(
                replace(self.grant, scopes=("openid",))
            )

    def test_missing_connection_rejected(self):

        with self.factory() as db:

            with self.assertRaises(KaryaError):
                self.service.get_connected_account(
                    db, user_id=self.owner
                )

    def test_inactive_user_rejected(self):

        with self.factory() as db:

            db.get(User, self.owner).is_active = False
            db.commit()

        with self.assertRaises(KaryaError):
            self.save()
