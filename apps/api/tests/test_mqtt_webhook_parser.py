# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
import math
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from loamgrid_core.models.telemetry import MqttPayloadProfile, SensorMetricCode
from loamgrid_core.telemetry.mqtt_webhook import (
    MQTT_GATEWAY_METHOD_VERSION,
    MqttWebhookError,
    canonical_device_mqtt_topic,
    compute_hmac_signature,
    extract_mqtt_envelope,
    normalize_mqtt_payload,
    parse_canonical_mqtt_topic,
    redact_mqtt_error_detail,
    verify_broker_webhook_auth,
)


def test_verify_broker_webhook_auth_fails_closed_when_unconfigured() -> None:
    with pytest.raises(MqttWebhookError) as exc_info:
        verify_broker_webhook_auth(
            raw_body=b"{}",
            webhook_secret=None,
            hmac_secret=None,
            header_webhook_secret="anything",
        )
    assert exc_info.value.status_code == 503
    assert exc_info.value.error_code == "mqtt_webhook_not_configured"


def test_verify_broker_webhook_auth_hmac_replay_and_tamper() -> None:
    now = datetime(2026, 12, 31, 9, 0, 0, tzinfo=UTC)
    ts = int(now.timestamp())
    body = b'{"topic":"loamgrid/11111111-1111-4111-8111-111111111111/SENS-01/telemetry"}'
    secret = "super-secret-hmac-key-2026"
    sig = compute_hmac_signature(hmac_secret=secret, timestamp_seconds=ts, raw_body=body)

    assert (
        verify_broker_webhook_auth(
            raw_body=body,
            webhook_secret=None,
            hmac_secret=secret,
            header_signature=sig,
            header_timestamp=str(ts),
            replay_window_seconds=300,
            now_utc=now,
        )
        == "hmac_sha256"
    )

    # Tampered body fails
    with pytest.raises(MqttWebhookError) as exc_tampered:
        verify_broker_webhook_auth(
            raw_body=body + b" ",
            webhook_secret=None,
            hmac_secret=secret,
            header_signature=sig,
            header_timestamp=str(ts),
            replay_window_seconds=300,
            now_utc=now,
        )
    assert exc_tampered.value.status_code == 401
    assert exc_tampered.value.error_code == "invalid_signature"

    # Timestamp 350s old fails replay window check
    old_ts = int((now - timedelta(seconds=350)).timestamp())
    old_sig = compute_hmac_signature(hmac_secret=secret, timestamp_seconds=old_ts, raw_body=body)
    with pytest.raises(MqttWebhookError) as exc_replay:
        verify_broker_webhook_auth(
            raw_body=body,
            webhook_secret=None,
            hmac_secret=secret,
            header_signature=old_sig,
            header_timestamp=str(old_ts),
            replay_window_seconds=300,
            now_utc=now,
        )
    assert exc_replay.value.status_code == 401
    assert exc_replay.value.error_code == "timestamp_expired"

    # Future timestamp +600s fails symmetric replay window check
    future_ts = int((now + timedelta(seconds=600)).timestamp())
    future_sig = compute_hmac_signature(
        hmac_secret=secret, timestamp_seconds=future_ts, raw_body=body
    )
    with pytest.raises(MqttWebhookError) as exc_future:
        verify_broker_webhook_auth(
            raw_body=body,
            webhook_secret=None,
            hmac_secret=secret,
            header_signature=future_sig,
            header_timestamp=str(future_ts),
            replay_window_seconds=300,
            now_utc=now,
        )
    assert exc_future.value.status_code == 401
    assert exc_future.value.error_code == "timestamp_expired"


def test_verify_broker_webhook_auth_dual_header_strict_precedence() -> None:
    now = datetime(2026, 12, 31, 9, 0, 0, tzinfo=UTC)
    ts = int(now.timestamp())
    body = b'{"topic":"loamgrid/11111111-1111-4111-8111-111111111111/SENS-01/telemetry"}'

    # When X-LoamGrid-Signature is present and invalid, NEVER fall back to valid static secret
    with pytest.raises(MqttWebhookError) as exc_dual:
        verify_broker_webhook_auth(
            raw_body=body,
            webhook_secret="valid-static-secret",
            hmac_secret="valid-hmac-secret",
            header_webhook_secret="valid-static-secret",
            header_signature="sha256=0000000000000000000000000000000000000000000000000000000000000000",
            header_timestamp=str(ts),
            now_utc=now,
        )
    assert exc_dual.value.status_code == 401
    assert exc_dual.value.error_code == "invalid_signature"

    # Empty X-LoamGrid-Signature header with valid static secret still rejects strictly
    with pytest.raises(MqttWebhookError) as exc_empty_sig:
        verify_broker_webhook_auth(
            raw_body=body,
            webhook_secret="valid-static-secret",
            hmac_secret="valid-hmac-secret",
            header_webhook_secret="valid-static-secret",
            header_signature="",
            header_timestamp=str(ts),
            now_utc=now,
        )
    assert exc_empty_sig.value.status_code == 401
    assert exc_empty_sig.value.error_code == "invalid_webhook_auth"


def test_verify_broker_webhook_auth_static_secret() -> None:
    assert (
        verify_broker_webhook_auth(
            raw_body=b"{}",
            webhook_secret="emqx-static-secret-2026",
            hmac_secret=None,
            header_webhook_secret="emqx-static-secret-2026",
        )
        == "static_secret"
    )

    with pytest.raises(MqttWebhookError) as exc_bad:
        verify_broker_webhook_auth(
            raw_body=b"{}",
            webhook_secret="emqx-static-secret-2026",
            hmac_secret=None,
            header_webhook_secret="wrong-secret",
        )
    assert exc_bad.value.status_code == 401
    assert exc_bad.value.error_code == "invalid_webhook_auth"


def test_canonical_topic_parser_valid_and_invalid() -> None:
    farm_id = uuid.UUID("11111111-1111-4111-8111-111111111111")
    topic = canonical_device_mqtt_topic(farm_id, "PROBE-01_A")
    assert topic == "loamgrid/11111111-1111-4111-8111-111111111111/PROBE-01_A/telemetry"

    parsed = parse_canonical_mqtt_topic(topic)
    assert parsed.farm_id == farm_id
    assert parsed.device_code == "PROBE-01_A"

    for bad_topic in (
        "",
        "loamgrid/+/PROBE-01/telemetry",
        "loamgrid/11111111-1111-4111-8111-111111111111/#/telemetry",
        "loamgrid/not-a-uuid/PROBE-01/telemetry",
        "loamgrid/11111111-1111-4111-8111-111111111111/PROBE-01/status",
        "/loamgrid/11111111-1111-4111-8111-111111111111/PROBE-01/telemetry",
    ):
        with pytest.raises(MqttWebhookError) as exc_bad:
            parse_canonical_mqtt_topic(bad_topic)
        assert exc_bad.value.error_code == "invalid_mqtt_topic"


def test_extract_envelope_and_normalize_three_profiles_strips_secrets() -> None:
    assert MQTT_GATEWAY_METHOD_VERSION == "mqtt-webhook-v1.0"
    farm_id = "22222222-2222-4222-8222-222222222222"
    topic = canonical_device_mqtt_topic(farm_id, "HW-01")
    now = datetime(2026, 12, 31, 9, 0, 0, tzinfo=UTC)
    epoch_ms = int(now.timestamp() * 1000)

    # 1. loamgrid_v1 inside EMQX stringified payload wrapper
    emqx_v1 = json.dumps(
        {
            "topic": topic,
            "clientid": "emqx-probe-01",
            "timestamp": epoch_ms,
            "payload": json.dumps(
                {
                    "device_secret": "lgd_super_secret_should_be_stripped",
                    "readings": [
                        {
                            "metric_code": "soil_moisture_pct",
                            "value": 32.4,
                            "unit": "%",
                            "metadata_json": {"rssi": -72, "device_secret": "nested_leak"},
                        }
                    ],
                }
            ),
        }
    ).encode("utf-8")
    env_v1 = extract_mqtt_envelope(emqx_v1, now_utc=now)
    assert env_v1.device_secret == "lgd_super_secret_should_be_stripped"
    assert "device_secret" not in env_v1.payload
    rows_v1 = normalize_mqtt_payload(
        env_v1.payload,
        profile=MqttPayloadProfile.LOAMGRID_V1,
        default_observed_at=env_v1.envelope_timestamp,
        now_utc=now,
    )
    assert len(rows_v1) == 1
    assert rows_v1[0].metric_code == SensorMetricCode.SOIL_MOISTURE_PCT
    assert rows_v1[0].value == 32.4
    assert rows_v1[0].unit == "%"
    assert rows_v1[0].observed_at == now
    assert "device_secret" not in rows_v1[0].metadata_json
    assert rows_v1[0].metadata_json == {"rssi": -72}

    # 2. flat_kv_json direct body with X-MQTT-Topic header
    flat_body = json.dumps(
        {
            "device_secret": "lgd_flat_secret",
            "ts": int(now.timestamp()),
            "soil_moisture_pct": 28.5,
            "soil_temp_c": 21.3,
            "battery_pct": 94,
            "ignored_vendor_field": "xyz",
        }
    ).encode("utf-8")
    env_flat = extract_mqtt_envelope(flat_body, header_topic=topic, now_utc=now)
    assert env_flat.topic == topic
    assert env_flat.device_secret == "lgd_flat_secret"
    rows_flat = normalize_mqtt_payload(
        env_flat.payload,
        profile=MqttPayloadProfile.FLAT_KV_JSON,
        default_observed_at=env_flat.envelope_timestamp,
        now_utc=now,
    )
    by_code = {r.metric_code: r for r in rows_flat}
    assert set(by_code.keys()) == {
        SensorMetricCode.SOIL_MOISTURE_PCT,
        SensorMetricCode.SOIL_TEMP_C,
        SensorMetricCode.BATTERY_PCT,
    }
    assert by_code[SensorMetricCode.SOIL_TEMP_C].unit == "C"
    assert by_code[SensorMetricCode.SOIL_MOISTURE_PCT].observed_at == now

    # 3. ttn_lorawan_uplink ignoring RF metadata cleanly
    ttn_body = json.dumps(
        {
            "topic": topic,
            "broker_source": "ttn_webhook",
            "payload": {
                "device_secret": "lgd_ttn_secret",
                "end_device_ids": {"device_id": "eui-70b3d57ed001"},
                "uplink_message": {
                    "f_port": 2,
                    "received_at": "2026-12-31T08:58:00Z",
                    "decoded_payload": {
                        "soil_moisture_pct": 34.1,
                        "soil_ec_ds_m": 1.45,
                        "device_secret": "leak2",
                    },
                    "rx_metadata": [{"gateway_id": "gw-1", "rssi": -88}],
                },
            },
        }
    ).encode("utf-8")
    env_ttn = extract_mqtt_envelope(ttn_body, now_utc=now)
    assert env_ttn.broker_source == "ttn_webhook"
    assert env_ttn.device_secret == "lgd_ttn_secret"
    rows_ttn = normalize_mqtt_payload(
        env_ttn.payload,
        profile=MqttPayloadProfile.TTN_LORAWAN_UPLINK,
        default_observed_at=env_ttn.envelope_timestamp,
        now_utc=now,
    )
    assert len(rows_ttn) == 2
    assert rows_ttn[0].observed_at == datetime(2026, 12, 31, 8, 58, 0, tzinfo=UTC)
    assert all("device_secret" not in r.metadata_json for r in rows_ttn)


def test_extract_envelope_invalid_utf8_and_broker_source_header() -> None:
    with pytest.raises(MqttWebhookError) as exc_utf8:
        extract_mqtt_envelope(b"\xff\xfe\xfd\x00")
    assert exc_utf8.value.status_code == 422
    assert exc_utf8.value.error_code == "invalid_utf8_payload"

    env = extract_mqtt_envelope(
        b'{"topic":"loamgrid/11111111-1111-4111-8111-111111111111/SENS-01/telemetry","soil_moisture_pct":25}',
        header_broker_source="cf_relay",
    )
    assert env.broker_source == "cf_relay"


def test_normalize_payload_rejects_booleans_nan_empty_and_missing_ttn_fields() -> None:
    now = datetime(2026, 12, 31, 9, 0, 0, tzinfo=UTC)

    # Boolean rejection
    with pytest.raises(MqttWebhookError) as exc_bool:
        normalize_mqtt_payload(
            {"soil_moisture_pct": True},
            profile=MqttPayloadProfile.FLAT_KV_JSON,
            now_utc=now,
        )
    assert exc_bool.value.status_code == 422
    assert exc_bool.value.error_code == "invalid_reading_value"

    # NaN / Inf rejection
    for bad_num in (math.nan, math.inf, -math.inf):
        with pytest.raises(MqttWebhookError) as exc_nan:
            normalize_mqtt_payload(
                {"soil_moisture_pct": bad_num},
                profile=MqttPayloadProfile.FLAT_KV_JSON,
                now_utc=now,
            )
        assert exc_nan.value.status_code == 422
        assert exc_nan.value.error_code == "invalid_reading_value"

    # Raw JSON NaN rejected cleanly at envelope parse
    with pytest.raises(MqttWebhookError) as exc_json_nan:
        extract_mqtt_envelope(b'{"soil_moisture_pct": NaN}')
    assert exc_json_nan.value.status_code == 422
    assert exc_json_nan.value.error_code == "invalid_reading_value"

    # Missing TTN uplink_message or decoded_payload -> 422 empty_or_invalid_payload
    for bad_ttn in ({}, {"uplink_message": {}}, {"uplink_message": {"decoded_payload": {}}}):
        with pytest.raises(MqttWebhookError) as exc_ttn:
            normalize_mqtt_payload(
                bad_ttn,
                profile=MqttPayloadProfile.TTN_LORAWAN_UPLINK,
                now_utc=now,
            )
        assert exc_ttn.value.status_code == 422
        assert exc_ttn.value.error_code == "empty_or_invalid_payload"

    # Empty reading lists -> 422 no_recognized_metrics
    with pytest.raises(MqttWebhookError) as exc_empty_v1:
        normalize_mqtt_payload(
            {"readings": []},
            profile=MqttPayloadProfile.LOAMGRID_V1,
            now_utc=now,
        )
    assert exc_empty_v1.value.status_code == 422
    assert exc_empty_v1.value.error_code == "no_recognized_metrics"

    with pytest.raises(MqttWebhookError) as exc_no_metrics:
        normalize_mqtt_payload(
            {"unknown_key": 12.3},
            profile=MqttPayloadProfile.FLAT_KV_JSON,
            now_utc=now,
        )
    assert exc_no_metrics.value.status_code == 422
    assert exc_no_metrics.value.error_code == "no_recognized_metrics"

    # Epoch seconds (< 1e11) vs milliseconds (>= 1e11)
    sec_rows = normalize_mqtt_payload(
        {"ts": 1_798_707_600, "soil_moisture_pct": 21.0},
        profile=MqttPayloadProfile.FLAT_KV_JSON,
        now_utc=now,
    )
    ms_rows = normalize_mqtt_payload(
        {"ts": 1_798_707_600_000, "soil_moisture_pct": 21.0},
        profile=MqttPayloadProfile.FLAT_KV_JSON,
        now_utc=now,
    )
    assert sec_rows[0].observed_at == ms_rows[0].observed_at


def test_redact_mqtt_error_detail_scrubs_secrets_and_caps_length() -> None:
    raw = (
        'Failed with device_secret="custom_probe_token" '
        "Authorization: Bearer topsecretjwt12345 "
        "x-loamgrid-signature=sha256=abcdef1234567890abcdef1234567890 "
        "lgd_super_secret_probe_999 " + ("x" * 300)
    )
    redacted = redact_mqtt_error_detail(raw, secrets_to_scrub=("custom_probe_token",))
    assert "custom_probe_token" not in redacted
    assert "topsecretjwt12345" not in redacted
    assert "abcdef1234567890" not in redacted
    assert "lgd_super_secret_probe_999" not in redacted
    assert len(redacted) <= 240
