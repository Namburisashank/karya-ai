from fastapi import APIRouter

from .health import router as health_router
from .workflows import router as workflow_router
from .artifacts import router as artifact_router


api_router = APIRouter()

api_router.include_router(health_router)
api_router.include_router(workflow_router)
api_router.include_router(artifact_router)


from .connections import router as connections_router

api_router.include_router(connections_router)

from .voice import router as voice_router

api_router.include_router(voice_router)
