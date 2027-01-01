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
CookieSameSite = Literal["lax", "none", "strict"]

LOCAL_DEV_JWT_SECRET = "loamgrid-local-dev-jwt-secret-key-min-32-chars-change-in-prod"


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
    EMAIL_ADAPTER: str | None = None
    SMTP_HOST: str = "localhost"
    SMTP_PORT: int = 1025
    SMTP_USER: str | None = None
    SMTP_PASSWORD: SecretStr | None = None
    SMTP_USE_TLS: bool = False
    EMAIL_FROM: str = "noreply@loamgrid.local"
    RESEND_API_KEY: SecretStr | None = None
    DIGEST_MAX_PER_DRAIN: int = Field(default=25, ge=1, le=500)

    JWT_SECRET_KEY: SecretStr | None = None
    JWT_ACCESS_TTL_MINUTES: int = Field(default=15, ge=1, le=1440)
    REFRESH_TOKEN_TTL_DAYS: int = Field(default=14, ge=1, le=90)
    EMAIL_VERIFY_TTL_HOURS: int = Field(default=24, ge=1, le=168)
    PASSWORD_RESET_TTL_MINUTES: int = Field(default=60, ge=5, le=1440)
    WEB_BASE_URL: str = "http://localhost:3000"
    AUTH_COOKIE_NAME: str = "loamgrid_refresh"
    AUTH_COOKIE_SAMESITE: CookieSameSite = "lax"
    AUTH_COOKIE_SECURE: bool = False
    AUTH_COOKIE_DOMAIN: str | None = None
    TRUST_PROXY_HEADERS: bool = False

    FARM_INVITATION_TTL_DAYS: int = Field(default=7, ge=1, le=90)
    DEFAULT_MAX_PARCELS_PER_FARM: int = Field(default=25, ge=1)
    DEFAULT_MAX_PARCEL_AREA_HA: float = Field(default=2500.0, gt=0.0)
    DEFAULT_MAX_TOTAL_AREA_HA: float = Field(default=10000.0, gt=0.0)
    DEFAULT_MAX_DAILY_STAC_JOBS: int = Field(default=20, ge=1)
    DEFAULT_MAX_STORAGE_MB: int = Field(default=250, ge=1)

    SAT_MIN_VALID_PIXEL_FRACTION: float = Field(default=0.50, ge=0.05, le=1.0)
    SAT_MAX_SCENES_PER_SYNC: int = Field(default=6, ge=1, le=20)
    SAT_LOOKBACK_DAYS: int = Field(default=45, ge=1, le=180)
    SAT_MAX_STAC_CLOUD_PCT: float = Field(default=80.0, ge=0.0, le=100.0)

    EXPORT_RETENTION_DAYS: int = Field(default=7, ge=1, le=90)
    EXPORT_MAX_PARCELS_PER_BUNDLE: int = Field(default=25, ge=1, le=250)
    EXPORT_MAX_UNCOMPRESSED_MB: int = Field(default=25, ge=1, le=250)
    EXPORT_MAX_ROWS_PER_DOMAIN: int = Field(default=50_000, ge=1, le=500_000)

    ATTACHMENT_MAX_BYTES: int = Field(default=10_485_760, ge=1024, le=104_857_600)
    ATTACHMENT_MAX_PER_EVENT: int = Field(default=5, ge=1, le=20)
    ATTACHMENT_PRESIGN_PUT_TTL_SECONDS: int = Field(default=300, ge=30, le=3600)
    ATTACHMENT_STAGING_TTL_HOURS: int = Field(default=24, ge=1, le=168)

    MQTT_WEBHOOK_SECRET: SecretStr | None = None
    MQTT_HMAC_SECRET: SecretStr | None = None
    MQTT_REQUIRE_DEVICE_SECRET: bool = True
    MQTT_WEBHOOK_MAX_BYTES: int = Field(default=65_536, ge=1024, le=1_048_576)
    MQTT_WEBHOOK_REPLAY_WINDOW_SECONDS: int = Field(default=300, ge=30, le=3600)
    MQTT_LOG_RETENTION_DAYS: int = Field(default=7, ge=1, le=90)

    BENCHMARK_REOPTIN_COOLDOWN_HOURS: int = Field(default=24, ge=0, le=720)

    CORS_ALLOW_ORIGINS: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    @field_validator("DATABASE_URL", "DATABASE_DIRECT_URL")
    @classmethod
    def _validate_psycopg_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.startswith("postgresql+psycopg://"):
            raise ValueError("Database URL must use the 'postgresql+psycopg://' driver scheme.")
        return value

    @field_validator("S3_INTERNAL_ENDPOINT_URL", "S3_PUBLIC_ENDPOINT_URL", "WEB_BASE_URL")
    @classmethod
    def _validate_http_url(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("URL must start with http:// or https://.")
        return value.rstrip("/")

    @field_validator("AUTH_COOKIE_DOMAIN", mode="before")
    @classmethod
    def _normalize_cookie_domain(cls, value: object) -> str | None:
        if value is None:
            return None
        stripped = str(value).strip()
        return stripped or None

    @field_validator("MQTT_WEBHOOK_SECRET", "MQTT_HMAC_SECRET", mode="before")
    @classmethod
    def _normalize_optional_mqtt_secret(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator("CORS_ALLOW_ORIGINS", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: object) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ALLOW_ORIGINS JSON must be a list of origins.")
                raw_origins = [str(item).strip() for item in parsed]
            else:
                raw_origins = [part.strip() for part in stripped.split(",")]
        elif isinstance(value, list):
            raw_origins = [str(item).strip() for item in value]
        else:
            raise ValueError("CORS_ALLOW_ORIGINS must be a list or comma-separated string.")

        origins = [origin.rstrip("/") for origin in raw_origins if origin.rstrip("/")]
        if not origins:
            raise ValueError("CORS_ALLOW_ORIGINS must contain at least one explicit origin.")
        if any(origin == "*" for origin in origins):
            raise ValueError("Wildcard '*' is forbidden in CORS_ALLOW_ORIGINS.")
        return origins

    @model_validator(mode="after")
    def _validate_adapter_and_auth_requirements(self) -> Settings:
        if (
            "EMAIL_PROVIDER" not in self.model_fields_set
            and self.EMAIL_ADAPTER in ("smtp", "resend")
        ):
            self.EMAIL_PROVIDER = self.EMAIL_ADAPTER  # type: ignore[assignment]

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

        if self.JWT_SECRET_KEY is None:
            if self.APP_ENV == "local":
                self.JWT_SECRET_KEY = SecretStr(LOCAL_DEV_JWT_SECRET)
            else:
                raise ValueError(
                    "JWT_SECRET_KEY is required when APP_ENV is 'staging' or 'production'."
                )
        elif len(self.JWT_SECRET_KEY.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters.")

        if self.AUTH_COOKIE_SAMESITE == "none" and not self.AUTH_COOKIE_SECURE:
            raise ValueError(
                "AUTH_COOKIE_SECURE must be True when AUTH_COOKIE_SAMESITE='none'."
            )

        if self.APP_ENV != "local":
            self.AUTH_COOKIE_SECURE = True

        if self.DEFAULT_MAX_TOTAL_AREA_HA < self.DEFAULT_MAX_PARCEL_AREA_HA:
            raise ValueError(
                "DEFAULT_MAX_TOTAL_AREA_HA must be greater than or equal to "
                "DEFAULT_MAX_PARCEL_AREA_HA."
            )

        return self

    @property
    def effective_jwt_secret(self) -> str:
        """Return validated JWT HS256 signing secret."""
        if self.JWT_SECRET_KEY is None:
            raise ValueError("JWT_SECRET_KEY is not configured.")
        return self.JWT_SECRET_KEY.get_secret_value()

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
