# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AppEnv = Literal["local", "staging", "production"]
JobDispatchMode = Literal["postgres_poll", "github_dispatch"]
RasterDeliveryMode = Literal["webp_overlay", "titiler"]
EmailProvider = Literal["smtp", "resend"]


class Settings(BaseSettings):
    """Fail-fast typed application configuration validated at startup."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    APP_ENV: AppEnv = "local"
    APP_VERSION: str = "0.2.0"
    LOG_LEVEL: str = "INFO"

    DATABASE_URL: str
    DATABASE_DIRECT_URL: str | None = None

    S3_INTERNAL_ENDPOINT_URL: str
    S3_PUBLIC_ENDPOINT_URL: str
    S3_REGION: str = "us-east-1"
    S3_BUCKET: str = "loamgrid-local"
    S3_ACCESS_KEY_ID: SecretStr
    S3_SECRET_ACCESS_KEY: SecretStr
    S3_FORCE_PATH_STYLE: bool = True

    JOB_DISPATCH_MODE: JobDispatchMode = "postgres_poll"
    JOB_STALE_TIMEOUT_SECONDS: int = Field(default=600, ge=1)
    GITHUB_DISPATCH_REPO: str | None = None
    GITHUB_DISPATCH_TOKEN: SecretStr | None = None

    RASTER_DELIVERY_MODE: RasterDeliveryMode = "webp_overlay"
    TITILER_URL: str | None = None

    EMAIL_PROVIDER: EmailProvider = "smtp"
    SMTP_HOST: str = "localhost"
    SMTP_PORT: int = 1025
    SMTP_USER: str | None = None
    SMTP_PASSWORD: SecretStr | None = None
    SMTP_USE_TLS: bool = False
    EMAIL_FROM: str = "noreply@loamgrid.local"
    RESEND_API_KEY: SecretStr | None = None

    CORS_ALLOW_ORIGINS: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    @field_validator("DATABASE_URL", "DATABASE_DIRECT_URL")
    @classmethod
    def _validate_psycopg_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.startswith("postgresql+psycopg://"):
            raise ValueError("Database URL must use the 'postgresql+psycopg://' driver scheme.")
        return value

    @field_validator("S3_INTERNAL_ENDPOINT_URL", "S3_PUBLIC_ENDPOINT_URL")
    @classmethod
    def _validate_http_url(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("S3 endpoint URL must start with http:// or https://.")
        return value.rstrip("/")

    @field_validator("CORS_ALLOW_ORIGINS", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: object) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ALLOW_ORIGINS JSON must be a list of origins.")
                origins = [str(item).strip() for item in parsed if str(item).strip()]
            else:
                origins = [part.strip() for part in stripped.split(",") if part.strip()]
        elif isinstance(value, list):
            origins = [str(item).strip() for item in value if str(item).strip()]
        else:
            raise ValueError("CORS_ALLOW_ORIGINS must be a list or comma-separated string.")

        if not origins:
            raise ValueError("CORS_ALLOW_ORIGINS must contain at least one explicit origin.")
        if any(origin == "*" for origin in origins):
            raise ValueError("Wildcard '*' is forbidden in CORS_ALLOW_ORIGINS.")
        return origins

    @model_validator(mode="after")
    def _validate_adapter_requirements(self) -> Settings:
        if self.JOB_DISPATCH_MODE == "github_dispatch" and (
            not self.GITHUB_DISPATCH_REPO or not self.GITHUB_DISPATCH_TOKEN
        ):
            raise ValueError(
                "GITHUB_DISPATCH_REPO and GITHUB_DISPATCH_TOKEN are required when "
                "JOB_DISPATCH_MODE='github_dispatch'."
            )
        if self.RASTER_DELIVERY_MODE == "titiler" and not self.TITILER_URL:
            raise ValueError("TITILER_URL is required when RASTER_DELIVERY_MODE='titiler'.")
        if self.EMAIL_PROVIDER == "resend" and not self.RESEND_API_KEY:
            raise ValueError("RESEND_API_KEY is required when EMAIL_PROVIDER='resend'.")
        return self

    @property
    def effective_direct_database_url(self) -> str:
        """Return direct database URL for migrations, falling back to DATABASE_URL."""
        return self.DATABASE_DIRECT_URL or self.DATABASE_URL

    def safe_adapter_summary(self) -> dict[str, str]:
        """Return non-secret active adapter mode identifiers for diagnostics."""
        return {
            "storage": "s3",
            "jobs": self.JOB_DISPATCH_MODE,
            "raster": self.RASTER_DELIVERY_MODE,
            "email": self.EMAIL_PROVIDER,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached startup-validated application settings."""
    return Settings()
