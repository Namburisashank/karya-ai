from sqlalchemy import select
from .google_lock import serialized_google_operation
from sqlalchemy.orm import Session

from ..core.enums import ConnectionProvider, ConnectionStatus
from ..core.exceptions import KaryaError
from ..models import Connection, User
from .google_oauth import GoogleOAuthGrant, GOOGLE_SCOPES
from .token_encryption import TokenEncryption


class GoogleConnectionService:

    def __init__(self, encryption=None):
        self.encryption = encryption

    def _encryption(self):
        return (
            self.encryption
            if self.encryption is not None
            else TokenEncryption()
        )

    @serialized_google_operation
    def save_grant(
        self,
        db: Session,
        grant: GoogleOAuthGrant,
    ) -> Connection:

        user = db.scalar(
            select(User).where(
                User.id == grant.user_id,
                User.is_active.is_(True),
            )
        )

        if user is None:
            raise KaryaError(
                "User is unavailable.",
                "USER_NOT_FOUND",
                404,
            )

        if set(grant.scopes) != set(GOOGLE_SCOPES):
            raise KaryaError(
                "Google permissions are incomplete or unsupported.",
                "INVALID_GOOGLE_SCOPES",
                422,
            )

        encryption = self._encryption()

        access_token = encryption.encrypt(grant.access_token)
        refresh_token = encryption.encrypt(grant.refresh_token)

        connections = list(db.scalars(
            select(Connection).where(
                Connection.user_id == user.id,
                Connection.provider == ConnectionProvider.GOOGLE.value,
            )
        ))

        connection = next(
            (
                item for item in connections
                if item.provider_account_id == grant.subject
            ),
            None,
        )

        if connection is None:
            connection = Connection(
                user_id=user.id,
                provider=ConnectionProvider.GOOGLE.value,
                provider_account_id=grant.subject,
                account_email=grant.email,
            )
            db.add(connection)

        # Keep only one active Google account per user.
        for item in connections:
            if item is not connection:
                item.status = ConnectionStatus.DISCONNECTED.value
                item.encrypted_access_token = None
                item.encrypted_refresh_token = None
                item.token_expires_at = None
                item.scopes = []

        connection.account_email = grant.email
        connection.status = ConnectionStatus.CONNECTED.value
        connection.encrypted_access_token = access_token
        connection.encrypted_refresh_token = refresh_token
        connection.token_expires_at = grant.expires_at
        connection.scopes = list(grant.scopes)

        db.flush()

        return connection

    def list_connections(
        self,
        db: Session,
        *,
        user_id: str,
    ) -> list[Connection]:

        return list(db.scalars(
            select(Connection)
            .join(User, User.id == Connection.user_id)
            .where(
                Connection.user_id == user_id,
                User.is_active.is_(True),
                Connection.provider == ConnectionProvider.GOOGLE.value,
            )
            .order_by(Connection.created_at.desc())
        ))

    def get_connected_account(
        self,
        db: Session,
        *,
        user_id: str,
    ) -> Connection:

        connections = [
            item for item in self.list_connections(
                db, user_id=user_id
            )
            if item.status == ConnectionStatus.CONNECTED.value
        ]

        if len(connections) != 1:
            raise KaryaError(
                "Connect your Google account first.",
                "GOOGLE_CONNECTION_REQUIRED",
                409,
            )

        connection = connections[0]

        if (
            not connection.encrypted_access_token
            or not connection.encrypted_refresh_token
            or set(connection.scopes) != set(GOOGLE_SCOPES)
        ):
            raise KaryaError(
                "Reconnect your Google account.",
                "GOOGLE_RECONNECTION_REQUIRED",
                409,
            )

        return connection

    @serialized_google_operation
    def disconnect(
        self,
        db: Session,
        *,
        user_id: str,
        connection_id: str,
    ) -> Connection:

        connection = next(
            (
                item for item in self.list_connections(
                    db, user_id=user_id
                )
                if item.id == connection_id
            ),
            None,
        )

        if connection is None:
            raise KaryaError(
                "Connection not found.",
                "CONNECTION_NOT_FOUND",
                404,
            )

        connection.status = ConnectionStatus.DISCONNECTED.value
        connection.encrypted_access_token = None
        connection.encrypted_refresh_token = None
        connection.token_expires_at = None
        connection.scopes = []

        db.flush()

        return connection


google_connection_service = GoogleConnectionService()
