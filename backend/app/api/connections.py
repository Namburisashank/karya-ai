from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.exceptions import KaryaError
from ..db.session import get_db
from ..models import User
from ..schemas.connection import ConnectionResponse
from ..services.google_connection import google_connection_service
from ..services.google_oauth import google_oauth_service
from ..services.google_lock import serialized_google_operation
from .dev_auth import get_dev_user_id


router = APIRouter(
    prefix="/connections",
    tags=["Connections"],
)

COOKIE_NAME = "karya_google_oauth"
COOKIE_PATH = "/api/v1/connections/google/callback"

SAFE_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


def require_development():
    if get_settings().APP_ENV != "development":
        raise HTTPException(status_code=404)


def api_error(error: KaryaError):
    return HTTPException(
        status_code=error.status_code,
        detail={
            "code": error.code,
            "message": error.message,
        },
        headers=SAFE_HEADERS,
    )


@router.post("/google/authorize")
def authorize_google(
    response: Response,
    user_id: str = Depends(get_dev_user_id),
    db: Session = Depends(get_db),
):
    require_development()

    user = db.scalar(
        select(User).where(
            User.id == user_id,
            User.is_active.is_(True),
        )
    )

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="User not found.",
            headers=SAFE_HEADERS,
        )

    try:
        start = google_oauth_service.begin(user_id)

    except KaryaError as error:
        raise api_error(error) from None

    response.set_cookie(
        key=COOKIE_NAME,
        value=start.browser_binding,
        max_age=600,
        httponly=True,
        secure=False,
        samesite="lax",
        path=COOKIE_PATH,
    )

    response.headers.update(SAFE_HEADERS)

    return {
        "authorization_url": start.authorization_url,
    }


@router.get("/google/callback")
@serialized_google_operation
def google_callback(
    request: Request,
    state: str = "",
    code: str = "",
    error: str = "",
    db: Session = Depends(get_db),
):
    require_development()

    browser_binding = request.cookies.get(COOKIE_NAME, "")

    try:

        if error:
            google_oauth_service.state_store.consume(
                state,
                browser_binding,
            )

            raise KaryaError(
                "Google authorization was declined.",
                "GOOGLE_AUTHORIZATION_DECLINED",
                400,
            )

        grant = google_oauth_service.complete(
            state=state,
            browser_binding=browser_binding,
            code=code,
        )

        connection = google_connection_service.save_grant(
            db,
            grant,
        )

        result = ConnectionResponse.model_validate(
            connection
        ).model_dump(mode="json")

        db.commit()

        response = JSONResponse(
            content={
                "success": True,
                "message": "Google account connected successfully.",
                "connection": result,
            },
            headers=SAFE_HEADERS,
        )

    except KaryaError as exc:

        db.rollback()

        response = JSONResponse(
            status_code=exc.status_code,
            content={
                "success": False,
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                },
            },
            headers=SAFE_HEADERS,
        )

    except Exception:

        db.rollback()

        response = JSONResponse(
            status_code=500,
            content={
                "success": False,
                "message": "Google connection could not be saved.",
            },
            headers=SAFE_HEADERS,
        )

    response.delete_cookie(
        key=COOKIE_NAME,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
    )

    return response


@router.get("")
def list_connections(
    response: Response,
    user_id: str = Depends(get_dev_user_id),
    db: Session = Depends(get_db),
):
    require_development()

    connections = google_connection_service.list_connections(
        db,
        user_id=user_id,
    )

    response.headers.update(SAFE_HEADERS)

    return {
        "items": [
            ConnectionResponse.model_validate(item)
            for item in connections
        ],
        "total": len(connections),
    }


@router.delete("/{connection_id}")
@serialized_google_operation
def disconnect_google(
    connection_id: UUID,
    response: Response,
    user_id: str = Depends(get_dev_user_id),
    db: Session = Depends(get_db),
):
    require_development()

    try:

        connection = google_connection_service.disconnect(
            db,
            user_id=user_id,
            connection_id=str(connection_id),
        )

        result = ConnectionResponse.model_validate(
            connection
        )

        db.commit()

    except KaryaError as error:

        db.rollback()

        raise api_error(error) from None

    response.headers.update(SAFE_HEADERS)

    return {
        "success": True,
        "message": "Google account disconnected locally.",
        "connection": result,
    }
