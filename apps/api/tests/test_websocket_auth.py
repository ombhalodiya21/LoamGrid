# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from starlette.websockets import WebSocketDisconnect

from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.security import create_access_token, create_ws_ticket, hash_password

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
            password_hash=hash_password("WsSecurity2026!"),
            display_name=display_name,
            is_active=True,
            email_verified_at=now,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token, _ = create_access_token(user_id=user.id, email=user.email, settings=settings, now=now)
        return user.id, token


def test_websocket_rejects_missing_invalid_expired_replayed_tickets_and_bad_origin(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _, settings = test_context
    uid, token = _create_user(
        session_factory,
        settings,
        email="ws-auth@example.org",
        display_name="WS Auth User",
    )

    # Unauthenticated ticket endpoint check
    assert client.post("/api/v1/ws/ticket").status_code == 401

    # Missing ticket rejected before accept
    with pytest.raises(WebSocketDisconnect) as exc_missing, client.websocket_connect("/api/v1/ws"):
        pass
    assert exc_missing.value.code == 4401

    # Invalid ticket rejected before accept
    with (
        pytest.raises(WebSocketDisconnect) as exc_invalid,
        client.websocket_connect("/api/v1/ws?ticket=not-a-valid-jwt"),
    ):
        pass
    assert exc_invalid.value.code == 4401

    # Expired ticket rejected before accept
    expired_ticket, _ = create_ws_ticket(
        user_id=uid,
        settings=settings,
        ttl_seconds=1,
        now=datetime.now(UTC) - timedelta(minutes=5),
    )
    with (
        pytest.raises(WebSocketDisconnect) as exc_expired,
        client.websocket_connect(f"/api/v1/ws?ticket={expired_ticket}"),
    ):
        pass
    assert exc_expired.value.code == 4401

    # Invalid Origin rejected before accept (close 1008)
    origin_ticket = client.post(
        "/api/v1/ws/ticket",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["ticket"]
    with (
        pytest.raises(WebSocketDisconnect) as exc_origin,
        client.websocket_connect(
            f"/api/v1/ws?ticket={origin_ticket}",
            headers={"Origin": "https://evil.example.invalid"},
        ),
    ):
        pass
    assert exc_origin.value.code == 1008

    # Single-use ticket: first connection succeeds, second connection with same ticket fails!
    single_use_ticket = client.post(
        "/api/v1/ws/ticket",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["ticket"]

    with client.websocket_connect(
        f"/api/v1/ws?ticket={single_use_ticket}",
        headers={"Origin": "http://localhost:3000"},
    ) as ws:
        hello = ws.receive_json()
        assert hello["type"] == "connected"
        assert hello["user_id"] == str(uid)
        ws.send_json({"type": "ping"})
        pong = ws.receive_json()
        assert pong["type"] == "pong"

    with (
        pytest.raises(WebSocketDisconnect) as exc_replay,
        client.websocket_connect(
            f"/api/v1/ws?ticket={single_use_ticket}",
            headers={"Origin": "http://localhost:3000"},
        ),
    ):
        pass
    assert exc_replay.value.code == 4401


def test_websocket_bola_subscription_and_live_broadcasts(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _, settings = test_context

    _, owner_a_token = _create_user(
        session_factory,
        settings,
        email="ws-owner-a@example.org",
        display_name="Owner A",
    )
    _, owner_b_token = _create_user(
        session_factory,
        settings,
        email="ws-owner-b@example.org",
        display_name="Owner B",
    )

    farm_a = client.post(
        "/api/v1/farms",
        headers={"Authorization": f"Bearer {owner_a_token}"},
        json={"name": "Farm A", "country_code": "US", "timezone": "America/Chicago"},
    ).json()["id"]
    parcel_a = client.post(
        f"/api/v1/farms/{farm_a}/parcels",
        headers={"Authorization": f"Bearer {owner_a_token}"},
        json={"name": "Parcel A", "boundary": SAMPLE_POLYGON},
    ).json()["id"]

    farm_b = client.post(
        "/api/v1/farms",
        headers={"Authorization": f"Bearer {owner_b_token}"},
        json={"name": "Farm B", "country_code": "US", "timezone": "America/Chicago"},
    ).json()["id"]

    vsim_a = client.post(
        f"/api/v1/farms/{farm_a}/devices",
        headers={"Authorization": f"Bearer {owner_a_token}"},
        json={
            "device_code": "VSIM-A1",
            "name": "Virtual Node A1",
            "device_type": "virtual_node",
            "parcel_id": parcel_a,
            "longitude": 70.805,
            "latitude": 22.305,
            "is_virtual": True,
        },
    ).json()["device"]["id"]

    hw_a = client.post(
        f"/api/v1/farms/{farm_a}/devices",
        headers={"Authorization": f"Bearer {owner_a_token}"},
        json={
            "device_code": "HW-A1",
            "name": "Hardware Probe A1",
            "device_type": "soil_probe",
            "parcel_id": parcel_a,
            "longitude": 70.805,
            "latitude": 22.305,
            "is_virtual": False,
        },
    ).json()["device"]["id"]

    ticket_a = client.post(
        "/api/v1/ws/ticket",
        headers={"Authorization": f"Bearer {owner_a_token}"},
    ).json()["ticket"]
    ticket_b = client.post(
        "/api/v1/ws/ticket",
        headers={"Authorization": f"Bearer {owner_b_token}"},
    ).json()["ticket"]

    with client.websocket_connect(f"/api/v1/ws?ticket={ticket_a}") as ws_a:
        assert ws_a.receive_json()["type"] == "connected"
        ws_a.send_json({"type": "subscribe", "topic": f"farm:{farm_a}"})
        sub_a = ws_a.receive_json()
        assert sub_a == {"type": "subscribed", "topic": f"farm:{farm_a}"}

        # Owner A cannot subscribe to Farm B
        ws_a.send_json({"type": "subscribe", "topic": f"farm:{farm_b}"})
        err_a = ws_a.receive_json()
        assert err_a["type"] == "error"
        assert err_a["code"] == "insufficient_scope"

        with client.websocket_connect(f"/api/v1/ws?ticket={ticket_b}") as ws_b:
            assert ws_b.receive_json()["type"] == "connected"
            # Owner B attempts to subscribe to Farm A and Device A -> blocked!
            ws_b.send_json({"type": "subscribe", "topic": f"farm:{farm_a}"})
            assert ws_b.receive_json()["code"] == "insufficient_scope"
            ws_b.send_json({"type": "subscribe", "topic": f"device:{vsim_a}"})
            assert ws_b.receive_json()["code"] == "insufficient_scope"

            # Owner B subscribes only to their own Farm B
            ws_b.send_json({"type": "subscribe", "topic": f"farm:{farm_b}"})
            assert ws_b.receive_json() == {"type": "subscribed", "topic": f"farm:{farm_b}"}

            # Trigger simulate on Farm A -> Owner A receives SYNTHETIC broadcast, Owner B gets nothing
            sim_resp = client.post(
                f"/api/v1/devices/{vsim_a}/simulate",
                headers={"Authorization": f"Bearer {owner_a_token}"},
                json={"scenario": "drought", "steps": 12, "interval_minutes": 60},
            )
            assert sim_resp.status_code == 201

            sim_frame = ws_a.receive_json()
            assert sim_frame["type"] == "sensor.reading"
            assert sim_frame["data_kind"] == "simulated"
            assert sim_frame["epistemic_badge"] == "SYNTHETIC"
            assert sim_frame["device_id"] == vsim_a

            # Trigger manual observed reading on Farm A -> Owner A receives MEASURED broadcast
            obs_ts = (datetime.now(UTC) - timedelta(minutes=2)).replace(microsecond=0).isoformat()
            read_resp = client.post(
                f"/api/v1/devices/{hw_a}/readings",
                headers={"Authorization": f"Bearer {owner_a_token}"},
                json={
                    "readings": [
                        {
                            "metric_code": "soil_moisture_pct",
                            "value": 31.2,
                            "unit": "%",
                            "observed_at": obs_ts,
                        }
                    ]
                },
            )
            assert read_resp.status_code == 201

            obs_frame = ws_a.receive_json()
            assert obs_frame["type"] == "sensor.reading"
            assert obs_frame["data_kind"] == "observed"
            assert obs_frame["epistemic_badge"] == "MEASURED"
            assert obs_frame["reading"]["value"] == 31.2

            # Verify ws_b received ZERO Farm A broadcasts by sending a ping and checking next frame is pong
            ws_b.send_json({"type": "ping"})
            assert ws_b.receive_json()["type"] == "pong"
