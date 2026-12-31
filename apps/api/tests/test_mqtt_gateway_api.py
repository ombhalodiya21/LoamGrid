# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.telemetry import (
    Device,
    MqttIngestLog,
    MqttIngestStatus,
    SensorDataKind,
    SensorReading,
)
from loamgrid_core.providers.maintenance import prune_old_mqtt_ingest_logs
from loamgrid_core.security import create_access_token, hash_password
from loamgrid_core.telemetry.mqtt_webhook import (
    canonical_device_mqtt_topic,
    compute_hmac_signature,
)

SAMPLE_POLYGON = {
    "type": "Polygon",
    "coordinates": [
        [
            [70.800, 22.300],
            [70.810, 22.300],
            [70.810, 22.310],
            [70.800, 22.310],
            [70.800, 22.300],
        ]
    ],
}


def _create_user(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    email: str,
    display_name: str,
) -> tuple[uuid.UUID, str]:
    now = datetime.now(UTC)
    with session_factory() as db:
        user = User(
            email=email.lower(),
            password_hash=hash_password("MqttGateway2026!"),
            display_name=display_name,
            is_active=True,
            email_verified_at=now,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token, _ = create_access_token(user_id=user.id, email=user.email, settings=settings, now=now)
        return user.id, token


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _invite_and_accept(
    client: TestClient,
    session_factory: sessionmaker[Session],
    email_adapter: object,
    settings: Settings,
    *,
    farm_id: str,
    admin_token: str,
    email: str,
    role: str,
) -> str:
    _, tok = _create_user(
        session_factory,
        settings,
        email=email,
        display_name=f"{role.title()} Member",
    )
    inv_resp = client.post(
        f"/api/v1/farms/{farm_id}/invitations",
        headers=_headers(admin_token),
        json={"email": email, "role": role},
    )
    assert inv_resp.status_code == 201
    raw_body = email_adapter.sent[-1].text_body  # type: ignore[attr-defined]
    marker = "token="
    raw_token = raw_body[raw_body.index(marker) + len(marker) :].split()[0].strip()
    acc_resp = client.post(
        "/api/v1/invitations/accept",
        headers=_headers(tok),
        json={"token": raw_token},
    )
    assert acc_resp.status_code == 200
    return tok


def _setup_farm_parcel_devices(
    client: TestClient,
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    email: str = "mqtt-owner@example.org",
) -> tuple[str, str, str, dict[str, object], dict[str, object]]:
    _, admin_token = _create_user(
        session_factory,
        settings,
        email=email,
        display_name="MQTT Farm Admin",
    )
    farm_resp = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "MQTT Field Farm", "country_code": "IN", "timezone": "Asia/Kolkata"},
    )
    assert farm_resp.status_code == 201
    farm_id = farm_resp.json()["id"]

    parcel_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "North Block", "boundary": SAMPLE_POLYGON},
    )
    assert parcel_resp.status_code == 201
    parcel_id = parcel_resp.json()["id"]

    hw_resp = client.post(
        f"/api/v1/farms/{farm_id}/devices",
        headers=_headers(admin_token),
        json={
            "device_code": "PROBE-MQTT-01",
            "name": "Soil Probe 01",
            "device_type": "soil_probe",
            "parcel_id": parcel_id,
            "longitude": 70.805,
            "latitude": 22.305,
            "is_virtual": False,
        },
    )
    assert hw_resp.status_code == 201

    vsim_resp = client.post(
        f"/api/v1/farms/{farm_id}/devices",
        headers=_headers(admin_token),
        json={
            "device_code": "VSIM-MQTT-01",
            "name": "Virtual Node 01",
            "device_type": "virtual_node",
            "parcel_id": parcel_id,
            "longitude": 70.805,
            "latitude": 22.305,
            "is_virtual": True,
        },
    )
    assert vsim_resp.status_code == 201

    return admin_token, farm_id, parcel_id, hw_resp.json(), vsim_resp.json()


def test_mqtt_webhook_end_to_end_live_ws_cadence_bounds_and_virtual_firewall(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _, settings = test_context
    settings.MQTT_WEBHOOK_SECRET = SecretStr("emqx-test-webhook-secret")
    settings.MQTT_HMAC_SECRET = SecretStr("hmac-test-bridge-secret")

    admin_token, farm_id, _parcel_id, hw_created, vsim_created = _setup_farm_parcel_devices(
        client, session_factory, settings
    )
    hw_dev = hw_created["device"]
    hw_id = str(hw_dev["id"])  # type: ignore[index]
    hw_secret = str(hw_created["ingest_secret"])
    vsim_id = str(vsim_created["device"]["id"])  # type: ignore[index]

    # 1. Virtual device cannot enable MQTT (422)
    vsim_cfg_resp = client.patch(
        f"/api/v1/devices/{vsim_id}/mqtt",
        headers=_headers(admin_token),
        json={
            "mqtt_enabled": True,
            "mqtt_payload_profile": "loamgrid_v1",
            "min_ingest_interval_seconds": 300,
        },
    )
    assert vsim_cfg_resp.status_code == 422
    assert vsim_cfg_resp.json()["error"]["details"]["reason"] == "virtual_device_cannot_use_mqtt"
    assert (
        client.get(
            f"/api/v1/devices/{vsim_id}/mqtt-config",
            headers=_headers(admin_token),
        ).status_code
        == 422
    )

    # 2. Enable MQTT on physical hardware probe
    enable_resp = client.patch(
        f"/api/v1/devices/{hw_id}/mqtt",
        headers=_headers(admin_token),
        json={
            "mqtt_enabled": True,
            "mqtt_payload_profile": "loamgrid_v1",
            "min_ingest_interval_seconds": 300,
        },
    )
    assert enable_resp.status_code == 200
    enabled_dev = enable_resp.json()
    assert enabled_dev["mqtt_enabled"] is True
    assert enabled_dev["mqtt_topic_prefix"] == canonical_device_mqtt_topic(farm_id, "PROBE-MQTT-01")
    assert enabled_dev["min_ingest_interval_seconds"] == 300

    cfg_resp = client.get(
        f"/api/v1/devices/{hw_id}/mqtt-config",
        headers=_headers(admin_token),
    )
    assert cfg_resp.status_code == 200
    cfg_data = cfg_resp.json()
    assert cfg_data["canonical_topic"] == canonical_device_mqtt_topic(farm_id, "PROBE-MQTT-01")
    assert hw_secret not in json.dumps(cfg_data)

    # 3. Connect authorized WebSocket subscriber and trigger signed MQTT webhook
    ws_ticket = client.post(
        "/api/v1/ws/ticket",
        headers=_headers(admin_token),
    ).json()["ticket"]

    now = datetime.now(UTC)
    ts_int = int(now.timestamp())
    topic = canonical_device_mqtt_topic(farm_id, "PROBE-MQTT-01")
    webhook_body = json.dumps(
        {
            "broker_source": "mosquitto_dev",
            "topic": topic,
            "clientid": "field-probe-gw-01",
            "timestamp": ts_int * 1000,
            "payload": json.dumps(
                {
                    "device_secret": hw_secret,
                    "readings": [
                        {
                            "metric_code": "soil_moisture_pct",
                            "value": 33.7,
                            "unit": "%",
                            "observed_at": (now - timedelta(seconds=5)).isoformat(),
                        }
                    ],
                }
            ),
        }
    ).encode("utf-8")
    sig = compute_hmac_signature(
        hmac_secret="hmac-test-bridge-secret",
        timestamp_seconds=ts_int,
        raw_body=webhook_body,
    )

    with client.websocket_connect(f"/api/v1/ws?ticket={ws_ticket}") as ws:
        assert ws.receive_json()["type"] == "connected"
        ws.send_json({"type": "subscribe", "topic": f"farm:{farm_id}"})
        assert ws.receive_json() == {"type": "subscribed", "topic": f"farm:{farm_id}"}

        resp = client.post(
            "/api/v1/telemetry/mqtt-webhook",
            content=webhook_body,
            headers={
                "Content-Type": "application/json",
                "X-LoamGrid-Signature": sig,
                "X-LoamGrid-Timestamp": str(ts_int),
            },
        )
        assert resp.status_code == 200
        body_json = resp.json()
        assert body_json["status"] == "accepted"
        assert body_json["ingested_count"] == 1
        assert body_json["data_kind"] == "observed"
        assert body_json["epistemic_badge"] == "MEASURED"

        ws_frame = ws.receive_json()
        assert ws_frame["type"] == "sensor.reading"
        assert ws_frame["data_kind"] == "observed"
        assert ws_frame["epistemic_badge"] == "MEASURED"
        assert ws_frame["device_id"] == hw_id
        assert ws_frame["reading"]["source_tag"] == "mqtt_webhook"
        assert ws_frame["reading"]["value"] == 33.7

    # Verify DB persistence & zero secret leakage in mqtt_ingest_logs
    with session_factory() as db:
        readings = (
            db.execute(select(SensorReading).where(SensorReading.device_id == uuid.UUID(hw_id)))
            .scalars()
            .all()
        )
        assert len(readings) == 1
        assert readings[0].data_kind == SensorDataKind.OBSERVED
        assert readings[0].source_tag == "mqtt_webhook"

        logs = (
            db.execute(select(MqttIngestLog).where(MqttIngestLog.farm_id == uuid.UUID(farm_id)))
            .scalars()
            .all()
        )
        assert len(logs) == 1
        assert logs[0].status == MqttIngestStatus.ACCEPTED
        assert logs[0].readings_ingested == 1
        assert hw_secret not in (logs[0].error_detail or "")

    # 4. Render sleep cadence throttle: second webhook immediately after -> HTTP 200 throttled_interval
    throttle_resp = client.post(
        "/api/v1/telemetry/mqtt-webhook",
        content=webhook_body,
        headers={
            "Content-Type": "application/json",
            "X-LoamGrid-Signature": sig,
            "X-LoamGrid-Timestamp": str(ts_int),
        },
    )
    assert throttle_resp.status_code == 200
    throttle_json = throttle_resp.json()
    assert throttle_json["status"] == "throttled_interval"
    assert throttle_json["ingested_count"] == 0
    assert throttle_json["next_allowed_in_seconds"] >= 1

    # 5. Out-of-bounds rejection (145.0% moisture) -> 422 & logs rejected_validation
    with session_factory() as db:
        dev_row = db.get(Device, uuid.UUID(hw_id))
        assert dev_row is not None
        dev_row.last_mqtt_ingest_at = now - timedelta(seconds=600)
        db.commit()

    bad_body = json.dumps(
        {
            "topic": topic,
            "payload": {
                "device_secret": hw_secret,
                "readings": [
                    {
                        "metric_code": "soil_moisture_pct",
                        "value": 145.0,
                        "unit": "%",
                        "observed_at": now.isoformat(),
                    }
                ],
            },
        }
    ).encode("utf-8")
    bad_resp = client.post(
        "/api/v1/telemetry/mqtt-webhook",
        content=bad_body,
        headers={
            "Content-Type": "application/json",
            "X-LoamGrid-Webhook-Secret": "emqx-test-webhook-secret",
        },
    )
    assert bad_resp.status_code == 422

    # 6. Webhook targeting virtual device -> 403 & logs rejected_virtual
    vsim_topic = canonical_device_mqtt_topic(farm_id, "VSIM-MQTT-01")
    vsim_body = json.dumps(
        {
            "topic": vsim_topic,
            "payload": {"readings": [{"metric_code": "soil_moisture_pct", "value": 25.0, "unit": "%"}]},
        }
    ).encode("utf-8")
    vsim_hook_resp = client.post(
        "/api/v1/telemetry/mqtt-webhook",
        content=vsim_body,
        headers={
            "Content-Type": "application/json",
            "X-LoamGrid-Webhook-Secret": "emqx-test-webhook-secret",
        },
    )
    assert vsim_hook_resp.status_code == 403
    assert vsim_hook_resp.json()["error"]["details"]["reason"] == "virtual_device_forbidden"

    # 7. Farm MQTT logs endpoint returns bounded history & 24h counters
    logs_resp = client.get(
        f"/api/v1/farms/{farm_id}/mqtt-logs",
        headers=_headers(admin_token),
    )
    assert logs_resp.status_code == 200
    logs_payload = logs_resp.json()
    assert logs_payload["summary_24h"]["accepted_24h"] == 1
    assert logs_payload["summary_24h"]["throttled_24h"] == 1
    assert logs_payload["summary_24h"]["rejected_24h"] == 2
    assert logs_payload["summary_24h"]["retention_days"] == 7
    assert hw_secret not in json.dumps(logs_payload)


def test_mqtt_auth_failures_replay_and_unconfigured_fail_closed(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _, settings = test_context
    _, farm_id, _, hw_created, _ = _setup_farm_parcel_devices(
        client, session_factory, settings, email="mqtt-auth@example.org"
    )
    hw_id = str(hw_created["device"]["id"])  # type: ignore[index]
    hw_secret = str(hw_created["ingest_secret"])
    topic = canonical_device_mqtt_topic(farm_id, "PROBE-MQTT-01")

    # Unconfigured secrets fail closed (503)
    settings.MQTT_WEBHOOK_SECRET = None
    settings.MQTT_HMAC_SECRET = None
    unconf_resp = client.post(
        "/api/v1/telemetry/mqtt-webhook",
        content=b"{}",
        headers={"X-LoamGrid-Webhook-Secret": "anything"},
    )
    assert unconf_resp.status_code == 503

    settings.MQTT_WEBHOOK_SECRET = SecretStr("emqx-auth-secret")
    settings.MQTT_HMAC_SECRET = SecretStr("hmac-auth-secret")

    # Expired HMAC replay timestamp -> 401
    old_ts = int((datetime.now(UTC) - timedelta(seconds=450)).timestamp())
    body = json.dumps(
        {
            "topic": topic,
            "payload": {
                "device_secret": hw_secret,
                "readings": [{"metric_code": "soil_moisture_pct", "value": 24.0, "unit": "%"}],
            },
        }
    ).encode("utf-8")
    old_sig = compute_hmac_signature(
        hmac_secret="hmac-auth-secret",
        timestamp_seconds=old_ts,
        raw_body=body,
    )
    replay_resp = client.post(
        "/api/v1/telemetry/mqtt-webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-LoamGrid-Signature": old_sig,
            "X-LoamGrid-Timestamp": str(old_ts),
        },
    )
    assert replay_resp.status_code == 401

    # Wrong device secret -> 401
    wrong_secret_body = json.dumps(
        {
            "topic": topic,
            "payload": {
                "device_secret": "lgd_wrong_secret_1234",
                "readings": [{"metric_code": "soil_moisture_pct", "value": 24.0, "unit": "%"}],
            },
        }
    ).encode("utf-8")
    wrong_dev_resp = client.post(
        "/api/v1/telemetry/mqtt-webhook",
        content=wrong_secret_body,
        headers={
            "Content-Type": "application/json",
            "X-LoamGrid-Webhook-Secret": "emqx-auth-secret",
        },
    )
    assert wrong_dev_resp.status_code == 401

    # Oversized payload (> MQTT_WEBHOOK_MAX_BYTES) -> 413
    oversized = b"x" * (settings.MQTT_WEBHOOK_MAX_BYTES + 10)
    assert (
        client.post(
            "/api/v1/telemetry/mqtt-webhook",
            content=oversized,
            headers={"X-LoamGrid-Webhook-Secret": "emqx-auth-secret"},
        ).status_code
        == 413
    )

    # Disabled MQTT on device -> 403
    ok_body = json.dumps(
        {
            "topic": topic,
            "payload": {
                "device_secret": hw_secret,
                "readings": [{"metric_code": "soil_moisture_pct", "value": 24.0, "unit": "%"}],
            },
        }
    ).encode("utf-8")
    disabled_resp = client.post(
        "/api/v1/telemetry/mqtt-webhook",
        content=ok_body,
        headers={
            "Content-Type": "application/json",
            "X-LoamGrid-Webhook-Secret": "emqx-auth-secret",
        },
    )
    assert disabled_resp.status_code == 403
    assert disabled_resp.json()["error"]["details"]["reason"] == "device_mqtt_disabled"

    # Confirm device exists untouched
    with session_factory() as db:
        dev = db.get(Device, uuid.UUID(hw_id))
        assert dev is not None
        assert dev.last_mqtt_ingest_at is None


def test_mqtt_bola_matrix_pruner_and_methodology_sync(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, email_adapter, settings = test_context
    admin_token, farm_id, _, hw_created, _ = _setup_farm_parcel_devices(
        client, session_factory, settings, email="mqtt-bola-admin@example.org"
    )
    hw_id = str(hw_created["device"]["id"])  # type: ignore[index]

    farmer_tok = _invite_and_accept(
        client,
        session_factory,
        email_adapter,
        settings,
        farm_id=farm_id,
        admin_token=admin_token,
        email="mqtt-farmer@example.org",
        role="farmer",
    )
    agronomist_tok = _invite_and_accept(
        client,
        session_factory,
        email_adapter,
        settings,
        farm_id=farm_id,
        admin_token=admin_token,
        email="mqtt-agro@example.org",
        role="agronomist",
    )
    researcher_tok = _invite_and_accept(
        client,
        session_factory,
        email_adapter,
        settings,
        farm_id=farm_id,
        admin_token=admin_token,
        email="mqtt-res@example.org",
        role="researcher",
    )
    _, outsider_tok = _create_user(
        session_factory,
        settings,
        email="mqtt-outsider@example.org",
        display_name="Outsider",
    )

    # Farmer & Admin succeed on PARCEL_WRITE MQTT config routes
    assert (
        client.patch(
            f"/api/v1/devices/{hw_id}/mqtt",
            headers=_headers(farmer_tok),
            json={
                "mqtt_enabled": True,
                "mqtt_payload_profile": "flat_kv_json",
                "min_ingest_interval_seconds": 900,
            },
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/devices/{hw_id}/mqtt-config",
            headers=_headers(farmer_tok),
        ).status_code
        == 200
    )

    # Agronomist & Researcher receive 403 on PARCEL_WRITE MQTT config routes
    for ro_tok in (agronomist_tok, researcher_tok, outsider_tok):
        assert (
            client.patch(
                f"/api/v1/devices/{hw_id}/mqtt",
                headers=_headers(ro_tok),
                json={
                    "mqtt_enabled": False,
                    "mqtt_payload_profile": "loamgrid_v1",
                    "min_ingest_interval_seconds": 300,
                },
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/v1/devices/{hw_id}/mqtt-config",
                headers=_headers(ro_tok),
            ).status_code
            == 403
        )

    # Researcher, Agronomist, Farmer, Admin read mqtt-logs (200); Outsider gets 403
    for mem_tok in (admin_token, farmer_tok, agronomist_tok, researcher_tok):
        assert (
            client.get(
                f"/api/v1/farms/{farm_id}/mqtt-logs",
                headers=_headers(mem_tok),
            ).status_code
            == 200
        )
    assert (
        client.get(
            f"/api/v1/farms/{farm_id}/mqtt-logs",
            headers=_headers(outsider_tok),
        ).status_code
        == 403
    )

    # 7-day pruner test: 10-day-old deleted, 2-day-old preserved
    now = datetime.now(UTC)
    with session_factory() as db:
        old_log = MqttIngestLog(
            farm_id=uuid.UUID(farm_id),
            device_id=uuid.UUID(hw_id),
            broker_source="emqx_serverless",
            status=MqttIngestStatus.ACCEPTED,
            readings_received=1,
            readings_ingested=1,
            payload_bytes=120,
            received_at=now - timedelta(days=10),
        )
        recent_log = MqttIngestLog(
            farm_id=uuid.UUID(farm_id),
            device_id=uuid.UUID(hw_id),
            broker_source="emqx_serverless",
            status=MqttIngestStatus.ACCEPTED,
            readings_received=1,
            readings_ingested=1,
            payload_bytes=120,
            received_at=now - timedelta(days=2),
        )
        db.add_all([old_log, recent_log])
        db.commit()
        old_id = old_log.id
        recent_id = recent_log.id

        deleted = prune_old_mqtt_ingest_logs(db, retention_days=7, now=now, commit=True)
        assert deleted == 1
        assert db.get(MqttIngestLog, old_id) is None
        assert db.get(MqttIngestLog, recent_id) is not None

    # Methodology endpoint includes mqtt-webhook-v1.0
    meth_resp = client.get("/api/v1/methodology")
    assert meth_resp.status_code == 200
    formulas = meth_resp.json()["formulas"]
    mqtt_formula = next((f for f in formulas if f["id"] == "mqtt_hardware_gateway"), None)
    assert mqtt_formula is not None
    assert mqtt_formula["method_version"] == "mqtt-webhook-v1.0"
    assert mqtt_formula["data_kind"] == "observed"


def test_mqtt_qos1_duplicate_idempotency_secret_redaction_and_unauth_log_cap(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _, settings = test_context
    settings.MQTT_WEBHOOK_SECRET = SecretStr("emqx-qos1-secret")
    settings.MQTT_HMAC_SECRET = SecretStr("hmac-qos1-secret")

    admin_token, farm_id, _, hw_created, _ = _setup_farm_parcel_devices(
        client, session_factory, settings, email="mqtt-qos1@example.org"
    )
    hw_id = str(hw_created["device"]["id"])  # type: ignore[index]
    hw_secret = str(hw_created["ingest_secret"])
    topic = canonical_device_mqtt_topic(farm_id, "PROBE-MQTT-01")

    enable_resp = client.patch(
        f"/api/v1/devices/{hw_id}/mqtt",
        headers=_headers(admin_token),
        json={
            "mqtt_enabled": True,
            "mqtt_payload_profile": "loamgrid_v1",
            "min_ingest_interval_seconds": 60,
        },
    )
    assert enable_resp.status_code == 200

    obs_ts = (datetime.now(UTC) - timedelta(seconds=10)).isoformat()
    payload_bytes = json.dumps(
        {
            "topic": topic,
            "payload": {
                "device_secret": hw_secret,
                "readings": [
                    {
                        "metric_code": "soil_moisture_pct",
                        "value": 30.5,
                        "unit": "%",
                        "observed_at": obs_ts,
                    }
                ],
            },
        }
    ).encode("utf-8")

    # 1. First QoS 1 delivery via X-LoamGrid-Broker-Source: cf_relay -> accepted (1 row)
    ts1 = int(datetime.now(UTC).timestamp())
    sig1 = compute_hmac_signature(
        hmac_secret="hmac-qos1-secret", timestamp_seconds=ts1, raw_body=payload_bytes
    )
    r1 = client.post(
        "/api/v1/telemetry/mqtt-webhook",
        content=payload_bytes,
        headers={
            "Content-Type": "application/json",
            "X-LoamGrid-Signature": sig1,
            "X-LoamGrid-Timestamp": str(ts1),
            "X-LoamGrid-Broker-Source": "cf_relay",
        },
    )
    assert r1.status_code == 200
    assert r1.json()["status"] == "accepted"
    assert r1.json()["ingested_count"] == 1

    # 2. Rapid duplicate within 60s cadence window -> HTTP 200 throttled_interval
    r_rapid = client.post(
        "/api/v1/telemetry/mqtt-webhook",
        content=payload_bytes,
        headers={
            "Content-Type": "application/json",
            "X-LoamGrid-Signature": sig1,
            "X-LoamGrid-Timestamp": str(ts1),
            "X-LoamGrid-Broker-Source": "cf_relay",
        },
    )
    assert r_rapid.status_code == 200
    assert r_rapid.json()["status"] == "throttled_interval"
    assert r_rapid.json()["ingested_count"] == 0

    # 3. QoS 1 redelivery AFTER interval with identical (device_id, metric_code, observed_at) -> zero 500s, count=1
    with session_factory() as db:
        dev = db.get(Device, uuid.UUID(hw_id))
        assert dev is not None
        dev.last_mqtt_ingest_at = datetime.now(UTC) - timedelta(seconds=120)
        db.commit()

    r_dup_after = client.post(
        "/api/v1/telemetry/mqtt-webhook",
        content=payload_bytes,
        headers={
            "Content-Type": "application/json",
            "X-LoamGrid-Signature": sig1,
            "X-LoamGrid-Timestamp": str(ts1),
            "X-LoamGrid-Broker-Source": "cf_relay",
        },
    )
    assert r_dup_after.status_code == 200
    assert r_dup_after.json()["status"] == "accepted"
    assert r_dup_after.json()["ingested_count"] == 1

    with session_factory() as db:
        rows = (
            db.execute(select(SensorReading).where(SensorReading.device_id == uuid.UUID(hw_id)))
            .scalars()
            .all()
        )
        assert len(rows) == 1
        cf_logs = (
            db.execute(
                select(MqttIngestLog).where(
                    MqttIngestLog.device_id == uuid.UUID(hw_id),
                    MqttIngestLog.broker_source == "cf_relay",
                )
            )
            .scalars()
            .all()
        )
        assert len(cf_logs) >= 2

    # 4. Secret redaction probe in malformed JSON AND out-of-range payload
    probe_secret = "lgd_super_secret_probe_999"
    malformed_raw = (
        f'{{"topic":"{topic}","payload":{{"device_secret":"{probe_secret}","bad":'
    ).encode()
    malformed_resp = client.post(
        "/api/v1/telemetry/mqtt-webhook",
        content=malformed_raw,
        headers={
            "Content-Type": "application/json",
            "X-LoamGrid-Webhook-Secret": "emqx-qos1-secret",
        },
    )
    assert malformed_resp.status_code == 422
    assert probe_secret not in malformed_resp.text

    with session_factory() as db:
        dev = db.get(Device, uuid.UUID(hw_id))
        assert dev is not None
        dev.last_mqtt_ingest_at = datetime.now(UTC) - timedelta(seconds=120)
        db.commit()

    oob_payload = json.dumps(
        {
            "topic": topic,
            "payload": {
                "device_secret": hw_secret,
                "readings": [
                    {
                        "metric_code": "soil_moisture_pct",
                        "value": 999.0,
                        "unit": "%",
                        "observed_at": datetime.now(UTC).isoformat(),
                        "metadata_json": {"leaked": probe_secret},
                    }
                ],
            },
        }
    ).encode("utf-8")
    oob_resp = client.post(
        "/api/v1/telemetry/mqtt-webhook",
        content=oob_payload,
        headers={
            "Content-Type": "application/json",
            "X-LoamGrid-Webhook-Secret": "emqx-qos1-secret",
        },
    )
    assert oob_resp.status_code == 422
    assert probe_secret not in oob_resp.text
    assert hw_secret not in oob_resp.text

    with session_factory() as db:
        all_logs = db.execute(select(MqttIngestLog)).scalars().all()
        for entry in all_logs:
            serialized = json.dumps(
                {
                    "topic": entry.mqtt_topic,
                    "client_id": entry.mqtt_client_id,
                    "device_code": entry.device_code_claimed,
                    "error_code": entry.error_code,
                    "error_detail": entry.error_detail,
                }
            )
            assert probe_secret not in serialized
            assert hw_secret not in serialized

    # 5. Unauthenticated log-flood cap: 15 bad-auth attempts -> all 401, max 10 rejected_auth rows persisted
    for idx in range(15):
        flood_resp = client.post(
            "/api/v1/telemetry/mqtt-webhook",
            content=json.dumps({"topic": topic, "attempt": idx}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-LoamGrid-Webhook-Secret": "wrong-flood-secret",
            },
        )
        assert flood_resp.status_code == 401

    with session_factory() as db:
        auth_rejects = (
            db.execute(
                select(MqttIngestLog).where(
                    MqttIngestLog.status == MqttIngestStatus.REJECTED_AUTH
                )
            )
            .scalars()
            .all()
        )
        assert len(auth_rejects) <= 10
