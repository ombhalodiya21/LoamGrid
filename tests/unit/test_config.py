# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import pytest
from pydantic import ValidationError

from loamgrid_core.config import Settings


def _base_env(**overrides: str) -> dict[str, str]:
    env = {
        "APP_ENV": "local",
        "DATABASE_URL": "postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
        "S3_INTERNAL_ENDPOINT_URL": "http://localhost:8333",
        "S3_PUBLIC_ENDPOINT_URL": "http://localhost:8333",
        "S3_ACCESS_KEY_ID": "loamgrid_local_key",
        "S3_SECRET_ACCESS_KEY": "loamgrid_local_secret",
    }
    env.update(overrides)
    return env


def test_settings_rejects_missing_required_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "DATABASE_URL",
        "S3_INTERNAL_ENDPOINT_URL",
        "S3_PUBLIC_ENDPOINT_URL",
        "S3_ACCESS_KEY_ID",
        "S3_SECRET_ACCESS_KEY",
    ):
        monkeypatch.delenv(var, raising=False)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_settings_rejects_non_psycopg_database_url() -> None:
    env = _base_env(DATABASE_URL="postgresql://user:pass@localhost:5432/loamgrid")
    with pytest.raises(ValidationError, match="postgresql\\+psycopg://"):
        Settings(_env_file=None, **env)  # type: ignore[arg-type]


def test_settings_rejects_wildcard_cors_origin() -> None:
    env = _base_env(CORS_ALLOW_ORIGINS='["*"]')
    with pytest.raises(ValidationError, match="Wildcard '\\*'"):
        Settings(_env_file=None, **env)  # type: ignore[arg-type]


def test_settings_hides_secrets_in_repr_and_summary() -> None:
    env = _base_env(
        S3_SECRET_ACCESS_KEY="super-secret-value-123",
        RESEND_API_KEY="re_secret_key_999",
        EMAIL_PROVIDER="resend",
    )
    settings = Settings(_env_file=None, **env)  # type: ignore[arg-type]

    assert "super-secret-value-123" not in repr(settings)
    assert "re_secret_key_999" not in repr(settings)
    assert "super-secret-value-123" not in str(settings.model_dump())
    summary = settings.safe_adapter_summary()
    assert summary == {
        "storage": "s3",
        "jobs": "postgres_poll",
        "raster": "webp_overlay",
        "email": "resend",
    }
    assert settings.effective_direct_database_url == env["DATABASE_URL"]


def test_settings_validates_conditional_adapter_fields() -> None:
    with pytest.raises(ValidationError, match="GITHUB_DISPATCH_REPO"):
        Settings(_env_file=None, **_base_env(JOB_DISPATCH_MODE="github_dispatch"))  # type: ignore[arg-type]

    with pytest.raises(ValidationError, match="TITILER_URL"):
        Settings(_env_file=None, **_base_env(RASTER_DELIVERY_MODE="titiler"))  # type: ignore[arg-type]

    with pytest.raises(ValidationError, match="RESEND_API_KEY"):
        Settings(_env_file=None, **_base_env(EMAIL_PROVIDER="resend"))  # type: ignore[arg-type]

    with pytest.raises(ValidationError, match="JOB_STALE_TIMEOUT_SECONDS"):
        Settings(_env_file=None, **_base_env(JOB_STALE_TIMEOUT_SECONDS="0"))  # type: ignore[arg-type]


def test_settings_enforces_jwt_secret_and_cookie_security_in_non_local_envs() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY is required"):
        Settings(_env_file=None, **_base_env(APP_ENV="production"))  # type: ignore[arg-type]

    with pytest.raises(ValidationError, match="at least 32 characters"):
        Settings(
            _env_file=None,
            **_base_env(APP_ENV="local", JWT_SECRET_KEY="too-short"),  # type: ignore[arg-type]
        )

    prod = Settings(
        _env_file=None,
        **_base_env(
            APP_ENV="production",
            JWT_SECRET_KEY="prod-secret-key-at-least-thirty-two-characters-long",
            AUTH_COOKIE_SECURE="false",
        ),  # type: ignore[arg-type]
    )
    assert prod.AUTH_COOKIE_SECURE is True

    with pytest.raises(ValidationError, match="AUTH_COOKIE_SECURE must be True"):
        Settings(
            _env_file=None,
            **_base_env(
                APP_ENV="local",
                AUTH_COOKIE_SAMESITE="none",
                AUTH_COOKIE_SECURE="false",
            ),  # type: ignore[arg-type]
        )

    none_secure = Settings(
        _env_file=None,
        **_base_env(
            APP_ENV="local",
            AUTH_COOKIE_SAMESITE="none",
            AUTH_COOKIE_SECURE="true",
        ),  # type: ignore[arg-type]
    )
    assert none_secure.AUTH_COOKIE_SECURE is True


def test_settings_normalizes_cors_origins_and_defaults_trust_proxy_false() -> None:
    settings = Settings(
        _env_file=None,
        **_base_env(
            CORS_ALLOW_ORIGINS="https://app.loamgrid.org/, http://localhost:3000///",
        ),  # type: ignore[arg-type]
    )
    assert settings.CORS_ALLOW_ORIGINS == [
        "https://app.loamgrid.org",
        "http://localhost:3000",
    ]
    assert settings.TRUST_PROXY_HEADERS is False


def test_settings_validates_farm_quota_defaults_and_area_invariant() -> None:
    defaults = Settings(_env_file=None, **_base_env())  # type: ignore[arg-type]
    assert defaults.FARM_INVITATION_TTL_DAYS == 7
    assert defaults.DEFAULT_MAX_PARCELS_PER_FARM == 25
    assert defaults.DEFAULT_MAX_PARCEL_AREA_HA == 2500.0
    assert defaults.DEFAULT_MAX_TOTAL_AREA_HA == 10000.0
    assert defaults.DEFAULT_MAX_DAILY_STAC_JOBS == 20
    assert defaults.DEFAULT_MAX_STORAGE_MB == 250

    with pytest.raises(ValidationError, match="DEFAULT_MAX_TOTAL_AREA_HA"):
        Settings(
            _env_file=None,
            **_base_env(
                DEFAULT_MAX_PARCEL_AREA_HA="5000.0",
                DEFAULT_MAX_TOTAL_AREA_HA="1000.0",
            ),  # type: ignore[arg-type]
        )
