# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_api.dependencies.rate_limit import reset_rate_limiter
from loamgrid_core.adapters.email import EmailMessage
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import AuditEvent, AuthSession, EmailToken, EmailTokenPurpose, User
from loamgrid_core.security import hash_opaque_token


class _EmailRecorder:
    sent: list[EmailMessage]


def _extract_token(text: str, path: str) -> str:
    pattern = rf"{re.escape(path)}\?token=([A-Za-z0-9_-]+)"
    match = re.search(pattern, text)
    assert match is not None, f"Token link for {path} not found in email body"
    return match.group(1)


def test_register_verify_login_refresh_reuse_detection_and_logout(
    test_context: tuple[TestClient, sessionmaker[Session], _EmailRecorder, Settings],
) -> None:
    client, session_factory, email_adapter, settings = test_context
    email = "Asha.Patel@Example.Org"
    password = "CorrectHorseBatteryStaple2026"

    # 1. Register creates unverified user, hashes password & token, sends email
    reg_resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "display_name": "Asha Patel", "password": password},
    )
    assert reg_resp.status_code == 201
    assert reg_resp.json()["status"] == "verification_sent"
    assert len(email_adapter.sent) == 1

    raw_verify_token = _extract_token(email_adapter.sent[0].text_body, "/verify-email")

    with session_factory() as db:
        user = db.execute(select(User).where(User.email == email.lower())).scalar_one()
        assert user.email_verified_at is None
        assert user.password_hash.startswith("$argon2id$")
        assert password not in user.password_hash

        token_row = db.execute(
            select(EmailToken).where(EmailToken.user_id == user.id)
        ).scalar_one()
        assert token_row.token_hash == hash_opaque_token(raw_verify_token)
        assert token_row.token_hash != raw_verify_token
        assert token_row.purpose == EmailTokenPurpose.VERIFY_EMAIL

    # Duplicate registration fails cleanly
    dup_resp = client.post(
        "/api/v1/auth/register",
        json={"email": email.lower(), "display_name": "Asha", "password": password},
    )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["error"]["code"] == "duplicate_or_state_conflict"

    # 2. Login fails while unverified (403 email_not_verified)
    unverified_login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert unverified_login.status_code == 403
    assert unverified_login.json()["error"]["code"] == "email_not_verified"

    # 3. Verify succeeds once; replaying the same token fails (409)
    verify_resp = client.post("/api/v1/auth/verify", json={"token": raw_verify_token})
    assert verify_resp.status_code == 200
    assert verify_resp.json()["status"] == "verified"

    replay_verify = client.post("/api/v1/auth/verify", json={"token": raw_verify_token})
    assert replay_verify.status_code == 409
    assert replay_verify.json()["error"]["code"] == "duplicate_or_state_conflict"

    # 4. Login fails with bad password (401)
    bad_pw_resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "WrongPassword1234"},
    )
    assert bad_pw_resp.status_code == 401
    assert bad_pw_resp.json()["error"]["code"] == "unauthenticated"

    # 5. Login succeeds after verification returning access_token + HttpOnly refresh cookie
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert login_resp.status_code == 200
    login_data = login_resp.json()
    assert login_data["token_type"] == "bearer"
    assert login_data["access_token"]
    assert login_data["user"]["email"] == email.lower()

    initial_refresh = client.cookies.get(settings.AUTH_COOKIE_NAME)
    assert initial_refresh is not None
    assert "httponly" in login_resp.headers["set-cookie"].lower()

    # 6. CSRF guard rejects refresh and logout without X-LoamGrid-CSRF: 1
    csrf_missing_refresh = client.post("/api/v1/auth/refresh")
    assert csrf_missing_refresh.status_code == 403
    assert csrf_missing_refresh.json()["error"]["code"] == "insufficient_scope"

    csrf_missing_logout = client.post("/api/v1/auth/logout")
    assert csrf_missing_logout.status_code == 403

    bad_origin = client.post(
        "/api/v1/auth/refresh",
        headers={"X-LoamGrid-CSRF": "1", "Origin": "https://evil.example"},
    )
    assert bad_origin.status_code == 403

    # 7. Valid refresh rotates session and issues new cookie
    refresh_resp = client.post(
        "/api/v1/auth/refresh",
        headers={"X-LoamGrid-CSRF": "1", "Origin": "http://localhost:3000"},
    )
    assert refresh_resp.status_code == 200
    rotated_refresh = client.cookies.get(settings.AUTH_COOKIE_NAME)
    assert rotated_refresh is not None
    assert rotated_refresh != initial_refresh

    # 8. Replaying old refresh token triggers reuse detection and revokes the entire family
    client.cookies.set(settings.AUTH_COOKIE_NAME, initial_refresh)
    reuse_resp = client.post(
        "/api/v1/auth/refresh",
        headers={"X-LoamGrid-CSRF": "1"},
    )
    assert reuse_resp.status_code == 401
    assert reuse_resp.json()["error"]["code"] == "unauthenticated"

    # Even the newer rotated token in that family must now be rejected
    client.cookies.set(settings.AUTH_COOKIE_NAME, rotated_refresh)
    after_reuse_resp = client.post(
        "/api/v1/auth/refresh",
        headers={"X-LoamGrid-CSRF": "1"},
    )
    assert after_reuse_resp.status_code == 401

    with session_factory() as db:
        sessions = db.execute(select(AuthSession)).scalars().all()
        assert len(sessions) == 2
        assert all(s.revoked_at is not None for s in sessions)

        audit_actions = [ev.action for ev in db.execute(select(AuditEvent)).scalars().all()]
        assert "auth.register" in audit_actions
        assert "auth.verify_email" in audit_actions
        assert "auth.login" in audit_actions
        assert "auth.refresh" in audit_actions
        assert "auth.refresh_reuse_detected" in audit_actions

        for ev in db.execute(select(AuditEvent)).scalars().all():
            serialized = str(ev.detail_json)
            assert password not in serialized
            assert initial_refresh not in serialized
            assert rotated_refresh not in serialized
            assert raw_verify_token not in serialized


def test_expired_verify_token_fails_and_resend_anti_enumeration(
    test_context: tuple[TestClient, sessionmaker[Session], _EmailRecorder, Settings],
) -> None:
    client, session_factory, email_adapter, _settings = test_context
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "expired@example.org",
            "display_name": "Expired User",
            "password": "ValidPassword1234",
        },
    )
    raw_token = _extract_token(email_adapter.sent[0].text_body, "/verify-email")

    with session_factory() as db:
        token_row = db.execute(select(EmailToken)).scalar_one()
        token_row.expires_at = datetime.now(UTC) - timedelta(minutes=5)
        db.commit()

    expired_resp = client.post("/api/v1/auth/verify", json={"token": raw_token})
    assert expired_resp.status_code == 400
    assert expired_resp.json()["error"]["code"] == "invalid_input"

    # Resend returns identical generic 200 for existing and non-existent emails
    r_unknown = client.post(
        "/api/v1/auth/resend-verification",
        json={"email": "nobody@example.org"},
    )
    r_known = client.post(
        "/api/v1/auth/resend-verification",
        json={"email": "expired@example.org"},
    )
    assert r_unknown.status_code == 200
    assert r_known.status_code == 200
    assert r_unknown.json() == r_known.json()
    assert len(email_adapter.sent) == 2


def test_forgot_and_reset_password_revokes_all_sessions_and_logout(
    test_context: tuple[TestClient, sessionmaker[Session], _EmailRecorder, Settings],
) -> None:
    client, session_factory, email_adapter, settings = test_context
    email = "reset-user@example.org"
    old_pw = "InitialStrongPassword1"
    new_pw = "UpdatedStrongPassword2"

    client.post(
        "/api/v1/auth/register",
        json={"email": email, "display_name": "Reset User", "password": old_pw},
    )
    verify_tok = _extract_token(email_adapter.sent[0].text_body, "/verify-email")
    assert client.post("/api/v1/auth/verify", json={"token": verify_tok}).status_code == 200

    # Login creates active session
    login_resp = client.post("/api/v1/auth/login", json={"email": email, "password": old_pw})
    assert login_resp.status_code == 200
    active_refresh = client.cookies.get(settings.AUTH_COOKIE_NAME)
    assert active_refresh is not None

    # Anti-enumeration check on forgot password
    forgot_missing = client.post(
        "/api/v1/auth/password/forgot",
        json={"email": "nonexistent@example.org"},
    )
    forgot_known = client.post(
        "/api/v1/auth/password/forgot",
        json={"email": email},
    )
    assert forgot_missing.status_code == 200
    assert forgot_known.status_code == 200
    assert forgot_missing.json() == forgot_known.json()
    assert len(email_adapter.sent) == 2

    reset_tok = _extract_token(email_adapter.sent[1].text_body, "/reset-password")
    reset_resp = client.post(
        "/api/v1/auth/password/reset",
        json={"token": reset_tok, "new_password": new_pw},
    )
    assert reset_resp.status_code == 200

    # Reusing reset token fails
    replay_reset = client.post(
        "/api/v1/auth/password/reset",
        json={"token": reset_tok, "new_password": new_pw},
    )
    assert replay_reset.status_code == 409

    # Previous refresh session was revoked
    client.cookies.set(settings.AUTH_COOKIE_NAME, active_refresh)
    assert (
        client.post("/api/v1/auth/refresh", headers={"X-LoamGrid-CSRF": "1"}).status_code == 401
    )
    client.cookies.clear()

    # Old password fails, new password succeeds, and logout revokes new session
    assert client.post("/api/v1/auth/login", json={"email": email, "password": old_pw}).status_code == 401
    new_login = client.post("/api/v1/auth/login", json={"email": email, "password": new_pw})
    assert new_login.status_code == 200

    logout_resp = client.post("/api/v1/auth/logout", headers={"X-LoamGrid-CSRF": "1"})
    assert logout_resp.status_code == 200
    assert logout_resp.json()["status"] == "logged_out"

    with session_factory() as db:
        sessions = db.execute(select(AuthSession)).scalars().all()
        assert all(s.revoked_at is not None for s in sessions)


def test_rate_limiter_enforces_429_with_retry_after(
    test_context: tuple[TestClient, sessionmaker[Session], _EmailRecorder, Settings],
) -> None:
    client, _sf, _ea, _settings = test_context
    reset_rate_limiter()

    for _ in range(5):
        resp = client.post(
            "/api/v1/auth/password/forgot",
            json={"email": "throttle@example.org"},
        )
        assert resp.status_code == 200

    blocked = client.post(
        "/api/v1/auth/password/forgot",
        json={"email": "throttle@example.org"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"
    assert int(blocked.headers["Retry-After"]) >= 1
