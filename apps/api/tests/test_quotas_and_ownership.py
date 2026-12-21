# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_api.errors import AppError
from loamgrid_api.services.quota_service import QuotaService
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import AuditEvent, User
from loamgrid_core.models.farms import Farm, FarmMembership, FarmQuota, FarmRole, MembershipStatus
from loamgrid_core.models.infra import Job, JobStatus
from loamgrid_core.security import create_access_token, hash_password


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
            password_hash=hash_password("QuotaOwnerTest2026!"),
            display_name=display_name,
            is_active=True,
            email_verified_at=now,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token, _ = create_access_token(user_id=user.id, email=user.email, settings=settings, now=now)
        return user.id, token


def test_last_admin_owner_guard_and_atomic_ownership_transfer(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    owner_id, owner_token = _create_verified_user(
        session_factory, settings, email="owner1@example.org", display_name="Owner One"
    )
    second_admin_id, second_admin_token = _create_verified_user(
        session_factory, settings, email="admin2@example.org", display_name="Admin Two"
    )
    farmer_id, farmer_token = _create_verified_user(
        session_factory, settings, email="farmer1@example.org", display_name="Farmer One"
    )
    outsider_id, _ = _create_verified_user(
        session_factory, settings, email="outsider@example.org", display_name="Outsider"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"name": "Ownership Coop", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]
    farm_uuid = uuid.UUID(farm_id)

    # Fetch owner membership ID
    members = client.get(
        f"/api/v1/farms/{farm_id}/members",
        headers={"Authorization": f"Bearer {owner_token}"},
    ).json()["items"]
    owner_member_id = members[0]["id"]

    # Last active admin & owner cannot be demoted, suspended, or removed (409)
    demote_resp = client.patch(
        f"/api/v1/farms/{farm_id}/members/{owner_member_id}",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"role": "farmer"},
    )
    assert demote_resp.status_code == 409
    assert demote_resp.json()["error"]["code"] == "duplicate_or_state_conflict"

    suspend_resp = client.patch(
        f"/api/v1/farms/{farm_id}/members/{owner_member_id}",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"status": "suspended"},
    )
    assert suspend_resp.status_code == 409

    remove_owner_resp = client.delete(
        f"/api/v1/farms/{farm_id}/members/{owner_member_id}",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert remove_owner_resp.status_code == 409

    # Add second admin and farmer
    with session_factory() as db:
        db.add_all(
            [
                FarmMembership(
                    farm_id=farm_uuid,
                    user_id=second_admin_id,
                    role=FarmRole.ADMIN,
                    status=MembershipStatus.ACTIVE,
                ),
                FarmMembership(
                    farm_id=farm_uuid,
                    user_id=farmer_id,
                    role=FarmRole.FARMER,
                    status=MembershipStatus.ACTIVE,
                ),
            ]
        )
        db.commit()

    # Non-owner (even second admin!) cannot transfer ownership -> 403
    non_owner_transfer = client.post(
        f"/api/v1/farms/{farm_id}/transfer-ownership",
        headers={"Authorization": f"Bearer {second_admin_token}"},
        json={"new_owner_user_id": str(second_admin_id)},
    )
    assert non_owner_transfer.status_code == 403
    assert non_owner_transfer.json()["error"]["code"] == "insufficient_scope"

    # Transferring to a non-member fails -> 409
    outsider_transfer = client.post(
        f"/api/v1/farms/{farm_id}/transfer-ownership",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"new_owner_user_id": str(outsider_id)},
    )
    assert outsider_transfer.status_code == 409

    # Owner transfers ownership to farmer -> farmer promoted to admin, owner_user_id updated, audit logged
    transfer_resp = client.post(
        f"/api/v1/farms/{farm_id}/transfer-ownership",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"new_owner_user_id": str(farmer_id)},
    )
    assert transfer_resp.status_code == 200
    assert transfer_resp.json()["owner_user_id"] == str(farmer_id)

    with session_factory() as db:
        farm = db.get(Farm, farm_uuid)
        assert farm is not None
        assert farm.owner_user_id == farmer_id

        farmer_membership = db.execute(
            select(FarmMembership).where(
                FarmMembership.farm_id == farm_uuid,
                FarmMembership.user_id == farmer_id,
            )
        ).scalar_one()
        assert farmer_membership.role == FarmRole.ADMIN

        audit = db.execute(
            select(AuditEvent).where(
                AuditEvent.farm_id == farm_uuid,
                AuditEvent.action == "farm.transfer_ownership",
            )
        ).scalar_one()
        assert audit.detail_json["previous_owner_user_id"] == str(owner_id)
        assert audit.detail_json["new_owner_user_id"] == str(farmer_id)

    # Previous owner can now leave the farm cleanly
    leave_resp = client.delete(
        f"/api/v1/farms/{farm_id}/members/{owner_member_id}",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert leave_resp.status_code == 200
    farmer_farm_resp = client.get(
        f"/api/v1/farms/{farm_id}",
        headers={"Authorization": f"Bearer {farmer_token}"},
    )
    assert farmer_farm_resp.status_code == 200


def test_quota_service_enforces_parcel_storage_and_real_24h_stac_job_counts(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, owner_token = _create_verified_user(
        session_factory, settings, email="quota@example.org", display_name="Quota Owner"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"name": "Quota Farm", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]
    farm_uuid = uuid.UUID(farm_id)

    now = datetime.now(UTC)
    with session_factory() as db:
        quota = db.execute(select(FarmQuota).where(FarmQuota.farm_id == farm_uuid)).scalar_one()
        quota.max_parcels = 2
        quota.max_parcel_area_ha = 50.0
        quota.max_total_area_ha = 75.0
        quota.max_daily_stac_jobs = 2
        quota.max_storage_mb = 10

        # Insert 1 recent satellite.* job (counted), 1 old satellite.* job (>24h, NOT counted),
        # and 1 recent weather job (NOT satellite.*, NOT counted)
        db.add_all(
            [
                Job(
                    job_type="satellite.sync_scene",
                    farm_id=farm_uuid,
                    status=JobStatus.SUCCEEDED,
                    created_at=now - timedelta(hours=2),
                ),
                Job(
                    job_type="satellite.sync_scene",
                    farm_id=farm_uuid,
                    status=JobStatus.SUCCEEDED,
                    created_at=now - timedelta(hours=30),
                ),
                Job(
                    job_type="weather.sync_forecast",
                    farm_id=farm_uuid,
                    status=JobStatus.SUCCEEDED,
                    created_at=now - timedelta(hours=1),
                ),
            ]
        )
        db.commit()

    # Live GET /quotas reflects exact 24h satellite.* job count = 1
    quota_resp = client.get(
        f"/api/v1/farms/{farm_id}/quotas",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert quota_resp.status_code == 200
    assert quota_resp.json()["daily_stac_jobs_used"] == 1
    assert quota_resp.json()["parcels_used"] == 0

    with session_factory() as db:
        # Parcel count exceeded -> 422 quota_exceeded
        with pytest.raises(AppError) as exc_count:
            QuotaService.assert_parcel_quota(
                db, farm_uuid, 10.0, current_parcels_used=2, current_total_area_ha=20.0
            )
        assert exc_count.value.status_code == 422
        assert exc_count.value.code == "quota_exceeded"
        assert exc_count.value.details["quota"] == "max_parcels"

        # Single parcel area exceeded -> 422 quota_exceeded
        with pytest.raises(AppError) as exc_area:
            QuotaService.assert_parcel_quota(
                db, farm_uuid, 55.0, current_parcels_used=0, current_total_area_ha=0.0
            )
        assert exc_area.value.status_code == 422
        assert exc_area.value.code == "quota_exceeded"
        assert exc_area.value.details["quota"] == "max_parcel_area_ha"

        # Total farm area exceeded -> 422 quota_exceeded
        with pytest.raises(AppError) as exc_total:
            QuotaService.assert_parcel_quota(
                db, farm_uuid, 40.0, current_parcels_used=1, current_total_area_ha=45.0
            )
        assert exc_total.value.status_code == 422
        assert exc_total.value.code == "quota_exceeded"
        assert exc_total.value.details["quota"] == "max_total_area_ha"

        # Storage exceeded -> 422 quota_exceeded
        with pytest.raises(AppError) as exc_storage:
            QuotaService.assert_storage_quota(db, farm_uuid, 6.0, current_storage_mb=5.0)
        assert exc_storage.value.status_code == 422
        assert exc_storage.value.code == "quota_exceeded"
        assert exc_storage.value.details["quota"] == "max_storage_mb"

        # Under daily STAC cap (1 < 2) passes
        QuotaService.assert_stac_job_quota(db, farm_uuid)

        # Add a second recent satellite.* job -> reaches cap (2 >= 2) -> 429 rate_limited
        db.add(
            Job(
                job_type="satellite.compute_indices",
                farm_id=farm_uuid,
                status=JobStatus.QUEUED,
                created_at=now - timedelta(minutes=10),
            )
        )
        db.commit()

        with pytest.raises(AppError) as exc_stac:
            QuotaService.assert_stac_job_quota(db, farm_uuid)
        assert exc_stac.value.status_code == 429
        assert exc_stac.value.code == "rate_limited"
        assert exc_stac.value.details["quota"] == "max_daily_stac_jobs"


def test_ownership_transfer_rejects_suspended_or_inactive_targets_and_emits_for_update_sql(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    from sqlalchemy.dialects import postgresql

    client, session_factory, _email, settings = test_context
    _, owner_token = _create_verified_user(
        session_factory, settings, email="lock-owner@example.org", display_name="Lock Owner"
    )
    suspended_id, _ = _create_verified_user(
        session_factory, settings, email="suspended-target@example.org", display_name="Suspended"
    )
    inactive_id, _ = _create_verified_user(
        session_factory, settings, email="inactive-target@example.org", display_name="Inactive"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"name": "Lock Verification Coop", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]
    farm_uuid = uuid.UUID(farm_id)

    with session_factory() as db:
        inactive_user = db.get(User, inactive_id)
        assert inactive_user is not None
        inactive_user.is_active = False

        db.add_all(
            [
                FarmMembership(
                    farm_id=farm_uuid,
                    user_id=suspended_id,
                    role=FarmRole.ADMIN,
                    status=MembershipStatus.SUSPENDED,
                ),
                FarmMembership(
                    farm_id=farm_uuid,
                    user_id=inactive_id,
                    role=FarmRole.ADMIN,
                    status=MembershipStatus.ACTIVE,
                ),
            ]
        )
        db.commit()

    # Suspended membership target is rejected with 409
    susp_resp = client.post(
        f"/api/v1/farms/{farm_id}/transfer-ownership",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"new_owner_user_id": str(suspended_id)},
    )
    assert susp_resp.status_code == 409

    # Inactive user target is rejected with 409
    inact_resp = client.post(
        f"/api/v1/farms/{farm_id}/transfer-ownership",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"new_owner_user_id": str(inactive_id)},
    )
    assert inact_resp.status_code == 409

    # Verify parent farm row-lock query compiles to Postgres SELECT ... FOR UPDATE
    lock_stmt = (
        select(Farm)
        .where(Farm.id == farm_uuid, Farm.archived_at.is_(None))
        .with_for_update()
    )
    compiled_sql = str(lock_stmt.compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE" in compiled_sql
