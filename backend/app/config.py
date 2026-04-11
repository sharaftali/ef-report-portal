from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
    )

    DATABASE_URL: str = Field(default="sqlite:///./ef_portal.db")
    SECRET_KEY: str = Field(default="changeme-in-production-use-a-real-secret")
    ENVIRONMENT: str = Field(default="development")
    LOG_LEVEL: str = Field(default="INFO")
    CORS_ORIGINS: list[str] = Field(default=["http://localhost:3000", "http://localhost:5173"])
    PDF_OUTPUT_DIR: str = Field(
        default="./reports",
        description="Directory where generated PDFs are stored. Created automatically.",
    )
    CANVA_API_KEY: str = Field(
        default="",
        description="Canva API key for design export (V2 feature — leave blank to return 501).",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
