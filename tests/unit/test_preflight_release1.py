# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PREFLIGHT_PATH = REPO_ROOT / "scripts" / "preflight_release1.py"

_spec = importlib.util.spec_from_file_location("preflight_release1", PREFLIGHT_PATH)
assert _spec is not None and _spec.loader is not None
preflight = importlib.util.module_from_spec(_spec)
sys.modules["preflight_release1"] = preflight
_spec.loader.exec_module(preflight)


def test_repo_audit_passes_on_loamgrid_repository() -> None:
    checks = preflight.run_repo_audit(REPO_ROOT)
    names = {c.name for c in checks}
    assert {
        "featherweight_python_deps",
        "worker_featherweight_deps",
        "paho_mqtt_bridge_isolation",
        "mqtt_bridge_dockerfile_isolated",
        "alembic_head_0019_season_rollups",
        "cf_mqtt_relay_valid",
        "web_tailwind_v4_no_legacy_brackets",
        "web_strict_light_mode",
        "web_zero_ui_emojis",
        "notice_open_data_credits",
        "storage_adapter_r2_compat",
        "web_sw_no_api_cache",
        "github_worker_drain_workflow",
    }.issubset(names)
    failed = [c for c in checks if not c.passed]
    assert failed == [], f"Unexpected repo-audit failures: {failed}"


def test_strict_cloud_audit_passes_with_valid_cloud_env() -> None:
    valid_cloud_env = {
        "APP_ENV": "production",
        "JWT_SECRET_KEY": "a" * 48,
        "WEB_BASE_URL": "https://app.loamgrid.org",
        "API_BASE_URL": "https://api.loamgrid.org",
        "AUTH_COOKIE_SAMESITE": "none",
        "AUTH_COOKIE_SECURE": "true",
        "TRUST_PROXY_HEADERS": "true",
        "CORS_ALLOW_ORIGINS": '["https://app.loamgrid.org"]',
        "EMAIL_PROVIDER": "resend",
        "RESEND_API_KEY": "re_live_12345",
        "JOB_DISPATCH_MODE": "github_dispatch",
        "GITHUB_DISPATCH_REPO": "ombhalodiya21/LoamGrid",
        "GITHUB_DISPATCH_TOKEN": "github_pat_live_123",
        "S3_INTERNAL_ENDPOINT_URL": "https://acc123.r2.cloudflarestorage.com",
        "S3_PUBLIC_ENDPOINT_URL": "https://acc123.r2.cloudflarestorage.com",
        "S3_BUCKET": "loamgrid-prod",
    }
    checks = preflight.run_strict_cloud_audit(valid_cloud_env)
    assert all(c.passed for c in checks), [c for c in checks if not c.passed]


def test_strict_cloud_audit_catches_misconfigurations(tmp_path: Path) -> None:
    env_file = tmp_path / ".env.bad"
    env_file.write_text(
        "\n".join(
            [
                "APP_ENV=local",
                "JWT_SECRET_KEY=short",
                "WEB_BASE_URL=https://app.loamgrid.org/",
                "API_BASE_URL=https://api.loamgrid.org",
                "AUTH_COOKIE_SAMESITE=lax",
                "AUTH_COOKIE_SECURE=false",
                "TRUST_PROXY_HEADERS=false",
                "CORS_ALLOW_ORIGINS=https://other.example.com",
                "EMAIL_PROVIDER=smtp",
                "SMTP_HOST=mailpit",
                "JOB_DISPATCH_MODE=postgres_poll",
                "S3_INTERNAL_ENDPOINT_URL=http://seaweedfs:8333",
                "S3_PUBLIC_ENDPOINT_URL=http://localhost:8333",
                "S3_BUCKET=loamgrid-local",
            ]
        ),
        encoding="utf-8",
    )

    parsed = preflight.parse_env_file(env_file)
    checks = preflight.run_strict_cloud_audit(parsed)
    by_name = {c.name: c.passed for c in checks}

    assert by_name["app_env_cloud"] is False
    assert by_name["jwt_secret_strength"] is False
    assert by_name["cookie_cross_origin_readiness"] is False
    assert by_name["trust_proxy_headers"] is False
    assert by_name["cors_allow_origins_exact"] is False
    assert by_name["email_adapter_cloud"] is False
    assert by_name["job_dispatch_github"] is False
    assert by_name["s3_cloud_object_storage"] is False

    exit_code = preflight.main(
        ["--mode", "strict-cloud", "--env-file", str(env_file), "--repo-root", str(REPO_ROOT)]
    )
    assert exit_code == 1
