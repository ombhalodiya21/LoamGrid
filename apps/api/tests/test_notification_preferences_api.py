# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_api.dependencies.rate_limit import reset_rate_limiter
from loamgrid_core.adapters.email import EmailMessage
from loamgrid_core.config import Settings
from loamgrid_core.models.advisories import DigestDelivery
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm, FarmMembership, FarmQuota, FarmRole, MembershipStatus
from loamgrid_core.security import hash_password


class _EmailRecorder:
    sent: list[EmailMessage]


def _register_and_login(
    client: TestClient,
    session_factory: sessionmaker[Session],
    *,
    email: str,
    display_name: str,
) -> tuple[str, uuid.UUID]:
    with session_factory() as db:
        user = User(
            email=email,
            password_hash=hash_password("ValidTestPass2026!"),
            display_name=display_name,
            is_active=True,
            email_verified_at=datetime.now(UTC),
        )
        db.add(user)
        db.commit()
        user_id = user.id

    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "ValidTestPass2026!"},
    )
    assert res.status_code == 200
    return str(res.json()["access_token"]), user_id


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-LoamGrid-CSRF": "1"}


@pytest.fixture(autouse=True)
def _clean_rl() -> Iterator[None]:
    reset_rate_limiter()
    yield
    reset_rate_limiter()


def test_notification_preferences_opt_in_researcher_and_test_digest(
    test_context: tuple[TestClient, sessionmaker[Session], _EmailRecorder, Settings],
) -> None:
    client, session_factory, email_adapter, _settings = test_context

    admin_tok, admin_id = _register_and_login(
        client, session_factory, email="pref-admin@example.org", display_name="Pref Admin"
    )
    res_tok, res_id = _register_and_login(
        client, session_factory, email="pref-res@example.org", display_name="Pref Researcher"
    )
    outsider_tok, _outsider_id = _register_and_login(
        client, session_factory, email="pref-outsider@example.org", display_name="Outsider"
    )

    with session_factory() as db:
        farm = Farm(
            name="Digest Prefs Farm",
            country_code="IN",
            timezone="Asia/Kolkata",
            owner_user_id=admin_id,
        )
        db.add(farm)
        db.flush()
        db.add(
            FarmQuota(
                farm_id=farm.id,
                max_parcels=25,
                max_parcel_area_ha=2500.0,
                max_total_area_ha=10000.0,
                max_daily_stac_jobs=20,
                max_storage_mb=250,
            )
        )
        db.add(
            FarmMembership(
                farm_id=farm.id,
                user_id=admin_id,
                role=FarmRole.ADMIN,
                status=MembershipStatus.ACTIVE,
            )
        )
        db.add(
            FarmMembership(
                farm_id=farm.id,
                user_id=res_id,
                role=FarmRole.RESEARCHER,
                status=MembershipStatus.ACTIVE,
            )
        )
        db.commit()
        farm_id = farm.id

    # Outsider receives 403
    assert (
        client.get(
            f"/api/v1/farms/{farm_id}/notification-preferences",
            headers=_auth_headers(outsider_tok),
        ).status_code
        == 403
    )

    # Default preference is strictly opt-in ('off')
    default_pref = client.get(
        f"/api/v1/farms/{farm_id}/notification-preferences",
        headers=_auth_headers(res_tok),
    )
    assert default_pref.status_code == 200
    assert default_pref.json()["digest_frequency"] == "off"
    assert default_pref.json()["farm_timezone"] == "Asia/Kolkata"

    # Researcher CAN update their own digest preference without affecting admin
    patch_res = client.patch(
        f"/api/v1/farms/{farm_id}/notification-preferences",
        headers=_auth_headers(res_tok),
        json={
            "digest_frequency": "weekly",
            "digest_hour_local": 8,
            "digest_weekday": 2,
            "send_when_empty": True,
        },
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["digest_frequency"] == "weekly"
    assert patch_res.json()["digest_hour_local"] == 8
    assert patch_res.json()["digest_weekday"] == 2

    # Admin's preference remains 'off'
    admin_pref = client.get(
        f"/api/v1/farms/{farm_id}/notification-preferences",
        headers=_auth_headers(admin_tok),
    )
    assert admin_pref.status_code == 200
    assert admin_pref.json()["digest_frequency"] == "off"

    # Test digest sends email immediately with delivery_kind='test' and obeys 3/hour rate limit
    email_adapter.sent.clear()
    for _ in range(3):
        test_res = client.post(
            f"/api/v1/farms/{farm_id}/notification-preferences/test-digest",
            headers=_auth_headers(res_tok),
        )
        assert test_res.status_code == 200, test_res.text
        assert test_res.json()["sent"] is True
        assert test_res.json()["recipient_email"] == "pref-res@example.org"

    assert len(email_adapter.sent) == 3
    assert "[TEST DIGEST]" in email_adapter.sent[0].subject

    # 4th call within 1 hour hits 429 rate limit
    rate_limited = client.post(
        f"/api/v1/farms/{farm_id}/notification-preferences/test-digest",
        headers=_auth_headers(res_tok),
    )
    assert rate_limited.status_code == 429

    # Verify DigestDelivery recorded delivery_kind='test' (never consuming 'scheduled')
    with session_factory() as db:
        deliveries = list(db.execute(select(DigestDelivery)).scalars().all())
        assert len(deliveries) == 3
        assert all(d.delivery_kind == "test" for d in deliveries)
