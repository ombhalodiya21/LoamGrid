# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import contextlib
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from starlette.websockets import WebSocketDisconnect

from loamgrid_api.services.ws_broker import MAX_TOPICS_PER_SOCKET, MAX_WS_PER_USER, WsTicketStore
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


def test_ws_ticket_store_concurrent_replay_ttl_eviction_and_max_cap() -> None:
    store = WsTicketStore(max_entries=3)
    now = 1_700_000_000.0

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(
            pool.map(
                lambda _: store.consume_jti("race-jti", now + 60.0, now_unix=now),
                range(8),
            )
        )
    assert results.count(True) == 1
    assert results.count(False) == 7

    # Cap max_entries at 3 and evict expired entries (> 120s TTL clamp)
    assert store.consume_jti("jti-1", now + 500.0, now_unix=now) is True
    assert store.consume_jti("jti-2", now + 60.0, now_unix=now) is True
    assert store.consume_jti("jti-3", now + 60.0, now_unix=now) is True
    assert store.tracked_count() == 3

    # Advancing > 120s evicts even long-exp entries cleanly
    assert store.consume_jti("jti-4", now + 200.0, now_unix=now + 125.0) is True
    assert store.tracked_count() == 1


def test_websocket_connection_caps_sequential_release_frame_limits_and_short_lived_db(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _, settings = test_context
    _, token = _create_user(
        session_factory,
        settings,
        email="ws-caps@example.org",
        display_name="WS Caps User",
    )

    # Trailing slash origin normalized identically to CORS_ALLOW_ORIGINS
    t_origin = client.post(
        "/api/v1/ws/ticket",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["ticket"]
    with client.websocket_connect(
        f"/api/v1/ws?ticket={t_origin}",
        headers={"Origin": "http://localhost:3000/"},
    ) as ws:
        assert ws.receive_json()["type"] == "connected"

    # 6 sequential connections for the same user all succeed (confirming clean slot release)
    for _ in range(6):
        seq_ticket = client.post(
            "/api/v1/ws/ticket",
            headers={"Authorization": f"Bearer {token}"},
        ).json()["ticket"]
        with client.websocket_connect(f"/api/v1/ws?ticket={seq_ticket}") as ws:
            assert ws.receive_json()["type"] == "connected"

    # 5 simultaneous connections succeed; 6th simultaneous connection is rejected cleanly
    tickets = [
        client.post(
            "/api/v1/ws/ticket",
            headers={"Authorization": f"Bearer {token}"},
        ).json()["ticket"]
        for _ in range(MAX_WS_PER_USER + 1)
    ]
    with contextlib.ExitStack() as stack:
        open_sockets = [
            stack.enter_context(client.websocket_connect(f"/api/v1/ws?ticket={tickets[i]}"))
            for i in range(MAX_WS_PER_USER)
        ]
        for ws in open_sockets:
            assert ws.receive_json()["type"] == "connected"

        with (
            pytest.raises(WebSocketDisconnect) as exc_cap,
            client.websocket_connect(f"/api/v1/ws?ticket={tickets[MAX_WS_PER_USER]}"),
        ):
            pass
        assert exc_cap.value.code in {1008, 4429}

        # Frame limits & malformed JSON handling
        ws0 = open_sockets[0]
        ws0.send_text("{not-json")
        assert ws0.receive_json()["code"] == "invalid_frame"

        ws0.send_text("[" + '"x",' * 2000 + '"y"]')
        assert ws0.receive_json()["code"] == "frame_too_large"

        # Non-member farms do not consume topic slots
        for _idx in range(MAX_TOPICS_PER_SOCKET):
            ws0.send_json({"type": "subscribe", "topic": f"farm:{uuid.uuid4()}"})
            # Non-member farms return insufficient_scope without consuming a slot; test slot limit on own farms:
            assert ws0.receive_json()["type"] == "error"

    # Create 21 owned farms to test MAX_TOPICS_PER_SOCKET = 20 directly
    farm_ids: list[str] = []
    for idx in range(MAX_TOPICS_PER_SOCKET + 1):
        resp = client.post(
            "/api/v1/farms",
            headers={"Authorization": f"Bearer {token}"},
            json={"name": f"Cap Farm {idx}", "country_code": "US", "timezone": "UTC"},
        )
        assert resp.status_code == 201
        farm_ids.append(resp.json()["id"])

    cap_ticket = client.post(
        "/api/v1/ws/ticket",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["ticket"]

    # Track session checkouts while idle WS is connected -> must drop to 0 after handshake & subscribe
    app_state = client.app.state  # type: ignore[union-attr]
    orig_factory = app_state.session_factory
    active_sessions = {"count": 0}

    class _TrackingSessionFactory:
        def __call__(self) -> object:
            ctx = orig_factory()
            active_sessions["count"] += 1

            class _Proxy:
                def __enter__(self) -> Session:
                    return ctx.__enter__()

                def __exit__(self, *args: object) -> object:
                    try:
                        return ctx.__exit__(*args)
                    finally:
                        active_sessions["count"] -= 1

            return _Proxy()

    app_state.session_factory = _TrackingSessionFactory()
    try:
        with client.websocket_connect(f"/api/v1/ws?ticket={cap_ticket}") as ws:
            assert ws.receive_json()["type"] == "connected"
            assert active_sessions["count"] == 0

            for idx in range(MAX_TOPICS_PER_SOCKET):
                ws.send_json({"type": "subscribe", "topic": f"farm:{farm_ids[idx]}"})
                assert ws.receive_json() == {"type": "subscribed", "topic": f"farm:{farm_ids[idx]}"}
                assert active_sessions["count"] == 0

            ws.send_json({"type": "subscribe", "topic": f"farm:{farm_ids[MAX_TOPICS_PER_SOCKET]}"})
            limit_err = ws.receive_json()
            assert limit_err["type"] == "error"
            assert limit_err["code"] == "topic_limit_exceeded"
            assert active_sessions["count"] == 0
    finally:
        app_state.session_factory = orig_factory


def test_websocket_live_member_suspension_removal_and_auth_revocation(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, email_adapter, settings = test_context
    _, admin_token = _create_user(
        session_factory,
        settings,
        email="ws-revoke-admin@example.org",
        display_name="Revoke Admin",
    )
    member_id_uid, member_token = _create_user(
        session_factory,
        settings,
        email="ws-revoke-member@example.org",
        display_name="Revoke Member",
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"name": "Live Revoke Farm", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]
    parcel_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"name": "Revoke Block", "boundary": SAMPLE_POLYGON},
    ).json()["id"]
    vsim_id = client.post(
        f"/api/v1/farms/{farm_id}/devices",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "device_code": "VSIM-REV",
            "name": "Virtual Revoke Node",
            "device_type": "virtual_node",
            "parcel_id": parcel_id,
            "longitude": 70.805,
            "latitude": 22.305,
            "is_virtual": True,
        },
    ).json()["device"]["id"]

    inv_resp = client.post(
        f"/api/v1/farms/{farm_id}/invitations",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"email": "ws-revoke-member@example.org", "role": "researcher"},
    )
    assert inv_resp.status_code == 201
    raw_body = email_adapter.sent[-1].text_body  # type: ignore[attr-defined]
    raw_token = raw_body[raw_body.index("token=") + 6 :].split()[0].strip()
    acc_resp = client.post(
        "/api/v1/invitations/accept",
        headers={"Authorization": f"Bearer {member_token}"},
        json={"token": raw_token},
    )
    assert acc_resp.status_code == 200

    members = client.get(
        f"/api/v1/farms/{farm_id}/members",
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()["items"]
    member_record = next(m for m in members if m["user_id"] == str(member_id_uid))

    member_ticket = client.post(
        "/api/v1/ws/ticket",
        headers={"Authorization": f"Bearer {member_token}"},
    ).json()["ticket"]

    with client.websocket_connect(f"/api/v1/ws?ticket={member_ticket}") as ws_member:
        assert ws_member.receive_json()["type"] == "connected"
        ws_member.send_json({"type": "subscribe", "topic": f"farm:{farm_id}"})
        assert ws_member.receive_json() == {"type": "subscribed", "topic": f"farm:{farm_id}"}
        ws_member.send_json({"type": "subscribe", "topic": f"device:{vsim_id}"})
        assert ws_member.receive_json() == {"type": "subscribed", "topic": f"device:{vsim_id}"}

        # Before suspension: member receives simulation broadcast
        assert (
            client.post(
                f"/api/v1/devices/{vsim_id}/simulate",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={"scenario": "drought", "steps": 12, "interval_minutes": 60},
            ).status_code
            == 201
        )
        assert ws_member.receive_json()["type"] == "sensor.reading"

        # Suspend member -> immediately revokes farm & farm-device WS subscriptions!
        suspend_resp = client.patch(
            f"/api/v1/farms/{farm_id}/members/{member_record['id']}",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"status": "suspended"},
        )
        assert suspend_resp.status_code == 200

        # Trigger another simulation -> suspended member must receive ZERO broadcasts!
        assert (
            client.post(
                f"/api/v1/devices/{vsim_id}/simulate",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={"scenario": "rain", "steps": 12, "interval_minutes": 60},
            ).status_code
            == 201
        )
        ws_member.send_json({"type": "ping"})
        assert ws_member.receive_json()["type"] == "pong"

    # Re-activate and test remove_member + logout disconnect_user_sync
    assert (
        client.patch(
            f"/api/v1/farms/{farm_id}/members/{member_record['id']}",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"status": "active"},
        ).status_code
        == 200
    )

    member_ticket_2 = client.post(
        "/api/v1/ws/ticket",
        headers={"Authorization": f"Bearer {member_token}"},
    ).json()["ticket"]
    with client.websocket_connect(f"/api/v1/ws?ticket={member_ticket_2}") as ws_member2:
        assert ws_member2.receive_json()["type"] == "connected"
        ws_member2.send_json({"type": "subscribe", "topic": f"farm:{farm_id}"})
        assert ws_member2.receive_json() == {"type": "subscribed", "topic": f"farm:{farm_id}"}

        assert (
            client.delete(
                f"/api/v1/farms/{farm_id}/members/{member_record['id']}",
                headers={"Authorization": f"Bearer {admin_token}"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/devices/{vsim_id}/simulate",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={"scenario": "irrigation", "steps": 12, "interval_minutes": 60},
            ).status_code
            == 201
        )
        ws_member2.send_json({"type": "ping"})
        assert ws_member2.receive_json()["type"] == "pong"

    # Verify disconnect_user_sync closes active connections on broker cleanly
    broker = client.app.state.ws_broker  # type: ignore[union-attr]
    t3 = client.post(
        "/api/v1/ws/ticket",
        headers={"Authorization": f"Bearer {member_token}"},
    ).json()["ticket"]
    with client.websocket_connect(f"/api/v1/ws?ticket={t3}") as ws_logout:
        assert ws_logout.receive_json()["type"] == "connected"
        # Simulate logout / password reset revocation
        closed_count = broker.disconnect_user_sync(member_id_uid)
        assert closed_count == 1
        time.sleep(0.05)
        with pytest.raises(WebSocketDisconnect):
            ws_logout.receive_json()
