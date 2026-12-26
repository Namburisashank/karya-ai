
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


# Project directories
PROJECT_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = PROJECT_ROOT / "backend"


class Settings(BaseSettings):

    # Application settings
    APP_NAME: str = "Karya AI"
    APP_VERSION: str = "0.1.0"
    APP_ENV: Literal["development", "testing", "production"] = "development"
    DEBUG: bool = False

    # API settings
    API_PREFIX: str = "/api/v1"

    # Sarvam AI settings
    SARVAM_API_KEY: SecretStr

    SARVAM_LLM_MODEL: str = "sarvam-105b"
    SARVAM_STT_MODEL: str = "saaras:v4"
    SARVAM_TTS_MODEL: str = "bulbul:v4-flash"
    SARVAM_TRANSLATION_MODEL: str = "sarvam-translate:v1"

    SARVAM_MAX_TOKENS: int = Field(default=4096, ge=1)
    SARVAM_TEMPERATURE: float = Field(default=0.3, ge=0, le=1)
    SARVAM_TIMEOUT_SECONDS: float = Field(default=60.0, gt=0)

    # Database settings
    DATABASE_URL: str = (
        f"sqlite:///{(BACKEND_ROOT / 'karya.db').as_posix()}"
    )

    # Artifact storage
    ARTIFACT_DIR: Path = BACKEND_ROOT / "storage" / "artifacts"

    # Frontend settings
    CORS_ORIGINS: list[str] = [
        "http://localhost:3000"
    ]

    # Environment configuration
    # Google OAuth configuration
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: SecretStr = SecretStr("")
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/api/v1/connections/google/callback"
    GOOGLE_TOKEN_ENCRYPTION_KEY: SecretStr = SecretStr("")
    GOOGLE_OAUTH_STATE_TTL_SECONDS: int = Field(default=600, ge=60, le=900)

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
        hide_input_in_errors=True,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
