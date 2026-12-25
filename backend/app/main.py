
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.router import api_router
from .core.config import get_settings


settings = get_settings()


def create_app() -> FastAPI:

    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description=(
            "Karya AI is a multilingual, action-oriented "
            "AI agent that turns user intentions into "
            "verified real-world actions."
        ),
        debug=settings.DEBUG,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    app.include_router(
        api_router,
        prefix=settings.API_PREFIX,
    )

    @app.get("/", tags=["Application"])
    def root():
        return {
            "application": settings.APP_NAME,
            "tagline": "Your words. Real actions.",
            "version": settings.APP_VERSION,
            "documentation": "/docs",
        }

    return app


app = create_app()
