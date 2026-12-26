"""Fail-closed single-user authentication for local development only."""
import os
import re
from hmac import compare_digest
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

bearer = HTTPBearer(auto_error=False)
_TOKEN_PATTERN = re.compile(r"[0-9a-f]{64}")


def authenticate_dev_token(
    credentials: HTTPAuthorizationCredentials | None,
    *,
    environment: str,
    configured_token: str | None,
    configured_user_id: str | None,
) -> str:
    if environment != "development":
        raise HTTPException(status_code=404, detail="Not found.")
    if not configured_token or not _TOKEN_PATTERN.fullmatch(configured_token):
        raise HTTPException(status_code=503, detail="Development authentication is not configured.")
    try:
        user_id = str(UUID(configured_user_id or ""))
    except ValueError:
        raise HTTPException(status_code=503, detail="Development authentication is not configured.") from None

    token = credentials.credentials if credentials is not None else ""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not _TOKEN_PATTERN.fullmatch(token)
        or not compare_digest(token, configured_token)
    ):
        raise HTTPException(
            status_code=401, detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user_id


def get_dev_user_id(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> str:
    from ..core.config import get_settings

    return authenticate_dev_token(
        credentials,
        environment=get_settings().APP_ENV,
        configured_token=os.environ.get("KARYA_DEV_API_TOKEN"),
        configured_user_id=os.environ.get("KARYA_DEV_USER_ID"),
    )
