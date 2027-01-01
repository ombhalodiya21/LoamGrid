# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

BANNED_HEAVY_DEPS: frozenset[str] = frozenset(
    {
        "rasterio",
        "numpy",
        "pillow",
        "pyproj",
        "pyshp",
        "geopandas",
        "shapely",
        "pandas",
        "lxml",
        "paho-mqtt",
        "scipy",
        "scikit-learn",
    }
)

BANNED_WORKER_DEPS: frozenset[str] = frozenset(
    {
        "scikit-learn",
        "scipy",
        "shapely",
        "geopandas",
        "pandas",
        "lxml",
        "paho-mqtt",
    }
)

REQUIRED_NOTICE_PROVIDERS: tuple[tuple[str, str], ...] = (
    ("Copernicus", "Copernicus Sentinel-2"),
    ("Open-Meteo", "Open-Meteo"),
    ("NASA POWER", "NASA POWER"),
    ("ISRIC", "ISRIC SoilGrids v2.0"),
    ("OpenStreetMap", "OpenStreetMap"),
)

KNOWN_DEV_JWT_SECRETS: frozenset[str] = frozenset(
    {
        "loamgrid-local-dev-jwt-secret-key-min-32-chars-change-in-prod",
        "replace-with-64-char-cryptographically-random-secret",
        "changeme",
        "dev-secret",
    }
)

_LOCAL_HOST_FRAGMENTS = ("localhost", "127.0.0.1", "0.0.0.0", "seaweedfs", "mailpit")
_TAILWIND_V3_BRACKET_RE = re.compile(r"\[var\(--lg-")
_DARK_CLASS_RE = re.compile(r"""(?:^|["'`\s])dark:[A-Za-z0-9_:/\[\]-]+""")
_UI_EMOJI_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u23E9-\u23FA\u25AA-\u25FE\u2B50\u2B55]"
)


@dataclass(frozen=True, slots=True)
class PreflightCheck:
    name: str
    passed: bool
    detail: str


def parse_env_file(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE pairs from a .env file without external dependencies."""
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, raw_val = line.split("=", 1)
        key = key.strip()
        val = raw_val.strip()
        if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
            val = val[1:-1]
        values[key] = val
    return values


def _extract_pkg_name(dep_spec: str) -> str:
    return re.split(r"[<>=!~;\[\s]", dep_spec.strip(), maxsplit=1)[0].strip().lower()


def _parse_cors_origins(raw: str) -> list[str]:
    stripped = raw.strip()
    if not stripped:
        return []
    if stripped.startswith("["):
        parsed = json.loads(stripped)
        if not isinstance(parsed, list):
            return []
        return [str(item).strip() for item in parsed if str(item).strip()]
    return [part.strip() for part in stripped.split(",") if part.strip()]


def _registrable_origin(url: str) -> tuple[str, str, int | None]:
    parsed = urlparse(url.strip())
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    port = parsed.port
    if port is None:
        port = 443 if scheme == "https" else 80 if scheme == "http" else None
    return scheme, host, port


def run_repo_audit(repo_root: Path) -> list[PreflightCheck]:
    """Audit repository invariants runnable in CI without cloud secrets."""
    checks: list[PreflightCheck] = []

    # 1. Featherweight core & api dependencies
    pyproject_paths = (
        repo_root / "packages" / "loamgrid_core" / "pyproject.toml",
        repo_root / "apps" / "api" / "pyproject.toml",
    )
    found_banned: list[str] = []
    for pyproject in pyproject_paths:
        if not pyproject.is_file():
            checks.append(
                PreflightCheck(
                    name=f"pyproject:{pyproject.relative_to(repo_root).as_posix()}",
                    passed=False,
                    detail="File not found.",
                )
            )
            continue
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        deps = [str(d) for d in data.get("project", {}).get("dependencies", [])]
        for dep in deps:
            pkg = _extract_pkg_name(dep)
            if pkg in BANNED_HEAVY_DEPS:
                found_banned.append(f"{pyproject.name}:{pkg}")

    checks.append(
        PreflightCheck(
            name="featherweight_python_deps",
            passed=len(found_banned) == 0,
            detail=(
                "Zero banned raster/dataframe packages in core or api."
                if not found_banned
                else f"Banned packages detected: {', '.join(found_banned)}"
            ),
        )
    )

    # 1b. Worker dependency isolation (pure-NumPy zoning, zero sklearn/scipy/shapely/geopandas/pandas/paho-mqtt)
    worker_pyproject = repo_root / "apps" / "worker" / "pyproject.toml"
    worker_banned: list[str] = []
    if worker_pyproject.is_file():
        w_data = tomllib.loads(worker_pyproject.read_text(encoding="utf-8"))
        w_deps = [str(d) for d in w_data.get("project", {}).get("dependencies", [])]
        for dep in w_deps:
            pkg = _extract_pkg_name(dep)
            if pkg in BANNED_WORKER_DEPS:
                worker_banned.append(pkg)
        checks.append(
            PreflightCheck(
                name="worker_featherweight_deps",
                passed=len(worker_banned) == 0,
                detail=(
                    "Zero banned ML/GIS/MQTT bloat packages (scikit-learn/scipy/shapely/geopandas/pandas/paho-mqtt) in worker."
                    if not worker_banned
                    else f"Banned worker packages detected: {', '.join(worker_banned)}"
                ),
            )
        )
    else:
        checks.append(
            PreflightCheck(
                name="worker_featherweight_deps",
                passed=False,
                detail="apps/worker/pyproject.toml not found.",
            )
        )

    # 1c. Explicit paho-mqtt isolation (allowed ONLY in infra/mqtt-bridge/)
    paho_offenders: list[str] = []
    for pyproj in (
        repo_root / "packages" / "loamgrid_core" / "pyproject.toml",
        repo_root / "apps" / "api" / "pyproject.toml",
        repo_root / "apps" / "worker" / "pyproject.toml",
    ):
        if pyproj.is_file():
            pdata = tomllib.loads(pyproj.read_text(encoding="utf-8"))
            pdeps = [_extract_pkg_name(str(d)) for d in pdata.get("project", {}).get("dependencies", [])]
            if "paho-mqtt" in pdeps:
                paho_offenders.append(pyproj.relative_to(repo_root).as_posix())
    checks.append(
        PreflightCheck(
            name="paho_mqtt_bridge_isolation",
            passed=len(paho_offenders) == 0,
            detail=(
                "paho-mqtt strictly isolated to infra/mqtt-bridge/ (absent from core, api, and worker)."
                if not paho_offenders
                else f"paho-mqtt forbidden outside infra/mqtt-bridge/: {', '.join(paho_offenders)}"
            ),
        )
    )

    # 1d. Isolated dev-only paho-mqtt inside infra/mqtt-bridge/Dockerfile
    mqtt_dockerfile = repo_root / "infra" / "mqtt-bridge" / "Dockerfile"
    if mqtt_dockerfile.is_file():
        df_text = mqtt_dockerfile.read_text(encoding="utf-8")
        has_paho = "paho-mqtt" in df_text
        checks.append(
            PreflightCheck(
                name="mqtt_bridge_dockerfile_isolated",
                passed=has_paho,
                detail=(
                    "infra/mqtt-bridge/Dockerfile exists with isolated dev-only paho-mqtt."
                    if has_paho
                    else "infra/mqtt-bridge/Dockerfile missing paho-mqtt."
                ),
            )
        )
    else:
        checks.append(
            PreflightCheck(
                name="mqtt_bridge_dockerfile_isolated",
                passed=False,
                detail="infra/mqtt-bridge/Dockerfile not found.",
            )
        )

    # 1e. Alembic head reaches 0019_season_rollups.py in a single linear chain
    versions_dir = repo_root / "apps" / "api" / "alembic" / "versions"
    if versions_dir.is_dir():
        rev_map: dict[str, str | None] = {}
        for mig_file in sorted(versions_dir.glob("*.py")):
            mig_text = mig_file.read_text(encoding="utf-8")
            rev_m = re.search(r'^revision\s*=\s*["\']([^"\']+)["\']', mig_text, re.MULTILINE)
            down_m = re.search(
                r'^down_revision\s*=\s*(?:None|["\']([^"\']+)["\'])', mig_text, re.MULTILINE
            )
            if rev_m:
                rev_map[rev_m.group(1)] = down_m.group(1) if down_m else None
        referenced_downs = {d for d in rev_map.values() if d is not None}
        heads = [r for r in rev_map if r not in referenced_downs]
        mig_0019_exists = (versions_dir / "0019_season_rollups.py").is_file()
        head_ok = mig_0019_exists and heads == ["0019_season_rollups"]
        checks.append(
            PreflightCheck(
                name="alembic_head_0019_season_rollups",
                passed=head_ok,
                detail=(
                    f"Alembic single head verified at 0019_season_rollups ({len(rev_map)} revisions)."
                    if head_ok
                    else f"Unexpected Alembic heads={heads}, 0019_exists={mig_0019_exists}."
                ),
            )
        )
    else:
        checks.append(
            PreflightCheck(
                name="alembic_head_0019_season_rollups",
                passed=False,
                detail="apps/api/alembic/versions directory not found.",
            )
        )

    # 1f. Cloudflare MQTT cold-wake relay valid
    cf_dir = repo_root / "infra" / "cf-mqtt-relay"
    cf_worker = cf_dir / "worker.js"
    cf_wrangler = cf_dir / "wrangler.jsonc"
    if cf_worker.is_file() and cf_wrangler.is_file():
        worker_text = cf_worker.read_text(encoding="utf-8")
        wrangler_lines = [
            ln for ln in cf_wrangler.read_text(encoding="utf-8").splitlines()
            if not ln.lstrip().startswith("//")
        ]
        try:
            wrangler_cfg = json.loads("\n".join(wrangler_lines))
            wrangler_ok = (
                isinstance(wrangler_cfg, dict)
                and wrangler_cfg.get("main") == "worker.js"
                and bool(wrangler_cfg.get("name"))
                and bool(wrangler_cfg.get("compatibility_date"))
            )
        except json.JSONDecodeError:
            wrangler_ok = False
        worker_ok = "export default" in worker_text and "/api/v1/telemetry/mqtt-webhook" in worker_text
        cf_ok = wrangler_ok and worker_ok
        checks.append(
            PreflightCheck(
                name="cf_mqtt_relay_valid",
                passed=cf_ok,
                detail=(
                    "infra/cf-mqtt-relay/worker.js and wrangler.jsonc exist and are valid."
                    if cf_ok
                    else f"cf-mqtt-relay invalid (wrangler_ok={wrangler_ok}, worker_ok={worker_ok})."
                ),
            )
        )
    else:
        checks.append(
            PreflightCheck(
                name="cf_mqtt_relay_valid",
                passed=False,
                detail="infra/cf-mqtt-relay/worker.js or wrangler.jsonc not found.",
            )
        )
    # 2. Frontend daylight-only, Tailwind v4 syntax & zero-emoji check
    web_src = repo_root / "apps" / "web" / "src"
    legacy_bracket_hits: list[str] = []
    dark_class_hits: list[str] = []
    emoji_hits: list[str] = []
    if web_src.is_dir():
        for file_path in sorted(web_src.rglob("*")):
            if not file_path.is_file():
                continue
            if "__tests__" in file_path.parts:
                continue
            if file_path.suffix not in {".ts", ".tsx", ".css"}:
                continue
            text = file_path.read_text(encoding="utf-8")
            rel = file_path.relative_to(repo_root).as_posix()
            if _TAILWIND_V3_BRACKET_RE.search(text):
                legacy_bracket_hits.append(rel)
            if _DARK_CLASS_RE.search(text) or "prefers-color-scheme: dark" in text.lower():
                dark_class_hits.append(rel)
            if _UI_EMOJI_RE.search(text):
                emoji_hits.append(rel)
        checks.append(
            PreflightCheck(
                name="web_tailwind_v4_no_legacy_brackets",
                passed=len(legacy_bracket_hits) == 0,
                detail=(
                    "Zero legacy [var(--lg- classes in apps/web/src."
                    if not legacy_bracket_hits
                    else f"Found [var(--lg- in: {', '.join(legacy_bracket_hits)}"
                ),
            )
        )
        checks.append(
            PreflightCheck(
                name="web_strict_light_mode",
                passed=len(dark_class_hits) == 0,
                detail=(
                    "Zero dark: classes or dark media queries in apps/web/src."
                    if not dark_class_hits
                    else f"Found dark-mode rules in: {', '.join(dark_class_hits)}"
                ),
            )
        )
        checks.append(
            PreflightCheck(
                name="web_zero_ui_emojis",
                passed=len(emoji_hits) == 0,
                detail=(
                    "Zero UI emojis in apps/web/src."
                    if not emoji_hits
                    else f"Found UI emojis in: {', '.join(emoji_hits)}"
                ),
            )
        )
    else:
        checks.append(
            PreflightCheck(
                name="web_src_present",
                passed=False,
                detail="apps/web/src directory not found.",
            )
        )

    # 3. NOTICE required open-data credits
    notice_path = repo_root / "NOTICE"
    if notice_path.is_file():
        notice_text = notice_path.read_text(encoding="utf-8")
        missing_credits = [
            label
            for token, label in REQUIRED_NOTICE_PROVIDERS
            if token.lower() not in notice_text.lower()
        ]
        checks.append(
            PreflightCheck(
                name="notice_open_data_credits",
                passed=len(missing_credits) == 0,
                detail=(
                    "All required open-data attributions present in NOTICE."
                    if not missing_credits
                    else f"Missing NOTICE attributions: {', '.join(missing_credits)}"
                ),
            )
        )
    else:
        checks.append(
            PreflightCheck(
                name="notice_open_data_credits",
                passed=False,
                detail="NOTICE file not found.",
            )
        )

    # 4. StorageAdapter path-style, zero x-amz-acl, and CORS PUT support
    storage_path = (
        repo_root / "packages" / "loamgrid_core" / "src" / "loamgrid_core" / "adapters" / "storage.py"
    )
    if storage_path.is_file():
        raw_storage = storage_path.read_text(encoding="utf-8")
        code_lines = "\n".join(
            line for line in raw_storage.splitlines() if not line.lstrip().startswith("#")
        )
        has_path_style = (
            '"addressing_style": "path"' in code_lines
            or "'addressing_style': 'path'" in code_lines
        )
        has_acl = "x-amz-acl" in code_lines.lower() or '"acl"' in code_lines.lower()
        cors_match = re.search(r'"AllowedMethods"\s*:\s*\[([^\]]*)\]', code_lines)
        cors_methods = cors_match.group(1) if cors_match else ""
        has_cors_get = '"GET"' in cors_methods or "'GET'" in cors_methods
        has_cors_head = '"HEAD"' in cors_methods or "'HEAD'" in cors_methods
        has_cors_put = '"PUT"' in cors_methods or "'PUT'" in cors_methods
        storage_ok = has_path_style and not has_acl and has_cors_get and has_cors_head and has_cors_put
        checks.append(
            PreflightCheck(
                name="storage_adapter_r2_compat",
                passed=storage_ok,
                detail=(
                    "StorageAdapter enforces path-style addressing, zero x-amz-acl, and GET/HEAD/PUT in CORS."
                    if storage_ok
                    else (
                        f"StorageAdapter check failed (path_style={has_path_style}, "
                        f"has_acl={has_acl}, cors_get={has_cors_get}, cors_head={has_cors_head}, cors_put={has_cors_put})."
                    )
                ),
            )
        )
    else:
        checks.append(
            PreflightCheck(
                name="storage_adapter_r2_compat",
                passed=False,
                detail="StorageAdapter source file not found.",
            )
        )

    # 5. Service Worker present & never caches /api/v1/*
    sw_path = repo_root / "apps" / "web" / "public" / "sw.js"
    if sw_path.is_file():
        sw_text = sw_path.read_text(encoding="utf-8")
        bypasses_api = (
            'url.pathname.startsWith("/api/")' in sw_text
            and "if (isBypassedSecurityUrl(url)) return;" in sw_text
        )
        checks.append(
            PreflightCheck(
                name="web_sw_no_api_cache",
                passed=bypasses_api,
                detail=(
                    "apps/web/public/sw.js exists and bypasses /api/ routes before caching."
                    if bypasses_api
                    else "apps/web/public/sw.js must bypass /api/ routes before caching."
                ),
            )
        )
    else:
        checks.append(
            PreflightCheck(
                name="web_sw_no_api_cache",
                passed=False,
                detail="apps/web/public/sw.js not found.",
            )
        )

    # 6. GitHub Actions worker-drain workflow syntax & email env passthrough
    wf_path = repo_root / ".github" / "workflows" / "worker-drain.yml"
    if wf_path.is_file():
        wf_text = wf_path.read_text(encoding="utf-8")
        yaml_valid = True
        yaml_err = ""
        try:
            import yaml  # type: ignore[import-untyped]

            parsed_wf = yaml.safe_load(wf_text)
            if not isinstance(parsed_wf, dict) or "jobs" not in parsed_wf:
                yaml_valid = False
                yaml_err = "Missing top-level 'jobs' mapping."
        except ImportError:
            yaml_valid = ("name:" in wf_text) and ("jobs:" in wf_text) and ("steps:" in wf_text)
            if not yaml_valid:
                yaml_err = "Missing required workflow keys."
        except Exception as exc:  # noqa: BLE001
            yaml_valid = False
            yaml_err = str(exc)

        required_env_keys = ("EMAIL_ADAPTER:", "RESEND_API_KEY:", "EMAIL_FROM:", "WEB_BASE_URL:")
        missing_env_keys = [k[:-1] for k in required_env_keys if k not in wf_text]
        wf_ok = yaml_valid and len(missing_env_keys) == 0
        checks.append(
            PreflightCheck(
                name="github_worker_drain_workflow",
                passed=wf_ok,
                detail=(
                    ".github/workflows/worker-drain.yml valid with email env passthrough."
                    if wf_ok
                    else (
                        f"worker-drain.yml invalid (yaml_valid={yaml_valid} {yaml_err}, "
                        f"missing_env={missing_env_keys})."
                    )
                ),
            )
        )
    else:
        checks.append(
            PreflightCheck(
                name="github_worker_drain_workflow",
                passed=False,
                detail=".github/workflows/worker-drain.yml not found.",
            )
        )

    return checks


def run_strict_cloud_audit(env: Mapping[str, str]) -> list[PreflightCheck]:
    """Validate Release 1 production/$0 cloud deployment invariants from environment mapping."""
    checks: list[PreflightCheck] = []

    app_env = env.get("APP_ENV", "").strip().lower()
    checks.append(
        PreflightCheck(
            name="app_env_cloud",
            passed=app_env in {"staging", "production"},
            detail=f"APP_ENV={app_env!r} (must be 'staging' or 'production').",
        )
    )

    jwt_secret = env.get("JWT_SECRET_KEY", "").strip()
    jwt_lower = jwt_secret.lower()
    jwt_is_placeholder = (
        not jwt_secret
        or jwt_secret in KNOWN_DEV_JWT_SECRETS
        or "replace" in jwt_lower
        or "changeme" in jwt_lower
        or "local-dev" in jwt_lower
    )
    checks.append(
        PreflightCheck(
            name="jwt_secret_strength",
            passed=len(jwt_secret) >= 32 and not jwt_is_placeholder,
            detail=(
                "JWT_SECRET_KEY configured (>= 32 chars, non-placeholder)."
                if len(jwt_secret) >= 32 and not jwt_is_placeholder
                else "JWT_SECRET_KEY must be >= 32 chars and not a dev/placeholder secret."
            ),
        )
    )

    web_base_raw = env.get("WEB_BASE_URL", "").strip()
    api_base_raw = (env.get("API_BASE_URL") or env.get("NEXT_PUBLIC_API_BASE_URL") or "").strip()
    samesite = env.get("AUTH_COOKIE_SAMESITE", "").strip().lower()
    cookie_secure = env.get("AUTH_COOKIE_SECURE", "").strip().lower()

    web_origin = _registrable_origin(web_base_raw) if web_base_raw else ("", "", None)
    api_origin = _registrable_origin(api_base_raw) if api_base_raw else ("", "", None)
    cross_origin = bool(web_base_raw and api_base_raw and web_origin != api_origin)
    if cross_origin:
        cookie_ok = samesite == "none" and cookie_secure == "true"
        cookie_detail = (
            "Cross-origin deployment has AUTH_COOKIE_SAMESITE=none and AUTH_COOKIE_SECURE=true."
            if cookie_ok
            else (
                f"Cross-origin WEB_BASE_URL ({web_base_raw}) vs API_BASE_URL ({api_base_raw}) "
                f"requires AUTH_COOKIE_SAMESITE=none and AUTH_COOKIE_SECURE=true "
                f"(got samesite={samesite!r}, secure={cookie_secure!r})."
            )
        )
    else:
        cookie_ok = cookie_secure == "true" and bool(web_base_raw)
        cookie_detail = (
            "Same-origin cloud deployment has AUTH_COOKIE_SECURE=true."
            if cookie_ok
            else f"Cloud deployment requires WEB_BASE_URL and AUTH_COOKIE_SECURE=true (got secure={cookie_secure!r})."
        )
    checks.append(PreflightCheck(name="cookie_cross_origin_readiness", passed=cookie_ok, detail=cookie_detail))

    trust_proxy = env.get("TRUST_PROXY_HEADERS", "").strip().lower()
    checks.append(
        PreflightCheck(
            name="trust_proxy_headers",
            passed=trust_proxy == "true",
            detail=f"TRUST_PROXY_HEADERS={trust_proxy!r} (must be 'true' behind reverse proxy).",
        )
    )

    cors_raw = env.get("CORS_ALLOW_ORIGINS", "")
    try:
        cors_origins = _parse_cors_origins(cors_raw)
    except json.JSONDecodeError:
        cors_origins = []
    has_wildcard = any(o == "*" for o in cors_origins)
    has_trailing_slash = any(o.endswith("/") for o in cors_origins)
    web_no_slash = web_base_raw.rstrip("/")
    cors_ok = (
        bool(web_no_slash)
        and not web_base_raw.endswith("/")
        and not has_wildcard
        and not has_trailing_slash
        and web_no_slash in cors_origins
    )
    checks.append(
        PreflightCheck(
            name="cors_allow_origins_exact",
            passed=cors_ok,
            detail=(
                f"CORS_ALLOW_ORIGINS explicitly includes {web_no_slash!r} without trailing slash."
                if cors_ok
                else f"CORS_ALLOW_ORIGINS ({cors_origins!r}) must contain WEB_BASE_URL ({web_base_raw!r}) with no trailing slash or '*'."
            ),
        )
    )

    email_adapter = env.get("EMAIL_ADAPTER", "").strip().lower()
    email_provider = env.get("EMAIL_PROVIDER", "").strip().lower()
    smtp_host = env.get("SMTP_HOST", "").strip().lower()
    email_ok = (
        email_adapter != "mailpit"
        and email_provider != "mailpit"
        and bool(email_provider)
        and not (email_provider == "smtp" and smtp_host in {"localhost", "127.0.0.1", "mailpit"})
        and (email_provider != "resend" or bool(env.get("RESEND_API_KEY", "").strip()))
    )
    checks.append(
        PreflightCheck(
            name="email_adapter_cloud",
            passed=email_ok,
            detail=(
                f"Email provider configured ({email_provider})."
                if email_ok
                else "Cloud deployment must not use mailpit/localhost SMTP; configure resend + RESEND_API_KEY."
            ),
        )
    )

    job_mode = env.get("JOB_DISPATCH_MODE", "").strip().lower()
    gh_repo = env.get("GITHUB_DISPATCH_REPO", "").strip()
    gh_token = env.get("GITHUB_DISPATCH_TOKEN", "").strip()
    jobs_ok = job_mode == "github_dispatch" and bool(gh_repo) and bool(gh_token)
    checks.append(
        PreflightCheck(
            name="job_dispatch_github",
            passed=jobs_ok,
            detail=(
                f"JOB_DISPATCH_MODE=github_dispatch configured for {gh_repo}."
                if jobs_ok
                else "Cloud deployment requires JOB_DISPATCH_MODE=github_dispatch with GITHUB_DISPATCH_REPO and GITHUB_DISPATCH_TOKEN."
            ),
        )
    )

    s3_endpoint = (env.get("S3_ENDPOINT_URL") or env.get("S3_INTERNAL_ENDPOINT_URL") or "").strip()
    s3_public = env.get("S3_PUBLIC_ENDPOINT_URL", "").strip()
    s3_bucket = env.get("S3_BUCKET", "").strip()
    s3_urls = (s3_endpoint.lower(), s3_public.lower())
    s3_local = any(any(frag in u for frag in _LOCAL_HOST_FRAGMENTS) for u in s3_urls)
    s3_ok = (
        s3_endpoint.startswith("https://")
        and s3_public.startswith("https://")
        and bool(s3_bucket)
        and not s3_local
    )
    checks.append(
        PreflightCheck(
            name="s3_cloud_object_storage",
            passed=s3_ok,
            detail=(
                f"Cloud S3 endpoints and bucket ({s3_bucket}) configured over HTTPS."
                if s3_ok
                else "S3_ENDPOINT_URL/S3_INTERNAL_ENDPOINT_URL, S3_PUBLIC_ENDPOINT_URL, and S3_BUCKET must use HTTPS cloud endpoints (not localhost/seaweedfs)."
            ),
        )
    )

    return checks


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="LoamGrid Release 1 (Scientific MVP) Deployment & Repo Preflight Checker"
    )
    parser.add_argument(
        "--mode",
        choices=("repo-audit", "strict-cloud"),
        default="repo-audit",
        help="Check mode: 'repo-audit' (secret-free CI check) or 'strict-cloud' (production env check).",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Optional .env file to load before running strict-cloud checks.",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root directory.",
    )
    args = parser.parse_args(argv)

    checks: list[PreflightCheck] = run_repo_audit(args.repo_root)
    if args.mode == "strict-cloud":
        merged_env: dict[str, str] = dict(os.environ)
        if args.env_file is not None:
            if not args.env_file.is_file():
                print(f"[FAIL] env_file_missing: {args.env_file} does not exist.", file=sys.stderr)
                return 2
            merged_env.update(parse_env_file(args.env_file))
        checks.extend(run_strict_cloud_audit(merged_env))

    failures = [c for c in checks if not c.passed]
    for check in checks:
        status = "PASS" if check.passed else "FAIL"
        print(f"[{status}] {check.name}: {check.detail}")

    if failures:
        print(f"\nPreflight FAILED ({len(failures)}/{len(checks)} checks failed).", file=sys.stderr)
        return 1

    print(f"\nPreflight PASSED ({len(checks)}/{len(checks)} checks passed).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
