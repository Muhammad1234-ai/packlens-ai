from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "PackLens AI"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_timezone: str = "Asia/Tashkent"

    database_url: str

    gemini_api_key: str
    gemini_model: str
    gemini_fallback_model: str | None = None
    gemini_timeout_seconds: float = Field(default=30.0, gt=0)

    # Media xavfsizligi va xarajat limitlari
    max_image_bytes: int = Field(default=10 * 1024 * 1024, gt=0)  # 10 MB
    max_video_bytes: int = Field(default=30 * 1024 * 1024, gt=0)  # 30 MB
    max_image_dimension: int = Field(default=1600, gt=0)
    max_upload_pixels: int = Field(default=40_000_000, gt=0)
    max_video_duration_seconds: float = Field(default=45.0, gt=0)
    max_video_frames: int = Field(default=10, ge=1, le=20)
    upload_tmp_dir: str = "tmp"

    @field_validator("database_url")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        """Ensure SQLAlchemy uses psycopg v3 instead of defaulting to psycopg2."""
        url = value.strip()
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://") :]
        return url

    @field_validator("gemini_fallback_model")
    @classmethod
    def empty_str_to_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


@lru_cache
def get_settings() -> Settings:
    return Settings()