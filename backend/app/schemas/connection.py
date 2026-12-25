
from pydantic import Field

from ..core.enums import (
    ConnectionProvider,
    ConnectionStatus,
)
from .common import ResponseSchema, UTCDateTime


class ConnectionResponse(ResponseSchema):

    id: str

    provider: ConnectionProvider

    account_email: str

    status: ConnectionStatus

    scopes: list[str] = Field(
        default_factory=list,
    )

    token_expires_at: UTCDateTime | None = None

    last_used_at: UTCDateTime | None = None

    created_at: UTCDateTime

    updated_at: UTCDateTime


class ConnectionListResponse(ResponseSchema):

    items: list[ConnectionResponse] = Field(
        default_factory=list,
    )

    total: int = Field(ge=0)


class ConnectionDisconnectResponse(ResponseSchema):

    connection_id: str

    status: ConnectionStatus

    message: str
