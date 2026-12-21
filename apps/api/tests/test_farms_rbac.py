# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_api.dependencies.farms import FarmPermission, authorize_farm_access
from loamgrid_api.errors import AppError
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import AuditEvent, User
from loamgrid_core.models.farms import (
    FarmInvitation,
    FarmMembership,
    FarmQuota,
    FarmRole,
    MembershipStatus,
)
from loamgrid_core.security import create_access_token, hash_opaque_token, hash_password


def _create_user_and_token(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    email: str,
    display_name: str,
    verified: bool = True,
) -> tuple[uuid.UUID, str]:
    now = datetime.now(UTC)
    with session_factory() as db:
        user = User(
            email=email.lower(),
            password_hash=hash_password("TestPassword2026!"),
            display_name=display_name,
            is_active=True,
            email_verified_at=now if verified else None,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token, _ = create_access_token(user_id=user.id, email=user.email, settings=settings, now=now)
        return user.id, token


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_create_farm_auto_creates_admin_quota_audit_and_validates_inputs(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    owner_id, owner_token = _create_user_and_token(
        session_factory, settings, email="owner@example.org", display_name="Owner User"
    )
    _, unverified_token = _create_user_and_token(
        session_factory,
        settings,
        email="unverified@example.org",
        display_name="Unverified",
        verified=False,
    )

    # Unverified user is blocked from creating or listing farms
    unverified_resp = client.post(
        "/api/v1/farms",
        headers=_auth_header(unverified_token),
        json={"name": "Blocked Farm", "country_code": "US", "timezone": "UTC"},
    )
    assert unverified_resp.status_code == 403
    assert unverified_resp.json()["error"]["code"] == "email_not_verified"

    # Invalid timezone, country, blank name, and out-of-range coordinates return 422
    for bad_payload in (
        {"name": "   ", "country_code": "US", "timezone": "UTC"},
        {"name": "Good Name", "country_code": "USA", "timezone": "UTC"},
        {"name": "Good Name", "country_code": "US", "timezone": "Mars/Olympus"},
        {
            "name": "Good Name",
            "country_code": "US",
            "timezone": "UTC",
            "default_location": {"lon": 190.0, "lat": 10.0},
        },
        {
            "name": "Good Name",
            "country_code": "US",
            "timezone": "UTC",
            "default_location": {"lon": 10.0, "lat": -95.0},
        },
    ):
        bad_resp = client.post("/api/v1/farms", headers=_auth_header(owner_token), json=bad_payload)
        assert bad_resp.status_code == 422
        assert bad_resp.json()["error"]["code"] == "invalid_input"

    # Valid creation persists farm, admin membership, default quota, and audit event
    create_resp = client.post(
        "/api/v1/farms",
        headers=_auth_header(owner_token),
        json={
            "name": "  Valley View Coop  ",
            "country_code": "in",
            "timezone": "Asia/Kolkata",
            "default_location": {"lon": 70.8024, "lat": 22.3048},
        },
    )
    assert create_resp.status_code == 201
    farm_data = create_resp.json()
    farm_id = uuid.UUID(farm_data["id"])
    assert farm_data["name"] == "Valley View Coop"
    assert farm_data["country_code"] == "IN"
    assert farm_data["timezone"] == "Asia/Kolkata"
    assert farm_data["default_location"] == {"lon": 70.8024, "lat": 22.3048}
    assert farm_data["owner_user_id"] == str(owner_id)
    assert farm_data["my_role"] == "admin"
    assert farm_data["member_count"] == 1
    assert farm_data["quotas"] == {
        "max_parcels": settings.DEFAULT_MAX_PARCELS_PER_FARM,
        "max_parcel_area_ha": settings.DEFAULT_MAX_PARCEL_AREA_HA,
        "max_total_area_ha": settings.DEFAULT_MAX_TOTAL_AREA_HA,
        "max_daily_stac_jobs": settings.DEFAULT_MAX_DAILY_STAC_JOBS,
        "max_storage_mb": settings.DEFAULT_MAX_STORAGE_MB,
    }

    with session_factory() as db:
        membership = db.execute(
            select(FarmMembership).where(
                FarmMembership.farm_id == farm_id, FarmMembership.user_id == owner_id
            )
        ).scalar_one()
        assert membership.role == FarmRole.ADMIN
        assert membership.status == MembershipStatus.ACTIVE

        quota = db.execute(select(FarmQuota).where(FarmQuota.farm_id == farm_id)).scalar_one()
        assert quota.max_parcels == settings.DEFAULT_MAX_PARCELS_PER_FARM

        audit = db.execute(
            select(AuditEvent).where(
                AuditEvent.farm_id == farm_id, AuditEvent.action == "farm.create"
            )
        ).scalar_one()
        assert audit.actor_user_id == owner_id


def test_bola_matrix_across_non_member_and_all_four_roles(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, admin_token = _create_user_and_token(
        session_factory, settings, email="admin@example.org", display_name="Admin"
    )
    farmer_id, farmer_token = _create_user_and_token(
        session_factory, settings, email="farmer@example.org", display_name="Farmer"
    )
    agronomist_id, agronomist_token = _create_user_and_token(
        session_factory, settings, email="agro@example.org", display_name="Agronomist"
    )
    researcher_id, researcher_token = _create_user_and_token(
        session_factory, settings, email="research@example.org", display_name="Researcher"
    )
    outsider_id, outsider_token = _create_user_and_token(
        session_factory, settings, email="outsider@example.org", display_name="Outsider"
    )
    suspended_id, suspended_token = _create_user_and_token(
        session_factory, settings, email="suspended@example.org", display_name="Suspended"
    )

    farm_resp = client.post(
        "/api/v1/farms",
        headers=_auth_header(admin_token),
        json={"name": "RBAC Test Farm", "country_code": "US", "timezone": "America/Chicago"},
    )
    assert farm_resp.status_code == 201
    farm_id = uuid.UUID(farm_resp.json()["id"])

    with session_factory() as db:
        db.add_all(
            [
                FarmMembership(
                    farm_id=farm_id,
                    user_id=farmer_id,
                    role=FarmRole.FARMER,
                    status=MembershipStatus.ACTIVE,
                ),
                FarmMembership(
                    farm_id=farm_id,
                    user_id=agronomist_id,
                    role=FarmRole.AGRONOMIST,
                    status=MembershipStatus.ACTIVE,
                ),
                FarmMembership(
                    farm_id=farm_id,
                    user_id=researcher_id,
                    role=FarmRole.RESEARCHER,
                    status=MembershipStatus.ACTIVE,
                ),
                FarmMembership(
                    farm_id=farm_id,
                    user_id=suspended_id,
                    role=FarmRole.FARMER,
                    status=MembershipStatus.SUSPENDED,
                ),
            ]
        )
        db.commit()

        # Verify granular authorize_farm_access permission matrix for every role
        expected_allowed: dict[FarmRole, set[FarmPermission]] = {
            FarmRole.RESEARCHER: {
                FarmPermission.FARM_READ,
                FarmPermission.ANALYSIS_TRIGGER,
                FarmPermission.EXPORT_CREATE,
            },
            FarmRole.AGRONOMIST: {
                FarmPermission.FARM_READ,
                FarmPermission.ANALYSIS_TRIGGER,
                FarmPermission.EXPORT_CREATE,
                FarmPermission.OPERATIONS_WRITE,
            },
            FarmRole.FARMER: {
                FarmPermission.FARM_READ,
                FarmPermission.ANALYSIS_TRIGGER,
                FarmPermission.EXPORT_CREATE,
                FarmPermission.OPERATIONS_WRITE,
                FarmPermission.PARCEL_WRITE,
            },
        }
        role_users = {
            FarmRole.RESEARCHER: researcher_id,
            FarmRole.AGRONOMIST: agronomist_id,
            FarmRole.FARMER: farmer_id,
        }

        for role, uid in role_users.items():
            for perm in FarmPermission:
                if perm in expected_allowed[role]:
                    f, m = authorize_farm_access(db, uid, farm_id, perm)
                    assert f.id == farm_id
                    assert m.role == role
                else:
                    with pytest.raises(AppError) as exc_info:
                        authorize_farm_access(db, uid, farm_id, perm)
                    assert exc_info.value.status_code == 403
                    assert exc_info.value.code == "insufficient_scope"

        # Outsider & suspended membership are rejected on all permissions
        for blocked_uid in (outsider_id, suspended_id):
            for perm in FarmPermission:
                with pytest.raises(AppError) as exc_info:
                    authorize_farm_access(db, blocked_uid, farm_id, perm)
                assert exc_info.value.status_code == 403
                assert exc_info.value.code == "insufficient_scope"

    # Lookup member IDs for REST checks
    members_resp = client.get(
        f"/api/v1/farms/{farm_id}/members",
        headers=_auth_header(admin_token),
    )
    assert members_resp.status_code == 200
    member_by_user = {item["user_id"]: item["id"] for item in members_resp.json()["items"]}
    farmer_member_id = member_by_user[str(farmer_id)]
    agro_member_id = member_by_user[str(agronomist_id)]

    # Non-member & suspended user get 403 on EVERY /farms/{id}* endpoint
    for bad_token in (outsider_token, suspended_token):
        assert client.get(f"/api/v1/farms/{farm_id}", headers=_auth_header(bad_token)).status_code == 403
        assert (
            client.patch(
                f"/api/v1/farms/{farm_id}",
                headers=_auth_header(bad_token),
                json={"name": "Hijack"},
            ).status_code
            == 403
        )
        assert client.delete(f"/api/v1/farms/{farm_id}", headers=_auth_header(bad_token)).status_code == 403
        assert client.get(f"/api/v1/farms/{farm_id}/members", headers=_auth_header(bad_token)).status_code == 403
        assert (
            client.patch(
                f"/api/v1/farms/{farm_id}/members/{farmer_member_id}",
                headers=_auth_header(bad_token),
                json={"role": "admin"},
            ).status_code
            == 403
        )
        assert (
            client.delete(
                f"/api/v1/farms/{farm_id}/members/{farmer_member_id}",
                headers=_auth_header(bad_token),
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/farms/{farm_id}/transfer-ownership",
                headers=_auth_header(bad_token),
                json={"new_owner_user_id": str(outsider_id)},
            ).status_code
            == 403
        )
        assert client.get(f"/api/v1/farms/{farm_id}/invitations", headers=_auth_header(bad_token)).status_code == 403
        assert (
            client.post(
                f"/api/v1/farms/{farm_id}/invitations",
                headers=_auth_header(bad_token),
                json={"email": "x@example.org", "role": "farmer"},
            ).status_code
            == 403
        )
        assert (
            client.delete(
                f"/api/v1/farms/{farm_id}/invitations/{uuid.uuid4()}",
                headers=_auth_header(bad_token),
            ).status_code
            == 403
        )
        assert client.get(f"/api/v1/farms/{farm_id}/quotas", headers=_auth_header(bad_token)).status_code == 403

    # Non-admin roles can read farm, members, and quotas, but get 403 on FARM_MANAGE routes
    for member_token in (farmer_token, agronomist_token, researcher_token):
        assert client.get(f"/api/v1/farms/{farm_id}", headers=_auth_header(member_token)).status_code == 200
        assert client.get(f"/api/v1/farms/{farm_id}/members", headers=_auth_header(member_token)).status_code == 200
        assert client.get(f"/api/v1/farms/{farm_id}/quotas", headers=_auth_header(member_token)).status_code == 200

        assert (
            client.patch(
                f"/api/v1/farms/{farm_id}",
                headers=_auth_header(member_token),
                json={"name": "Unauthorized Edit"},
            ).status_code
            == 403
        )
        assert client.delete(f"/api/v1/farms/{farm_id}", headers=_auth_header(member_token)).status_code == 403
        assert (
            client.patch(
                f"/api/v1/farms/{farm_id}/members/{agro_member_id}",
                headers=_auth_header(member_token),
                json={"role": "admin"},
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/v1/farms/{farm_id}/invitations",
                headers=_auth_header(member_token),
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/farms/{farm_id}/invitations",
                headers=_auth_header(member_token),
                json={"email": "invite@example.org", "role": "researcher"},
            ).status_code
            == 403
        )

    # Farmer cannot remove agronomist, but researcher CAN self-leave
    assert (
        client.delete(
            f"/api/v1/farms/{farm_id}/members/{agro_member_id}",
            headers=_auth_header(farmer_token),
        ).status_code
        == 403
    )
    researcher_member_id = member_by_user[str(researcher_id)]
    leave_resp = client.delete(
        f"/api/v1/farms/{farm_id}/members/{researcher_member_id}",
        headers=_auth_header(researcher_token),
    )
    assert leave_resp.status_code == 200
    assert leave_resp.json()["status"] == "removed"
    assert client.get(f"/api/v1/farms/{farm_id}", headers=_auth_header(researcher_token)).status_code == 403


def test_archive_farm_hides_from_list_returns_404_and_revokes_pending_invitations(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    owner_id, owner_token = _create_user_and_token(
        session_factory, settings, email="archiver@example.org", display_name="Archiver"
    )
    _, outsider_token = _create_user_and_token(
        session_factory, settings, email="other@example.org", display_name="Other"
    )

    create_resp = client.post(
        "/api/v1/farms",
        headers=_auth_header(owner_token),
        json={"name": "Archive Target", "country_code": "US", "timezone": "UTC"},
    )
    farm_id = uuid.UUID(create_resp.json()["id"])

    # Seed a pending invitation directly
    with session_factory() as db:
        inv = FarmInvitation(
            farm_id=farm_id,
            invited_by_user_id=owner_id,
            invited_email="pending@example.org",
            role=FarmRole.AGRONOMIST,
            token_hash=hash_opaque_token("raw-archive-test-token-value-1234"),
            expires_at=datetime.now(UTC) + timedelta(days=5),
        )
        db.add(inv)
        db.commit()
        inv_id = inv.id

    # Update farm works for admin
    patch_resp = client.patch(
        f"/api/v1/farms/{farm_id}",
        headers=_auth_header(owner_token),
        json={"name": "Archive Target Renamed"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["name"] == "Archive Target Renamed"

    # Archive farm
    del_resp = client.delete(f"/api/v1/farms/{farm_id}", headers=_auth_header(owner_token))
    assert del_resp.status_code == 200
    assert del_resp.json()["status"] == "archived"

    # Disappears from GET /farms
    list_resp = client.get("/api/v1/farms", headers=_auth_header(owner_token))
    assert list_resp.status_code == 200
    assert list_resp.json()["items"] == []

    # Returns 404 on reads for both owner and outsider
    for tok in (owner_token, outsider_token):
        assert client.get(f"/api/v1/farms/{farm_id}", headers=_auth_header(tok)).status_code == 404
        assert client.get(f"/api/v1/farms/{farm_id}/quotas", headers=_auth_header(tok)).status_code == 404

    # Pending invitation was revoked automatically
    with session_factory() as db:
        refreshed_inv = db.get(FarmInvitation, inv_id)
        assert refreshed_inv is not None
        assert refreshed_inv.revoked_at is not None


def test_default_location_round_trip_preserve_update_clear_and_ewkb_parse(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    import struct

    from geoalchemy2 import WKBElement

    from loamgrid_api.services.farm_service import parse_point_element

    client, session_factory, _email, settings = test_context
    _, owner_token = _create_user_and_token(
        session_factory, settings, email="geo@example.org", display_name="Geo Owner"
    )

    # Verify raw EWKB bytes (as returned by PostGIS ST_AsEWKB) decode cleanly
    ewkb = struct.pack("<BII2d", 1, 0x20000001, 4326, 70.8024, 22.3048)
    parsed = parse_point_element(WKBElement(ewkb, srid=4326))
    assert parsed is not None
    assert parsed.lon == pytest.approx(70.8024)
    assert parsed.lat == pytest.approx(22.3048)

    # 1. Create farm with default_location
    create_resp = client.post(
        "/api/v1/farms",
        headers=_auth_header(owner_token),
        json={
            "name": "Geo Roundtrip Farm",
            "country_code": "IN",
            "timezone": "Asia/Kolkata",
            "default_location": {"lon": 70.8024, "lat": 22.3048},
        },
    )
    assert create_resp.status_code == 201
    farm_id = create_resp.json()["id"]
    assert create_resp.json()["default_location"] == {"lon": 70.8024, "lat": 22.3048}

    # 2. Read via GET /farms and GET /farms/{id}
    list_resp = client.get("/api/v1/farms", headers=_auth_header(owner_token))
    assert list_resp.status_code == 200
    assert list_resp.json()["items"][0]["default_location"] == {"lon": 70.8024, "lat": 22.3048}

    detail_resp = client.get(f"/api/v1/farms/{farm_id}", headers=_auth_header(owner_token))
    assert detail_resp.status_code == 200
    assert detail_resp.json()["default_location"] == {"lon": 70.8024, "lat": 22.3048}

    # 3. PATCH omitting default_location preserves existing coordinates
    preserve_resp = client.patch(
        f"/api/v1/farms/{farm_id}",
        headers=_auth_header(owner_token),
        json={"name": "Geo Renamed Farm"},
    )
    assert preserve_resp.status_code == 200
    assert preserve_resp.json()["name"] == "Geo Renamed Farm"
    assert preserve_resp.json()["default_location"] == {"lon": 70.8024, "lat": 22.3048}

    # 4. PATCH updating default_location replaces coordinates
    update_loc_resp = client.patch(
        f"/api/v1/farms/{farm_id}",
        headers=_auth_header(owner_token),
        json={"default_location": {"lon": -93.625, "lat": 41.5868}},
    )
    assert update_loc_resp.status_code == 200
    assert update_loc_resp.json()["default_location"] == {"lon": -93.625, "lat": 41.5868}

    # 5. PATCH passing {"default_location": null} clears it cleanly
    clear_resp = client.patch(
        f"/api/v1/farms/{farm_id}",
        headers=_auth_header(owner_token),
        json={"default_location": None},
    )
    assert clear_resp.status_code == 200
    assert clear_resp.json()["default_location"] is None

    after_clear = client.get(f"/api/v1/farms/{farm_id}", headers=_auth_header(owner_token))
    assert after_clear.status_code == 200
    assert after_clear.json()["default_location"] is None


def test_paginated_farm_endpoints_enforce_bounds_and_slice_cleanly(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, admin_token = _create_user_and_token(
        session_factory, settings, email="pager@example.org", display_name="Pager Admin"
    )
    m1_id, _ = _create_user_and_token(
        session_factory, settings, email="m1@example.org", display_name="Member One"
    )
    m2_id, _ = _create_user_and_token(
        session_factory, settings, email="m2@example.org", display_name="Member Two"
    )

    farm_ids: list[str] = []
    for idx in range(2):
        resp = client.post(
            "/api/v1/farms",
            headers=_auth_header(admin_token),
            json={"name": f"Paginated Farm {idx + 1}", "country_code": "US", "timezone": "UTC"},
        )
        assert resp.status_code == 201
        farm_ids.append(resp.json()["id"])

    target_farm_id = farm_ids[0]
    with session_factory() as db:
        db.add_all(
            [
                FarmMembership(
                    farm_id=uuid.UUID(target_farm_id),
                    user_id=m1_id,
                    role=FarmRole.FARMER,
                    status=MembershipStatus.ACTIVE,
                ),
                FarmMembership(
                    farm_id=uuid.UUID(target_farm_id),
                    user_id=m2_id,
                    role=FarmRole.RESEARCHER,
                    status=MembershipStatus.ACTIVE,
                ),
            ]
        )
        db.commit()

    for email in ("inv1@example.org", "inv2@example.org"):
        inv = client.post(
            f"/api/v1/farms/{target_farm_id}/invitations",
            headers=_auth_header(admin_token),
            json={"email": email, "role": "agronomist"},
        )
        assert inv.status_code == 201

    for endpoint in (
        "/api/v1/farms",
        f"/api/v1/farms/{target_farm_id}/members",
        f"/api/v1/farms/{target_farm_id}/invitations",
    ):
        assert client.get(f"{endpoint}?limit=0", headers=_auth_header(admin_token)).status_code == 422
        assert client.get(f"{endpoint}?limit=101", headers=_auth_header(admin_token)).status_code == 422
        assert client.get(f"{endpoint}?offset=-1", headers=_auth_header(admin_token)).status_code == 422

        page1 = client.get(f"{endpoint}?limit=1&offset=0", headers=_auth_header(admin_token))
        page2 = client.get(f"{endpoint}?limit=1&offset=1", headers=_auth_header(admin_token))
        assert page1.status_code == 200
        assert page2.status_code == 200
        assert len(page1.json()["items"]) == 1
        assert len(page2.json()["items"]) == 1
        assert page1.json()["items"][0]["id"] != page2.json()["items"][0]["id"]
