"""Synthetic Google connections for isolated tests only."""

from datetime import datetime, timedelta, timezone
from cryptography.fernet import Fernet

from backend.app.models import Connection
from backend.app.services.google_oauth import GOOGLE_SCOPES
from backend.app.services.token_encryption import TokenEncryption


def seed_google_connection(
    db,
    user_id,
    subject="test-google-account",
    email="owner@example.invalid",
):
    encryption = TokenEncryption(
        Fernet.generate_key().decode("ascii")
    )

    connection = Connection(
        user_id=user_id,
        provider="google",
        provider_account_id=subject,
        account_email=email,
        status="connected",
        encrypted_access_token=encryption.encrypt("synthetic-access"),
        encrypted_refresh_token=encryption.encrypt("synthetic-refresh"),
        token_expires_at=(
            datetime.now(timezone.utc) + timedelta(hours=1)
        ),
        scopes=list(GOOGLE_SCOPES),
    )

    db.add(connection)
    db.flush()

    return connection
