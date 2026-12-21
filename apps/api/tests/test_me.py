# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import re

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.adapters.email import EmailMessage
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import AuditEvent


class _EmailRecorder:
    sent: list[EmailMessage]


def test_me_requires_auth_updates_profile_and_rejects_extra_fields(
    test_context: tuple[TestClient, sessionmaker[Session], _EmailRecorder, Settings],
) -> None:
    client, session_factory, email_adapter, _settings = test_context

    # Unauthenticated GET/PATCH fail with 401
    assert client.get("/api/v1/me").status_code == 401
    assert client.patch("/api/v1/me", json={"display_name": "Anon"}).status_code == 401

    email = "profile@example.org"
    password = "ProfileStrongPassword123"
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "display_name": "Profile User", "password": password},
    )
    match = re.search(r"/verify-email\?token=([A-Za-z0-9_-]+)", email_adapter.sent[0].text_body)
    assert match is not None
    assert client.post("/api/v1/auth/verify", json={"token": match.group(1)}).status_code == 200

    login_resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    me_resp = client.get("/api/v1/me", headers=headers)
    assert me_resp.status_code == 200
    profile = me_resp.json()
    assert profile["email"] == email
    assert profile["preferred_units"] == "metric"
    assert profile["currency_code"] == "USD"
    assert "password_hash" not in profile

    patch_resp = client.patch(
        "/api/v1/me",
        headers=headers,
        json={
            "display_name": "Dr. Asha Patel",
            "preferred_units": "imperial",
            "currency_code": "inr",
            "locale": "en",
        },
    )
    assert patch_resp.status_code == 200
    updated = patch_resp.json()
    assert updated["display_name"] == "Dr. Asha Patel"
    assert updated["preferred_units"] == "imperial"
    assert updated["currency_code"] == "INR"

    # extra="forbid" rejects unknown keys
    extra_resp = client.patch(
        "/api/v1/me",
        headers=headers,
        json={"is_active": False},
    )
    assert extra_resp.status_code == 422
    assert extra_resp.json()["error"]["code"] == "invalid_input"

    # Whitespace-only display_name and invalid currency_code fail validation
    ws_resp = client.patch(
        "/api/v1/me",
        headers=headers,
        json={"display_name": "   "},
    )
    assert ws_resp.status_code == 422

    bad_currency = client.patch(
        "/api/v1/me",
        headers=headers,
        json={"currency_code": "12A"},
    )
    assert bad_currency.status_code == 422

    with session_factory() as db:
        actions = [ev.action for ev in db.execute(select(AuditEvent)).scalars().all()]
        assert "profile.update" in actions
