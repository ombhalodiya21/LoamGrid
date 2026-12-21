# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.adapters.email import EmailMessage
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import AuditEvent, User
from loamgrid_core.models.farms import (
    Farm,
    FarmInvitation,
    FarmMembership,
    FarmRole,
    MembershipStatus,
)
from loamgrid_core.security import create_access_token, hash_opaque_token, hash_password


class _EmailRecorder:
    sent: list[EmailMessage]


def _extract_invite_token(text: str) -> str:
    match = re.search(r"/invitations/accept\?token=([A-Za-z0-9_-]+)", text)
    assert match is not None, "Invitation URL not found in email body"
    return match.group(1)


def _create_verified_user(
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
            password_hash=hash_password("InviteTestPassword2026!"),
            display_name=display_name,
            is_active=True,
            email_verified_at=now,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token, _ = create_access_token(user_id=user.id, email=user.email, settings=settings, now=now)
        return user.id, token


def test_cooperative_invitation_lifecycle_preview_and_email_binding(
    test_context: tuple[TestClient, sessionmaker[Session], _EmailRecorder, Settings],
) -> None:
    client, session_factory, email_adapter, settings = test_context
    _, admin_token = _create_verified_user(
        session_factory, settings, email="admin@example.org", display_name="Farm Admin"
    )
    invited_id, invited_token = _create_verified_user(
        session_factory, settings, email="asha.patel@example.org", display_name="Asha Patel"
    )
    _, wrong_token = _create_verified_user(
        session_factory, settings, email="wrong.user@example.org", display_name="Wrong User"
    )

    farm_resp = client.post(
        "/api/v1/farms",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"name": "Green Bench Coop", "country_code": "US", "timezone": "UTC"},
    )
    assert farm_resp.status_code == 201
    farm_id = farm_resp.json()["id"]

    # 1. Admin creates invitation -> email sent with raw token; DB stores ONLY hash
    inv_resp = client.post(
        f"/api/v1/farms/{farm_id}/invitations",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"email": "  Asha.Patel@Example.Org  ", "role": "agronomist"},
    )
    assert inv_resp.status_code == 201
    inv_data = inv_resp.json()
    assert inv_data["invited_email"] == "asha.patel@example.org"
    assert inv_data["status"] == "pending"
    assert len(email_adapter.sent) == 1

    raw_token = _extract_invite_token(email_adapter.sent[0].text_body)

    with session_factory() as db:
        inv_row = db.execute(
            select(FarmInvitation).where(FarmInvitation.id == uuid.UUID(inv_data["id"]))
        ).scalar_one()
        assert inv_row.token_hash == hash_opaque_token(raw_token)
        assert inv_row.token_hash != raw_token
        assert raw_token not in inv_row.token_hash

    # 2. Scanner-safe preview returns masked email, never exposes raw email, and never consumes token
    public_preview = client.get(f"/api/v1/invitations/preview?token={raw_token}")
    assert public_preview.status_code == 200
    preview_json = public_preview.json()
    assert preview_json["farm_name"] == "Green Bench Coop"
    assert preview_json["role"] == "agronomist"
    assert preview_json["invited_email_masked"] == "a***@example.org"
    assert "asha.patel@example.org" not in str(preview_json)
    assert preview_json["status"] == "pending"
    assert preview_json["email_matches"] is None

    # Authenticated preview checks email_matches
    wrong_preview = client.get(
        f"/api/v1/invitations/preview?token={raw_token}",
        headers={"Authorization": f"Bearer {wrong_token}"},
    )
    assert wrong_preview.status_code == 200
    assert wrong_preview.json()["email_matches"] is False

    matching_preview = client.get(
        f"/api/v1/invitations/preview?token={raw_token}",
        headers={"Authorization": f"Bearer {invited_token}"},
    )
    assert matching_preview.status_code == 200
    assert matching_preview.json()["email_matches"] is True

    # 3. Wrong-email authenticated user is rejected with 403
    wrong_accept = client.post(
        "/api/v1/invitations/accept",
        headers={"Authorization": f"Bearer {wrong_token}"},
        json={"token": raw_token},
    )
    assert wrong_accept.status_code == 403
    assert wrong_accept.json()["error"]["code"] == "insufficient_scope"

    # 4. Matching user accepts once -> active membership + audit log; replay fails (409)
    accept_resp = client.post(
        "/api/v1/invitations/accept",
        headers={"Authorization": f"Bearer {invited_token}"},
        json={"token": raw_token},
    )
    assert accept_resp.status_code == 200
    accept_json = accept_resp.json()
    assert accept_json["farm_id"] == farm_id
    assert accept_json["role"] == "agronomist"
    assert accept_json["status"] == "accepted"

    replay_resp = client.post(
        "/api/v1/invitations/accept",
        headers={"Authorization": f"Bearer {invited_token}"},
        json={"token": raw_token},
    )
    assert replay_resp.status_code == 409
    assert replay_resp.json()["error"]["code"] == "duplicate_or_state_conflict"

    with session_factory() as db:
        membership = db.execute(
            select(FarmMembership).where(
                FarmMembership.farm_id == uuid.UUID(farm_id),
                FarmMembership.user_id == invited_id,
            )
        ).scalar_one()
        assert membership.role == FarmRole.AGRONOMIST

        audit = db.execute(
            select(AuditEvent).where(
                AuditEvent.farm_id == uuid.UUID(farm_id),
                AuditEvent.action == "farm.invitation.accept",
            )
        ).scalar_one()
        assert audit.actor_user_id == invited_id

    # Re-inviting an already active member returns 409
    dup_invite = client.post(
        f"/api/v1/farms/{farm_id}/invitations",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"email": "asha.patel@example.org", "role": "farmer"},
    )
    assert dup_invite.status_code == 409
    assert dup_invite.json()["error"]["code"] == "duplicate_or_state_conflict"


def test_reinvite_revokes_prior_token_and_rejects_expired_or_revoked_tokens(
    test_context: tuple[TestClient, sessionmaker[Session], _EmailRecorder, Settings],
) -> None:
    client, session_factory, email_adapter, settings = test_context
    _, admin_token = _create_verified_user(
        session_factory, settings, email="lead@example.org", display_name="Lead"
    )
    _, guest_token = _create_verified_user(
        session_factory, settings, email="guest@example.org", display_name="Guest"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"name": "Invite Edge Coop", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]

    # First invite
    inv1 = client.post(
        f"/api/v1/farms/{farm_id}/invitations",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"email": "guest@example.org", "role": "researcher"},
    )
    assert inv1.status_code == 201
    token1 = _extract_invite_token(email_adapter.sent[0].text_body)

    # Second invite for same email revokes token1
    inv2 = client.post(
        f"/api/v1/farms/{farm_id}/invitations",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"email": "guest@example.org", "role": "farmer"},
    )
    assert inv2.status_code == 201
    token2 = _extract_invite_token(email_adapter.sent[1].text_body)
    inv2_id = inv2.json()["id"]

    # token1 is revoked -> 409
    revoked_accept = client.post(
        "/api/v1/invitations/accept",
        headers={"Authorization": f"Bearer {guest_token}"},
        json={"token": token1},
    )
    assert revoked_accept.status_code == 409
    assert revoked_accept.json()["error"]["code"] == "duplicate_or_state_conflict"

    # Admin explicitly revokes token2 -> 409 on accept
    revoke_resp = client.delete(
        f"/api/v1/farms/{farm_id}/invitations/{inv2_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert revoke_resp.status_code == 200
    assert (
        client.post(
            "/api/v1/invitations/accept",
            headers={"Authorization": f"Bearer {guest_token}"},
            json={"token": token2},
        ).status_code
        == 409
    )

    # Third invite, manually expired in DB -> 400 on accept and status=expired on preview
    inv3 = client.post(
        f"/api/v1/farms/{farm_id}/invitations",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"email": "guest@example.org", "role": "farmer"},
    )
    assert inv3.status_code == 201
    token3 = _extract_invite_token(email_adapter.sent[2].text_body)
    with session_factory() as db:
        row = db.get(FarmInvitation, uuid.UUID(inv3.json()["id"]))
        assert row is not None
        row.expires_at = datetime.now(UTC) - timedelta(minutes=5)
        db.commit()

    preview3 = client.get(f"/api/v1/invitations/preview?token={token3}")
    assert preview3.status_code == 200
    assert preview3.json()["status"] == "expired"

    expired_accept = client.post(
        "/api/v1/invitations/accept",
        headers={"Authorization": f"Bearer {guest_token}"},
        json={"token": token3},
    )
    assert expired_accept.status_code == 400
    assert expired_accept.json()["error"]["code"] == "invalid_input"


def test_suspended_member_reinvite_reactivates_cleanly_and_archived_farm_blocks_accept(
    test_context: tuple[TestClient, sessionmaker[Session], _EmailRecorder, Settings],
) -> None:
    client, session_factory, email_adapter, settings = test_context
    _, admin_token = _create_verified_user(
        session_factory, settings, email="owner-reinv@example.org", display_name="Owner"
    )
    suspended_id, suspended_token = _create_verified_user(
        session_factory, settings, email="suspended.reinv@example.org", display_name="Suspended"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"name": "Reactivate Coop", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]
    farm_uuid = uuid.UUID(farm_id)

    # Seed an existing SUSPENDED membership for the user
    with session_factory() as db:
        db.add(
            FarmMembership(
                farm_id=farm_uuid,
                user_id=suspended_id,
                role=FarmRole.RESEARCHER,
                status=MembershipStatus.SUSPENDED,
            )
        )
        db.commit()

    # Re-inviting suspended user as agronomist succeeds and reactivates the existing row
    inv_resp = client.post(
        f"/api/v1/farms/{farm_id}/invitations",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"email": "suspended.reinv@example.org", "role": "agronomist"},
    )
    assert inv_resp.status_code == 201
    token1 = _extract_invite_token(email_adapter.sent[0].text_body)

    accept_resp = client.post(
        "/api/v1/invitations/accept",
        headers={"Authorization": f"Bearer {suspended_token}"},
        json={"token": token1},
    )
    assert accept_resp.status_code == 200
    assert accept_resp.json()["role"] == "agronomist"

    with session_factory() as db:
        memberships = db.execute(
            select(FarmMembership).where(
                FarmMembership.farm_id == farm_uuid,
                FarmMembership.user_id == suspended_id,
            )
        ).scalars().all()
        assert len(memberships) == 1
        assert memberships[0].status == MembershipStatus.ACTIVE
        assert memberships[0].role == FarmRole.AGRONOMIST

        # Verify audit events never contain the raw token
        audits = db.execute(
            select(AuditEvent).where(AuditEvent.farm_id == farm_uuid)
        ).scalars().all()
        for audit in audits:
            assert token1 not in str(audit.detail_json)

    # Create a second pending invite, archive farm in DB, and confirm accept/preview return 404
    _, second_token = _create_verified_user(
        session_factory, settings, email="late.invitee@example.org", display_name="Late"
    )
    inv2_resp = client.post(
        f"/api/v1/farms/{farm_id}/invitations",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"email": "late.invitee@example.org", "role": "farmer"},
    )
    assert inv2_resp.status_code == 201
    token2 = _extract_invite_token(email_adapter.sent[1].text_body)

    with session_factory() as db:
        farm_row = db.get(Farm, farm_uuid)
        assert farm_row is not None
        farm_row.archived_at = datetime.now(UTC)
        db.commit()

    assert client.get(f"/api/v1/invitations/preview?token={token2}").status_code == 404
    archived_accept = client.post(
        "/api/v1/invitations/accept",
        headers={"Authorization": f"Bearer {second_token}"},
        json={"token": token2},
    )
    assert archived_accept.status_code == 404
    assert archived_accept.json()["error"]["code"] == "not_found"
