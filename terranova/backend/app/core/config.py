"""Application settings, loaded from environment variables.

Single Settings class; everything else imports from here.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Service
    env: Literal["local", "dev", "staging", "prod", "test"] = "local"
    log_level: str = "INFO"
    sentry_dsn: str | None = None

    # Database
    database_url: str = (
        "postgresql+asyncpg://terranova:terranova@localhost:5432/terranova"
    )

    # CORS — comma-separated list of allowed origins
    cors_origins: str = "http://localhost:3000"

    # Auth (Clerk)
    clerk_issuer: str = ""
    clerk_jwks_url: str = ""
    clerk_audience: str = ""
    auth_dev_bypass: bool = False

    # Storage (S3 / MinIO)
    s3_endpoint: str = ""
    s3_region: str = "us-east-1"
    s3_bucket: str = ""
    s3_access_key: str = ""
    s3_secret_key: str = ""

    # Feedback widget → Slack incoming webhook (optional).
    slack_feedback_webhook_url: str = ""

    @property
    def is_local(self) -> bool:
        return self.env in ("local", "dev", "test")

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
