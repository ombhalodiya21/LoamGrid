# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from pydantic import SecretStr

from loamgrid_core.models.telemetry import MqttPayloadProfile, SensorMetricCode
from loamgrid_core.telemetry.validation import MAX_BATCH_SIZE, METRIC_SPECS

MQTT_GATEWAY_METHOD_VERSION = "mqtt-webhook-v1.0"

_CANONICAL_TOPIC_RE = re.compile(
    r"^loamgrid/(?P<farm_id>[0-9a-fA-F-]{36})/(?P<device_code>[A-Za-z0-9._-]{1,64})/telemetry$"
)
_BROKER_SOURCE_RE = re.compile(r"^[A-Za-z0-9._-]{1,32}$")
_SECRET_KEYS = frozenset({"device_secret", "secret", "x_device_secret"})
_LGD_SECRET_RE = re.compile(r"lgd_[A-Za-z0-9_-]+")
_SHA256_SIG_RE = re.compile(r"sha256=[0-9a-fA-F]{16,}")
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*")
_HEADER_OR_KEY_SECRET_RE = re.compile(
    r"""(?i)\b(device_secret|authorization|x-device-secret|x-loamgrid-[a-z0-9-]+)\b(\s*[:=]\s*)(["']?)([^\s"',;}{]+)\3"""
)
_HEX_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])[0-9a-fA-F]{32,}(?![A-Za-z0-9_])")
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_LONG_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_/-])[A-Za-z0-9+/=_-]{36,}(?![A-Za-z0-9_/-])")
_RAW_BODY_SECRET_PROBE_RE = re.compile(
    r"""(?i)["']?(?:device_secret|x_device_secret|x-device-secret)["']?\s*[:=]\s*["']([^"'\s,}]{4,128})["']"""
)


def _sha256_digest(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


def _reject_nonfinite_json_constant(constant: str) -> Any:
    raise MqttWebhookError(
        status_code=422,
        error_code="invalid_reading_value",
        message=f"Non-finite JSON numeric constant ({constant}) is not allowed.",
    )


def extract_probe_secrets_from_raw_body(raw_body: bytes) -> tuple[str, ...]:
    """Best-effort extraction of submitted secret tokens from raw/malformed payloads for scrubbing."""
    try:
        text = raw_body.decode("utf-8", errors="ignore")
    except Exception:  # noqa: BLE001
        return ()
    found = [m.group(1).strip() for m in _RAW_BODY_SECRET_PROBE_RE.finditer(text) if m.group(1).strip()]
    found.extend(m.group(0) for m in _LGD_SECRET_RE.finditer(text))
    return tuple(dict.fromkeys(found))


def redact_mqtt_error_detail(
    message: str,
    secrets_to_scrub: Iterable[str] = (),
) -> str:
    """Scrub secrets, auth headers, and token-like substrings and cap detail to 240 chars."""
    if not message:
        return ""
    scrubbed = str(message)

    candidates = sorted(
        {str(s).strip() for s in secrets_to_scrub if s is not None and len(str(s).strip()) >= 4},
        key=len,
        reverse=True,
    )
    for secret in candidates:
        if secret in scrubbed:
            scrubbed = scrubbed.replace(secret, "[redacted]")

    scrubbed = _BEARER_RE.sub("Bearer [redacted]", scrubbed)
    scrubbed = _HEADER_OR_KEY_SECRET_RE.sub(r"\1\2[redacted]", scrubbed)
    scrubbed = _LGD_SECRET_RE.sub("[redacted]", scrubbed)
    scrubbed = _SHA256_SIG_RE.sub("sha256=[redacted]", scrubbed)
    scrubbed = _HEX_TOKEN_RE.sub("[redacted]", scrubbed)

    def _scrub_long_token(match: re.Match[str]) -> str:
        token = match.group(0)
        if _UUID_RE.match(token):
            return token
        return "[redacted]"

    scrubbed = _LONG_TOKEN_RE.sub(_scrub_long_token, scrubbed)
    scrubbed = " ".join(scrubbed.split()).strip()
    return scrubbed[:240]


class MqttWebhookError(ValueError):
    """Structured MQTT webhook parsing, authentication, or normalization error."""

    def __init__(
        self,
        *,
        status_code: int,
        error_code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message
        self.details = details or {}


@dataclass(frozen=True, slots=True)
class ParsedMqttTopic:
    """Validated canonical LoamGrid MQTT topic components."""

    farm_id: uuid.UUID
    device_code: str
    raw_topic: str


@dataclass(frozen=True, slots=True)
class NormalizedMqttReading:
    """Normalized SI telemetry point extracted from a hardware MQTT payload profile."""

    metric_code: SensorMetricCode
    value: float
    unit: str
    observed_at: datetime
    metadata_json: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ParsedMqttEnvelope:
    """Sanitized MQTT webhook envelope with device_secret separated from payload metadata."""

    topic: str | None
    client_id: str | None
    broker_source: str
    envelope_timestamp: datetime | None
    device_secret: str | None
    payload: dict[str, Any]


def _unwrap_secret(secret: SecretStr | str | None) -> str | None:
    if secret is None:
        return None
    raw = secret.get_secret_value() if isinstance(secret, SecretStr) else str(secret)
    cleaned = raw.strip()
    return cleaned or None


def canonical_device_mqtt_topic(farm_id: uuid.UUID | str, device_code: str) -> str:
    """Return canonical publish/subscribe MQTT topic for a physical hardware device."""
    return f"loamgrid/{farm_id}/{device_code}/telemetry"


def parse_canonical_mqtt_topic(topic: str | None) -> ParsedMqttTopic:
    """Parse and strictly validate loamgrid/{farm_id}/{device_code}/telemetry."""
    cleaned = (topic or "").strip()
    if not cleaned or len(cleaned) > 240:
        raise MqttWebhookError(
            status_code=422,
            error_code="invalid_mqtt_topic",
            message="MQTT topic must match loamgrid/{farm_id}/{device_code}/telemetry.",
        )
    if "+" in cleaned or "#" in cleaned:
        raise MqttWebhookError(
            status_code=422,
            error_code="invalid_mqtt_topic",
            message="Wildcard characters (+ or #) are forbidden in device telemetry topics.",
        )
    match = _CANONICAL_TOPIC_RE.match(cleaned)
    if match is None:
        raise MqttWebhookError(
            status_code=422,
            error_code="invalid_mqtt_topic",
            message="MQTT topic must match loamgrid/{farm_id}/{device_code}/telemetry.",
        )
    try:
        farm_uuid = uuid.UUID(match.group("farm_id"))
    except ValueError as exc:
        raise MqttWebhookError(
            status_code=422,
            error_code="invalid_mqtt_topic",
            message="MQTT topic farm_id segment must be a valid UUID.",
        ) from exc

    return ParsedMqttTopic(
        farm_id=farm_uuid,
        device_code=match.group("device_code"),
        raw_topic=cleaned,
    )


def compute_hmac_signature(
    *,
    hmac_secret: str,
    timestamp_seconds: int,
    raw_body: bytes,
) -> str:
    """Compute canonical 'sha256=<hex>' webhook HMAC signature over '{ts}.' + raw_body."""
    signing_input = f"{timestamp_seconds}.".encode() + raw_body
    digest = hmac.new(
        hmac_secret.encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).hexdigest()
    return f"sha256={digest}"


def verify_broker_webhook_auth(
    *,
    raw_body: bytes,
    webhook_secret: SecretStr | str | None,
    hmac_secret: SecretStr | str | None,
    header_webhook_secret: str | None = None,
    header_signature: str | None = None,
    header_timestamp: str | None = None,
    replay_window_seconds: int = 300,
    now_utc: datetime | None = None,
) -> str:
    """Verify incoming broker webhook auth in constant time; fails closed if unconfigured."""
    resolved_static = _unwrap_secret(webhook_secret)
    resolved_hmac = _unwrap_secret(hmac_secret)
    if resolved_static is None and resolved_hmac is None:
        raise MqttWebhookError(
            status_code=503,
            error_code="mqtt_webhook_not_configured",
            message="MQTT webhook authentication secrets are not configured.",
        )

    sig_clean = (header_signature or "").strip()
    ts_clean = (header_timestamp or "").strip()
    static_clean = (header_webhook_secret or "").strip()

    # Strict mode precedence: if X-LoamGrid-Signature or X-LoamGrid-Timestamp is present
    # (even empty), validate HMAC strictly and never fall back to static secret.
    if header_signature is not None or header_timestamp is not None:
        if not sig_clean or not ts_clean:
            raise MqttWebhookError(
                status_code=401,
                error_code="invalid_webhook_auth",
                message="Both X-LoamGrid-Signature and X-LoamGrid-Timestamp headers are required.",
            )
        if resolved_hmac is None:
            raise MqttWebhookError(
                status_code=401,
                error_code="invalid_webhook_auth",
                message="HMAC webhook authentication is not enabled.",
            )
        try:
            ts_int = int(ts_clean)
        except ValueError as exc:
            raise MqttWebhookError(
                status_code=401,
                error_code="invalid_webhook_timestamp",
                message="X-LoamGrid-Timestamp must be an integer Unix epoch timestamp.",
            ) from exc

        resolved_now = now_utc or datetime.now(UTC)
        if resolved_now.tzinfo is None:
            resolved_now = resolved_now.replace(tzinfo=UTC)
        now_ts = int(resolved_now.timestamp())

        if abs(now_ts - ts_int) > max(1, replay_window_seconds):
            raise MqttWebhookError(
                status_code=401,
                error_code="timestamp_expired",
                message="Webhook HMAC signature timestamp is outside the allowed replay window.",
            )

        expected = compute_hmac_signature(
            hmac_secret=resolved_hmac,
            timestamp_seconds=ts_int,
            raw_body=raw_body,
        )
        if not hmac.compare_digest(_sha256_digest(expected), _sha256_digest(sig_clean)):
            raise MqttWebhookError(
                status_code=401,
                error_code="invalid_signature",
                message="Invalid HMAC-SHA256 webhook signature.",
            )
        return "hmac_sha256"

    if static_clean:
        if resolved_static is None:
            raise MqttWebhookError(
                status_code=401,
                error_code="invalid_webhook_auth",
                message="Static webhook secret authentication is not enabled.",
            )
        if not hmac.compare_digest(_sha256_digest(resolved_static), _sha256_digest(static_clean)):
            raise MqttWebhookError(
                status_code=401,
                error_code="invalid_webhook_auth",
                message="Invalid broker webhook secret.",
            )
        return "static_secret"

    raise MqttWebhookError(
        status_code=401,
        error_code="missing_webhook_auth",
        message="Missing broker webhook authentication headers.",
    )


def _parse_timestamp_value(raw_ts: Any, *, fallback: datetime) -> datetime:
    if raw_ts is None:
        return fallback
    if isinstance(raw_ts, bool):
        raise MqttWebhookError(
            status_code=422,
            error_code="invalid_timestamp",
            message="Timestamp cannot be a boolean.",
        )
    if isinstance(raw_ts, (int, float)):
        numeric = float(raw_ts)
        if not math.isfinite(numeric):
            raise MqttWebhookError(
                status_code=422,
                error_code="invalid_timestamp",
                message="Numeric Unix timestamp must be finite.",
            )
        if abs(numeric) >= 1e11:
            numeric /= 1000.0
        try:
            return datetime.fromtimestamp(numeric, tz=UTC)
        except (OSError, OverflowError, ValueError) as exc:
            raise MqttWebhookError(
                status_code=422,
                error_code="invalid_timestamp",
                message="Numeric Unix timestamp is out of valid range.",
            ) from exc
    if isinstance(raw_ts, str):
        cleaned = raw_ts.strip()
        if not cleaned:
            return fallback
        if cleaned.isdigit():
            return _parse_timestamp_value(int(cleaned), fallback=fallback)
        if cleaned.endswith("Z"):
            cleaned = f"{cleaned[:-1]}+00:00"
        try:
            parsed = datetime.fromisoformat(cleaned)
        except ValueError as exc:
            raise MqttWebhookError(
                status_code=422,
                error_code="invalid_timestamp",
                message=f"Invalid ISO-8601 timestamp: {raw_ts!r}.",
            ) from exc
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    raise MqttWebhookError(
        status_code=422,
        error_code="invalid_timestamp",
        message="Unsupported timestamp type.",
    )


def _strip_secret_fields(obj: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    cleaned = dict(obj)
    extracted_secret: str | None = None
    for key in list(cleaned.keys()):
        if key.lower() in _SECRET_KEYS:
            val = cleaned.pop(key)
            if extracted_secret is None and isinstance(val, str) and val.strip():
                extracted_secret = val.strip()
    return cleaned, extracted_secret


def _sanitize_short_token(raw: Any, *, max_len: int) -> str | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    return text[:max_len]


def extract_mqtt_envelope(
    raw_body: bytes,
    *,
    header_topic: str | None = None,
    header_broker_source: str | None = None,
    now_utc: datetime | None = None,
) -> ParsedMqttEnvelope:
    """Decode EMQX wrapper JSON or direct hardware JSON and isolate any device_secret."""
    resolved_now = now_utc or datetime.now(UTC)
    if resolved_now.tzinfo is None:
        resolved_now = resolved_now.replace(tzinfo=UTC)

    try:
        body_text = raw_body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise MqttWebhookError(
            status_code=422,
            error_code="invalid_utf8_payload",
            message="Webhook body must be valid UTF-8.",
        ) from exc

    try:
        decoded = json.loads(body_text, parse_constant=_reject_nonfinite_json_constant)
    except json.JSONDecodeError as exc:
        raise MqttWebhookError(
            status_code=422,
            error_code="invalid_json",
            message="Webhook body must be valid UTF-8 JSON.",
        ) from exc

    if not isinstance(decoded, dict):
        raise MqttWebhookError(
            status_code=422,
            error_code="invalid_json",
            message="Webhook body must be a JSON object.",
        )

    outer_cleaned, outer_secret = _strip_secret_fields(decoded)
    raw_broker_source = _sanitize_short_token(
        header_broker_source or outer_cleaned.get("broker_source"),
        max_len=32,
    )
    broker_source = (
        raw_broker_source
        if raw_broker_source and _BROKER_SOURCE_RE.match(raw_broker_source)
        else "emqx_serverless"
    )
    client_id = _sanitize_short_token(
        outer_cleaned.get("clientid") or outer_cleaned.get("client_id"),
        max_len=128,
    )
    topic = _sanitize_short_token(
        outer_cleaned.get("topic") or header_topic,
        max_len=240,
    )
    envelope_ts = (
        _parse_timestamp_value(outer_cleaned.get("timestamp"), fallback=resolved_now)
        if outer_cleaned.get("timestamp") is not None
        else None
    )

    if "payload" in outer_cleaned:
        raw_inner = outer_cleaned["payload"]
        if isinstance(raw_inner, str):
            try:
                raw_inner = json.loads(raw_inner, parse_constant=_reject_nonfinite_json_constant)
            except json.JSONDecodeError as exc:
                raise MqttWebhookError(
                    status_code=422,
                    error_code="invalid_payload",
                    message="Wrapped EMQX payload string must be valid JSON.",
                ) from exc
        if not isinstance(raw_inner, dict):
            raise MqttWebhookError(
                status_code=422,
                error_code="invalid_payload",
                message="Wrapped EMQX payload must decode to a JSON object.",
            )
        inner_cleaned, inner_secret = _strip_secret_fields(raw_inner)
        payload_dict = inner_cleaned
        device_secret = inner_secret or outer_secret
    else:
        payload_dict = outer_cleaned
        device_secret = outer_secret

    return ParsedMqttEnvelope(
        topic=topic,
        client_id=client_id,
        broker_source=broker_source,
        envelope_timestamp=envelope_ts,
        device_secret=device_secret,
        payload=payload_dict,
    )


def _normalize_scalar_value(metric_code: SensorMetricCode, raw_val: Any) -> float:
    if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)):
        raise MqttWebhookError(
            status_code=422,
            error_code="invalid_reading_value",
            message=f"Reading value for {metric_code.value} must be a finite number.",
        )
    numeric = float(raw_val)
    if not math.isfinite(numeric):
        raise MqttWebhookError(
            status_code=422,
            error_code="invalid_reading_value",
            message=f"Reading value for {metric_code.value} must be a finite number.",
        )
    return numeric


def normalize_mqtt_payload(
    payload: dict[str, Any],
    *,
    profile: MqttPayloadProfile | str,
    default_observed_at: datetime | None = None,
    now_utc: datetime | None = None,
    max_batch_size: int = MAX_BATCH_SIZE,
) -> list[NormalizedMqttReading]:
    """Normalize hardware payload JSON across loamgrid_v1, flat_kv_json, or ttn_lorawan_uplink."""
    resolved_now = now_utc or datetime.now(UTC)
    if resolved_now.tzinfo is None:
        resolved_now = resolved_now.replace(tzinfo=UTC)
    fallback_ts = default_observed_at or resolved_now
    if fallback_ts.tzinfo is None:
        fallback_ts = fallback_ts.replace(tzinfo=UTC)

    try:
        resolved_profile = (
            profile
            if isinstance(profile, MqttPayloadProfile)
            else MqttPayloadProfile(str(profile))
        )
    except ValueError as exc:
        raise MqttWebhookError(
            status_code=422,
            error_code="invalid_payload_profile",
            message=f"Unsupported MQTT payload profile: {profile!r}.",
        ) from exc

    sanitized_payload, _ = _strip_secret_fields(payload)
    normalized: list[NormalizedMqttReading] = []

    if resolved_profile == MqttPayloadProfile.LOAMGRID_V1:
        raw_readings = sanitized_payload.get("readings")
        if not isinstance(raw_readings, list) or len(raw_readings) < 1:
            raise MqttWebhookError(
                status_code=422,
                error_code="no_recognized_metrics",
                message="loamgrid_v1 payload must contain a non-empty 'readings' array.",
            )
        if len(raw_readings) > max_batch_size:
            raise MqttWebhookError(
                status_code=422,
                error_code="batch_size_exceeded",
                message=f"readings batch exceeds maximum size of {max_batch_size}.",
            )
        for item in raw_readings:
            if not isinstance(item, dict):
                raise MqttWebhookError(
                    status_code=422,
                    error_code="invalid_payload",
                    message="Each entry in 'readings' must be a JSON object.",
                )
            item_clean, _ = _strip_secret_fields(item)
            raw_metric = item_clean.get("metric_code")
            try:
                metric_code = SensorMetricCode(str(raw_metric))
            except ValueError as exc:
                raise MqttWebhookError(
                    status_code=422,
                    error_code="invalid_metric_code",
                    message=f"Unsupported sensor metric_code: {raw_metric!r}.",
                ) from exc

            unit = str(item_clean.get("unit", ""))
            value = _normalize_scalar_value(metric_code, item_clean.get("value"))
            obs_ts = _parse_timestamp_value(
                item_clean.get("observed_at"),
                fallback=fallback_ts,
            )
            raw_meta = item_clean.get("metadata_json")
            meta: dict[str, Any] = {}
            if isinstance(raw_meta, dict):
                meta, _ = _strip_secret_fields(raw_meta)
            normalized.append(
                NormalizedMqttReading(
                    metric_code=metric_code,
                    value=value,
                    unit=unit,
                    observed_at=obs_ts,
                    metadata_json=meta,
                )
            )
        return normalized

    if resolved_profile == MqttPayloadProfile.FLAT_KV_JSON:
        raw_obs = sanitized_payload.get("observed_at")
        if raw_obs is None:
            raw_obs = sanitized_payload.get("ts")
        obs_ts = _parse_timestamp_value(raw_obs, fallback=fallback_ts)
        for metric_code, spec in METRIC_SPECS.items():
            if metric_code.value in sanitized_payload and sanitized_payload[metric_code.value] is not None:
                val = _normalize_scalar_value(metric_code, sanitized_payload[metric_code.value])
                normalized.append(
                    NormalizedMqttReading(
                        metric_code=metric_code,
                        value=val,
                        unit=spec.unit,
                        observed_at=obs_ts,
                        metadata_json={"profile": resolved_profile.value},
                    )
                )
        if not normalized:
            raise MqttWebhookError(
                status_code=422,
                error_code="no_recognized_metrics",
                message="flat_kv_json payload contained no recognized LoamGrid metric keys.",
            )
        return normalized

    # ttn_lorawan_uplink
    uplink = sanitized_payload.get("uplink_message")
    if not isinstance(uplink, dict):
        raise MqttWebhookError(
            status_code=422,
            error_code="empty_or_invalid_payload",
            message="ttn_lorawan_uplink payload must contain an 'uplink_message' object.",
        )
    decoded_payload = uplink.get("decoded_payload")
    if not isinstance(decoded_payload, dict) or len(decoded_payload) == 0:
        raise MqttWebhookError(
            status_code=422,
            error_code="empty_or_invalid_payload",
            message="ttn_lorawan_uplink 'uplink_message' must contain a non-empty 'decoded_payload' object.",
        )
    raw_received_at = uplink.get("received_at")
    if raw_received_at is None:
        raw_received_at = sanitized_payload.get("received_at")
    obs_ts = _parse_timestamp_value(raw_received_at, fallback=fallback_ts)

    decoded_clean, _ = _strip_secret_fields(decoded_payload)
    for metric_code, spec in METRIC_SPECS.items():
        if metric_code.value in decoded_clean and decoded_clean[metric_code.value] is not None:
            val = _normalize_scalar_value(metric_code, decoded_clean[metric_code.value])
            normalized.append(
                NormalizedMqttReading(
                    metric_code=metric_code,
                    value=val,
                    unit=spec.unit,
                    observed_at=obs_ts,
                    metadata_json={"profile": resolved_profile.value},
                )
            )
    if not normalized:
        raise MqttWebhookError(
            status_code=422,
            error_code="no_recognized_metrics",
            message="TTN decoded_payload contained no recognized LoamGrid metric keys.",
        )
    return normalized
