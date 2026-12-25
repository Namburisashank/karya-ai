
from fastapi import APIRouter

from ..core.config import get_settings


router = APIRouter(tags=["Health"])


@router.get("/health")
def health_check():
    settings = get_settings()

    return {
        "status": "healthy",
        "application": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.APP_ENV,
    }
