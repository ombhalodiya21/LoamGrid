# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hmac
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.telemetry import Device, SensorDataKind, SensorReading
from loamgrid_core.security import create_access_token, hash_password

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
            password_hash=hash_password("TelemetryTest2026!"),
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


def _invite_and_accept_role(
    client: TestClient,
    session_factory: sessionmaker[Session],
    email_adapter: object,
    settings: Settings,
    *,
    farm_id: str,
    admin_token: str,
    invitee_email: str,
    role: str,
) -> tuple[uuid.UUID, str]:
    uid, tok = _create_user(
        session_factory,
        settings,
        email=invitee_email,
        display_name=f"{role.title()} Member",
    )
    inv_resp = client.post(
        f"/api/v1/farms/{farm_id}/invitations",
        headers=_headers(admin_token),
        json={"email": invitee_email, "role": role},
    )
    assert inv_resp.status_code == 201
    sent_messages = email_adapter.sent  # type: ignore[attr-defined]
    raw_body = sent_messages[-1].text_body
    token_marker = "token="
    start_idx = raw_body.index(token_marker) + len(token_marker)
    raw_token = raw_body[start_idx:].split()[0].strip()

    acc_resp = client.post(
        "/api/v1/invitations/accept",
        headers=_headers(tok),
        json={"token": raw_token},
    )
    assert acc_resp.status_code == 200
    return uid, tok


def _setup_farm_and_parcel(
    client: TestClient,
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    email: str = "owner-telemetry@example.org",
) -> tuple[str, str, str]:
    _, admin_token = _create_user(
        session_factory,
        settings,
        email=email,
        display_name="Farm Admin",
    )
    farm_resp = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Telemetry Test Farm", "country_code": "IN", "timezone": "Asia/Kolkata"},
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
    return admin_token, farm_id, parcel_id


def test_device_proximity_credentials_epistemic_firewall_and_mqtt_ingest(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _, settings = test_context
    admin_token, farm_id, parcel_id = _setup_farm_and_parcel(client, session_factory, settings)

    # 90 m outside parcel boundary -> 422 device_point_outside_parcel
    # ~0.00081 deg south of lat 22.300 is ~90 m
    far_resp = client.post(
        f"/api/v1/farms/{farm_id}/devices",
        headers=_headers(admin_token),
        json={
            "device_code": "SENS-FAR",
            "name": "Too Far Probe",
            "device_type": "soil_probe",
            "parcel_id": parcel_id,
            "longitude": 70.805,
            "latitude": 22.29915,
            "is_virtual": False,
        },
    )
    assert far_resp.status_code == 422
    assert far_resp.json()["error"]["details"]["reason"] == "device_point_outside_parcel"

    # 35 m outside parcel boundary -> 201 with within_parcel_boundary = False
    # ~0.000315 deg south of lat 22.300 is ~35 m
    near_resp = client.post(
        f"/api/v1/farms/{farm_id}/devices",
        headers=_headers(admin_token),
        json={
            "device_code": "SENS-001",
            "name": "Edge Soil Probe",
            "device_type": "soil_probe",
            "parcel_id": parcel_id,
            "longitude": 70.805,
            "latitude": 22.299685,
            "is_virtual": False,
        },
    )
    assert near_resp.status_code == 201
    near_body = near_resp.json()
    hw_id = near_body["device"]["id"]
    ingest_secret = near_body["ingest_secret"]
    assert ingest_secret and ingest_secret.startswith("lgd_")
    assert near_body["device"]["within_parcel_boundary"] is False
    assert "credential_hash" not in near_body["device"]

    # Subsequent list never leaks ingest_secret or credential_hash
    list_resp = client.get(
        f"/api/v1/farms/{farm_id}/devices",
        headers=_headers(admin_token),
    )
    assert list_resp.status_code == 200
    listed_hw = list_resp.json()["items"][0]
    assert "ingest_secret" not in listed_hw
    assert "credential_hash" not in listed_hw

    with session_factory() as db:
        db_hw = db.get(Device, uuid.UUID(hw_id))
        assert db_hw is not None
        assert db_hw.credential_hash is not None
        assert db_hw.credential_hash != ingest_secret

    # Register virtual simulator node inside parcel
    vsim_resp = client.post(
        f"/api/v1/farms/{farm_id}/devices",
        headers=_headers(admin_token),
        json={
            "device_code": "VSIM-001",
            "name": "Virtual Probe Alpha",
            "device_type": "virtual_node",
            "parcel_id": parcel_id,
            "longitude": 70.805,
            "latitude": 22.305,
            "is_virtual": True,
        },
    )
    assert vsim_resp.status_code == 201
    assert vsim_resp.json()["ingest_secret"] is None
    assert vsim_resp.json()["device"]["within_parcel_boundary"] is True
    vsim_id = vsim_resp.json()["device"]["id"]

    # Epistemic firewall: manual observed readings rejected on virtual device
    obs_ts = (datetime.now(UTC) - timedelta(minutes=15)).replace(microsecond=0).isoformat()
    bad_manual = client.post(
        f"/api/v1/devices/{vsim_id}/readings",
        headers=_headers(admin_token),
        json={
            "readings": [
                {
                    "metric_code": "soil_moisture_pct",
                    "value": 28.4,
                    "unit": "%",
                    "observed_at": obs_ts,
                }
            ]
        },
    )
    assert bad_manual.status_code == 422
    assert bad_manual.json()["error"]["details"]["reason"] == "virtual_device_cannot_ingest_observed"

    # Epistemic firewall: simulate rejected on physical hardware device
    bad_sim = client.post(
        f"/api/v1/devices/{hw_id}/simulate",
        headers=_headers(admin_token),
        json={"scenario": "drought", "steps": 12, "interval_minutes": 60},
    )
    assert bad_sim.status_code == 422
    assert bad_sim.json()["error"]["details"]["reason"] == "non_virtual_device_cannot_simulate"

    # Rotate hardware credential invalidates old secret
    rot_resp = client.post(
        f"/api/v1/devices/{hw_id}/rotate-credential",
        headers=_headers(admin_token),
    )
    assert rot_resp.status_code == 200
    new_secret = rot_resp.json()["ingest_secret"]
    assert new_secret != ingest_secret

    # Old secret rejected with 401
    bad_ingest = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Code": "SENS-001", "X-Device-Secret": ingest_secret},
        json={
            "readings": [
                {
                    "metric_code": "soil_moisture_pct",
                    "value": 27.1,
                    "unit": "%",
                    "observed_at": obs_ts,
                }
            ]
        },
    )
    assert bad_ingest.status_code == 401

    # New secret succeeds and deduplicates idempotently on repeated timestamp
    good_ingest = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Code": "SENS-001", "X-Device-Secret": new_secret},
        json={
            "readings": [
                {
                    "metric_code": "soil_moisture_pct",
                    "value": 27.1,
                    "unit": "%",
                    "observed_at": obs_ts,
                }
            ]
        },
    )
    assert good_ingest.status_code == 201
    assert good_ingest.json()["provenance"]["epistemic_badge"] == "MEASURED"

    dedupe_ingest = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Code": "SENS-001", "X-Device-Secret": new_secret},
        json={
            "readings": [
                {
                    "metric_code": "soil_moisture_pct",
                    "value": 27.8,
                    "unit": "%",
                    "observed_at": obs_ts,
                }
            ]
        },
    )
    assert dedupe_ingest.status_code == 201
    with session_factory() as db:
        obs_rows = (
            db.execute(
                select(SensorReading).where(
                    SensorReading.device_id == uuid.UUID(hw_id),
                    SensorReading.metric_code == "soil_moisture_pct",
                )
            )
            .scalars()
            .all()
        )
        assert len(obs_rows) == 1
        assert obs_rows[0].value == 27.8

    # Run virtual simulation on VSIM-001 -> strictly SYNTHETIC
    sim_resp = client.post(
        f"/api/v1/devices/{vsim_id}/simulate",
        headers=_headers(admin_token),
        json={"scenario": "rain", "steps": 12, "interval_minutes": 60},
    )
    assert sim_resp.status_code == 201
    sim_body = sim_resp.json()
    assert sim_body["provenance"]["data_kind"] == "simulated"
    assert sim_body["provenance"]["epistemic_badge"] == "SYNTHETIC"
    assert sim_body["data"]["generated_count"] == 12 * 5

    # /parcels/{id}/sensors returns observed_series (MEASURED) and simulated_series (SYNTHETIC) strictly separated
    sensors_resp = client.get(
        f"/api/v1/parcels/{parcel_id}/sensors",
        headers=_headers(admin_token),
    )
    assert sensors_resp.status_code == 200
    sensors = sensors_resp.json()
    assert sensors["observed_series"]["provenance"]["epistemic_badge"] == "MEASURED"
    assert sensors["simulated_series"]["provenance"]["epistemic_badge"] == "SYNTHETIC"
    assert len(sensors["observed_series"]["data"]["readings"]) == 1
    assert all(r["data_kind"] == "observed" for r in sensors["observed_series"]["data"]["readings"])
    assert len(sensors["simulated_series"]["data"]["readings"]) == 60
    assert all(r["data_kind"] == "simulated" for r in sensors["simulated_series"]["data"]["readings"])

    # Archive device allows reusing device_code
    arch_resp = client.delete(f"/api/v1/devices/{hw_id}", headers=_headers(admin_token))
    assert arch_resp.status_code == 200
    reuse_resp = client.post(
        f"/api/v1/farms/{farm_id}/devices",
        headers=_headers(admin_token),
        json={
            "device_code": "SENS-001",
            "name": "Replacement Probe",
            "device_type": "soil_probe",
            "parcel_id": parcel_id,
            "longitude": 70.805,
            "latitude": 22.305,
            "is_virtual": False,
        },
    )
    assert reuse_resp.status_code == 201


def test_telemetry_bola_role_matrix_and_methodology_sync(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, email_adapter, settings = test_context
    admin_token, farm_id, parcel_id = _setup_farm_and_parcel(
        client,
        session_factory,
        settings,
        email="admin-bola@example.org",
    )

    _, researcher_token = _invite_and_accept_role(
        client,
        session_factory,
        email_adapter,
        settings,
        farm_id=farm_id,
        admin_token=admin_token,
        invitee_email="researcher-telemetry@example.org",
        role="researcher",
    )
    _, agronomist_token = _invite_and_accept_role(
        client,
        session_factory,
        email_adapter,
        settings,
        farm_id=farm_id,
        admin_token=admin_token,
        invitee_email="agronomist-telemetry@example.org",
        role="agronomist",
    )
    _, outsider_token = _create_user(
        session_factory,
        settings,
        email="outsider-telemetry@example.org",
        display_name="Outsider",
    )

    # Admin creates hardware + virtual devices
    hw_id = client.post(
        f"/api/v1/farms/{farm_id}/devices",
        headers=_headers(admin_token),
        json={
            "device_code": "HW-BOLA",
            "name": "Hardware BOLA",
            "device_type": "weather_station",
            "parcel_id": parcel_id,
            "longitude": 70.805,
            "latitude": 22.305,
            "is_virtual": False,
        },
    ).json()["device"]["id"]

    vsim_id = client.post(
        f"/api/v1/farms/{farm_id}/devices",
        headers=_headers(admin_token),
        json={
            "device_code": "VSIM-BOLA",
            "name": "Virtual BOLA",
            "device_type": "virtual_node",
            "parcel_id": parcel_id,
            "longitude": 70.805,
            "latitude": 22.305,
            "is_virtual": True,
        },
    ).json()["device"]["id"]

    # Researcher can read sensors & devices (200)
    assert (
        client.get(f"/api/v1/parcels/{parcel_id}/sensors", headers=_headers(researcher_token)).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/farms/{farm_id}/devices", headers=_headers(researcher_token)).status_code
        == 200
    )

    # Researcher gets 403 on create, manual reading, and simulate
    assert (
        client.post(
            f"/api/v1/farms/{farm_id}/devices",
            headers=_headers(researcher_token),
            json={
                "device_code": "RES-DENY",
                "name": "Denied",
                "device_type": "soil_probe",
                "parcel_id": parcel_id,
                "longitude": 70.805,
                "latitude": 22.305,
            },
        ).status_code
        == 403
    )
    obs_ts = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    assert (
        client.post(
            f"/api/v1/devices/{hw_id}/readings",
            headers=_headers(researcher_token),
            json={
                "readings": [
                    {
                        "metric_code": "air_temp_c",
                        "value": 25.0,
                        "unit": "C",
                        "observed_at": obs_ts,
                    }
                ]
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/devices/{vsim_id}/simulate",
            headers=_headers(researcher_token),
            json={"scenario": "drought", "steps": 12, "interval_minutes": 60},
        ).status_code
        == 403
    )

    # Agronomist gets 403 on PARCEL_WRITE (create/rotate/archive) but succeeds on OPERATIONS_WRITE
    assert (
        client.post(
            f"/api/v1/farms/{farm_id}/devices",
            headers=_headers(agronomist_token),
            json={
                "device_code": "AGRO-DENY",
                "name": "Denied",
                "device_type": "soil_probe",
                "parcel_id": parcel_id,
                "longitude": 70.805,
                "latitude": 22.305,
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/devices/{hw_id}/readings",
            headers=_headers(agronomist_token),
            json={
                "readings": [
                    {
                        "metric_code": "air_temp_c",
                        "value": 25.0,
                        "unit": "C",
                        "observed_at": obs_ts,
                    }
                ]
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/devices/{vsim_id}/simulate",
            headers=_headers(agronomist_token),
            json={"scenario": "irrigation", "steps": 12, "interval_minutes": 60},
        ).status_code
        == 201
    )

    # Outsider gets 403 everywhere
    assert (
        client.get(f"/api/v1/parcels/{parcel_id}/sensors", headers=_headers(outsider_token)).status_code
        == 403
    )
    assert (
        client.get(f"/api/v1/farms/{farm_id}/devices", headers=_headers(outsider_token)).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/devices/{vsim_id}/simulate",
            headers=_headers(outsider_token),
            json={"scenario": "drought", "steps": 12, "interval_minutes": 60},
        ).status_code
        == 403
    )

    # Methodology sync includes telemetry_ingest and virtual_sensor_simulator
    meth = client.get("/api/v1/methodology")
    assert meth.status_code == 200
    formula_ids = {f["id"] for f in meth.json()["formulas"]}
    assert "telemetry_ingest" in formula_ids
    assert "virtual_sensor_simulator" in formula_ids


def test_mqtt_ingest_constant_time_guards_archived_farm_body_cap_and_rate_limit(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, session_factory, _, settings = test_context
    admin_token, farm_id, parcel_id = _setup_farm_and_parcel(
        client,
        session_factory,
        settings,
        email="mqtt-guard@example.org",
    )

    hw_resp = client.post(
        f"/api/v1/farms/{farm_id}/devices",
        headers=_headers(admin_token),
        json={
            "device_code": "SENS-TIMING",
            "name": "Timing Probe",
            "device_type": "soil_probe",
            "parcel_id": parcel_id,
            "longitude": 70.805,
            "latitude": 22.305,
            "is_virtual": False,
        },
    ).json()
    hw_id = hw_resp["device"]["id"]
    hw_secret = hw_resp["ingest_secret"]

    vsim_resp = client.post(
        f"/api/v1/farms/{farm_id}/devices",
        headers=_headers(admin_token),
        json={
            "device_code": "VSIM-INGEST",
            "name": "Virtual Node",
            "device_type": "virtual_node",
            "parcel_id": parcel_id,
            "longitude": 70.805,
            "latitude": 22.305,
            "is_virtual": True,
        },
    ).json()
    vsim_id = vsim_resp["device"]["id"]

    # Spy on hmac.compare_digest to confirm constant-time comparison runs even for unknown device_code
    compare_calls: list[tuple[str, str]] = []
    real_compare = hmac.compare_digest

    def _spy_compare(a: str, b: str) -> bool:
        compare_calls.append((str(a), str(b)))
        return real_compare(a, b)

    monkeypatch.setattr(hmac, "compare_digest", _spy_compare)
    obs_ts = (datetime.now(UTC) - timedelta(minutes=2)).isoformat()
    sample_body = {
        "readings": [
            {
                "metric_code": "soil_moisture_pct",
                "value": 26.5,
                "unit": "%",
                "observed_at": obs_ts,
            }
        ]
    }

    unknown_resp = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Code": "UNKNOWN-CODE", "X-Device-Secret": "bogus-secret"},
        json=sample_body,
    )
    assert unknown_resp.status_code == 401
    assert len(compare_calls) == 1
    assert len(compare_calls[0][0]) == 64
    assert len(compare_calls[0][1]) == 64

    # Virtual node with injected credential_hash is still rejected uniformly with 403
    with session_factory() as db:
        vsim_row = db.get(Device, uuid.UUID(vsim_id))
        assert vsim_row is not None
        from loamgrid_core.security import hash_opaque_token

        vsim_row.credential_hash = hash_opaque_token("forced-virtual-secret")
        db.commit()

    virt_ingest = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Code": "VSIM-INGEST", "X-Device-Secret": "forced-virtual-secret"},
        json=sample_body,
    )
    assert virt_ingest.status_code == 403

    # Inactive device rejected with 403
    assert (
        client.patch(
            f"/api/v1/devices/{hw_id}",
            headers=_headers(admin_token),
            json={"status": "inactive"},
        ).status_code
        == 200
    )
    inactive_ingest = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Code": "SENS-TIMING", "X-Device-Secret": hw_secret},
        json=sample_body,
    )
    assert inactive_ingest.status_code == 403

    # Reactivate device, then archive parent farm -> rejected with 403
    assert (
        client.patch(
            f"/api/v1/devices/{hw_id}",
            headers=_headers(admin_token),
            json={"status": "active"},
        ).status_code
        == 200
    )
    assert (
        client.delete(
            f"/api/v1/farms/{farm_id}",
            headers=_headers(admin_token),
        ).status_code
        == 200
    )
    archived_farm_ingest = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Code": "SENS-TIMING", "X-Device-Secret": hw_secret},
        json=sample_body,
    )
    assert archived_farm_ingest.status_code == 403

    # > 256 KB body guard returns 413 before parsing
    oversized = {
        "readings": [
            {
                "metric_code": "soil_moisture_pct",
                "value": 25.0,
                "unit": "%",
                "observed_at": obs_ts,
                "metadata_json": {"blob": "x" * (270 * 1024)},
            }
        ]
    }
    oversized_resp = client.post(
        "/api/v1/telemetry/ingest",
        headers={"X-Device-Code": "SENS-TIMING", "X-Device-Secret": hw_secret},
        json=oversized,
    )
    assert oversized_resp.status_code == 413

    # Sliding-window rate limit triggers 429 rate_limited + Retry-After
    rate_code = "SENS-RATE-LIMIT"
    saw_429 = False
    for _ in range(65):
        r = client.post(
            "/api/v1/telemetry/ingest",
            headers={"X-Device-Code": rate_code, "X-Device-Secret": "bad"},
            json=sample_body,
        )
        if r.status_code == 429:
            assert r.json()["error"]["code"] == "rate_limited"
            assert int(r.headers["Retry-After"]) >= 1
            saw_429 = True
            break
    assert saw_429


def test_clear_previous_simulated_never_touches_observed_and_code_reuse(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _, settings = test_context
    admin_token, farm_id, parcel_id = _setup_farm_and_parcel(
        client,
        session_factory,
        settings,
        email="isolation-audit@example.org",
    )

    hw_id = client.post(
        f"/api/v1/farms/{farm_id}/devices",
        headers=_headers(admin_token),
        json={
            "device_code": "SENS-001",
            "name": "Physical Probe",
            "device_type": "soil_probe",
            "parcel_id": parcel_id,
            "longitude": 70.805,
            "latitude": 22.305,
            "is_virtual": False,
        },
    ).json()["device"]["id"]

    vsim_id = client.post(
        f"/api/v1/farms/{farm_id}/devices",
        headers=_headers(admin_token),
        json={
            "device_code": "VSIM-ISO",
            "name": "Virtual Node",
            "device_type": "virtual_node",
            "parcel_id": parcel_id,
            "longitude": 70.805,
            "latitude": 22.305,
            "is_virtual": True,
        },
    ).json()["device"]["id"]

    obs_ts = (datetime.now(UTC) - timedelta(minutes=10)).isoformat()
    assert (
        client.post(
            f"/api/v1/devices/{hw_id}/readings",
            headers=_headers(admin_token),
            json={
                "readings": [
                    {
                        "metric_code": "soil_moisture_pct",
                        "value": 33.3,
                        "unit": "%",
                        "observed_at": obs_ts,
                    }
                ]
            },
        ).status_code
        == 201
    )

    assert (
        client.post(
            f"/api/v1/devices/{vsim_id}/simulate",
            headers=_headers(admin_token),
            json={"scenario": "drought", "steps": 12, "interval_minutes": 60, "clear_previous_simulated": True},
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/devices/{vsim_id}/simulate",
            headers=_headers(admin_token),
            json={"scenario": "rain", "steps": 12, "interval_minutes": 60, "clear_previous_simulated": True},
        ).status_code
        == 201
    )

    with session_factory() as db:
        obs_rows = (
            db.execute(
                select(SensorReading).where(SensorReading.data_kind == SensorDataKind.OBSERVED)
            )
            .scalars()
            .all()
        )
        sim_rows = (
            db.execute(
                select(SensorReading).where(SensorReading.data_kind == SensorDataKind.SIMULATED)
            )
            .scalars()
            .all()
        )
        assert len(obs_rows) == 1
        assert obs_rows[0].value == 33.3
        assert len(sim_rows) == 60
        assert all(r.scenario_name == "rain" for r in sim_rows)

    # Archive SENS-001 and immediately create a new SENS-001 on the same farm
    assert client.delete(f"/api/v1/devices/{hw_id}", headers=_headers(admin_token)).status_code == 200
    recreate = client.post(
        f"/api/v1/farms/{farm_id}/devices",
        headers=_headers(admin_token),
        json={
            "device_code": "SENS-001",
            "name": "Replacement SENS-001",
            "device_type": "soil_probe",
            "parcel_id": parcel_id,
            "longitude": 70.805,
            "latitude": 22.305,
            "is_virtual": False,
        },
    )
    assert recreate.status_code == 201
    assert recreate.json()["device"]["id"] != hw_id
