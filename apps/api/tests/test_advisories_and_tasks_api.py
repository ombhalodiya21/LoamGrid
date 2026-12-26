# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_api.dependencies.rate_limit import reset_rate_limiter
from loamgrid_core.adapters.email import EmailAdapter
from loamgrid_core.config import Settings
from loamgrid_core.models.advisories import (
    Advisory,
    DigestFrequency,
    FieldTask,
    NotificationPreference,
    TaskStatus,
)
from loamgrid_core.models.auth import AuditEvent, User
from loamgrid_core.models.farms import Farm, FarmMembership, FarmQuota, FarmRole, MembershipStatus
from loamgrid_core.models.infra import Job
from loamgrid_core.models.operations import InputCatalogItem, InputCategory, InventoryLot, MeasurementUnit
from loamgrid_core.models.parcels import CropPreset, Parcel, ParcelStatus, Season, SeasonStatus
from loamgrid_core.models.weather import WaterBalance, WaterBalanceStatus, WeatherDataKind
from loamgrid_core.security import hash_password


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
    assert res.status_code == 200, res.text
    return str(res.json()["access_token"]), user_id


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-LoamGrid-CSRF": "1"}


@pytest.fixture(autouse=True)
def _clean_rl() -> Iterator[None]:
    reset_rate_limiter()
    yield
    reset_rate_limiter()


def test_advisories_tasks_bola_and_cross_tenant_assignee_security(
    test_context: tuple[TestClient, sessionmaker[Session], EmailAdapter, Settings],
) -> None:
    client, session_factory, _email, _settings = test_context
    now_utc = datetime.now(UTC)

    admin_tok, admin_id = _register_and_login(
        client, session_factory, email="adv-admin@example.org", display_name="Admin User"
    )
    farmer_tok, farmer_id = _register_and_login(
        client, session_factory, email="adv-farmer@example.org", display_name="Farmer User"
    )
    agro_tok, agro_id = _register_and_login(
        client, session_factory, email="adv-agro@example.org", display_name="Agronomist User"
    )
    res_tok, res_id = _register_and_login(
        client, session_factory, email="adv-researcher@example.org", display_name="Researcher User"
    )
    outsider_tok, outsider_id = _register_and_login(
        client, session_factory, email="adv-outsider@example.org", display_name="Outsider User"
    )
    suspended_tok, suspended_id = _register_and_login(
        client, session_factory, email="adv-suspended@example.org", display_name="Suspended User"
    )
    _ = suspended_tok

    with session_factory() as db:
        farm = Farm(
            name="Advisory Test Farm",
            country_code="US",
            timezone="UTC",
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
        for uid, role, st in (
            (admin_id, FarmRole.ADMIN, MembershipStatus.ACTIVE),
            (farmer_id, FarmRole.FARMER, MembershipStatus.ACTIVE),
            (agro_id, FarmRole.AGRONOMIST, MembershipStatus.ACTIVE),
            (res_id, FarmRole.RESEARCHER, MembershipStatus.ACTIVE),
            (suspended_id, FarmRole.FARMER, MembershipStatus.SUSPENDED),
        ):
            db.add(FarmMembership(farm_id=farm.id, user_id=uid, role=role, status=st))

        preset = db.execute(select(CropPreset).limit(1)).scalar_one()
        parcel = Parcel(
            farm_id=farm.id,
            parcel_code="P-101",
            name="West Ridge",
            boundary="SRID=4326;POLYGON((0 0,0.01 0,0.01 0.01,0 0.01,0 0))",
            area_ha=12.0,
            perimeter_m=1200.0,
            perimeter_crs_epsg=32631,
            centroid="SRID=4326;POINT(0.005 0.005)",
            status=ParcelStatus.ACTIVE,
            created_by_user_id=admin_id,
        )
        db.add(parcel)
        db.flush()
        season = Season(
            parcel_id=parcel.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name="Winter Wheat",
            crop_preset_id=preset.id,
            status=SeasonStatus.ACTIVE,
        )
        db.add(season)
        db.flush()

        db.add(
            WaterBalance(
                parcel_id=parcel.id,
                farm_id=farm.id,
                season_id=season.id,
                balance_date=now_utc.date(),
                weather_data_kind=WeatherDataKind.REANALYSIS,
                weather_provider="nasa_power",
                et0_mm=5.5,
                kc=1.15,
                etc_mm=6.3,
                cumulative_deficit_mm=82.5,
                status=WaterBalanceStatus.COMPUTED,
                missing_inputs=[],
                method_version="fao56-water-balance-v1.0",
                assumptions_json=[],
                computed_at=now_utc,
            )
        )
        db.commit()
        farm_id = farm.id
        parcel_id = parcel.id

    # 1. Outsider is blocked with 403 across all endpoints
    assert (
        client.get(
            f"/api/v1/farms/{farm_id}/advisories", headers=_auth_headers(outsider_tok)
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/farms/{farm_id}/advisories/evaluate",
            headers=_auth_headers(outsider_tok),
            json={},
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/farms/{farm_id}/tasks", headers=_auth_headers(outsider_tok)
        ).status_code
        == 403
    )

    # 2. Researcher can read advisories & tasks (200) but receives 403 on write operations
    assert (
        client.get(
            f"/api/v1/farms/{farm_id}/advisories", headers=_auth_headers(res_tok)
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/farms/{farm_id}/tasks", headers=_auth_headers(res_tok)
        ).status_code
        == 200
    )
    eval_res_denied = client.post(
        f"/api/v1/farms/{farm_id}/advisories/evaluate",
        headers=_auth_headers(res_tok),
        json={},
    )
    assert eval_res_denied.status_code == 403
    assert eval_res_denied.json()["error"]["code"] == "insufficient_scope"

    task_res_denied = client.post(
        f"/api/v1/farms/{farm_id}/tasks",
        headers=_auth_headers(res_tok),
        json={"title": "Blocked task"},
    )
    assert task_res_denied.status_code == 403
    assert task_res_denied.json()["error"]["code"] == "insufficient_scope"

    # 3. Agronomist evaluates rules synchronously -> 1 high advisory persisted & deduplicated
    eval_ok = client.post(
        f"/api/v1/farms/{farm_id}/advisories/evaluate",
        headers=_auth_headers(agro_tok),
        json={},
    )
    assert eval_ok.status_code == 200, eval_ok.text
    assert eval_ok.json()["created"] == 1
    assert eval_ok.json()["open_total"] == 1

    # Re-evaluating dedupes cleanly
    eval_again = client.post(
        f"/api/v1/farms/{farm_id}/advisories/evaluate",
        headers=_auth_headers(farmer_tok),
        json={},
    )
    assert eval_again.status_code == 200
    assert eval_again.json()["created"] == 0
    assert eval_again.json()["updated"] == 1

    list_adv = client.get(
        f"/api/v1/farms/{farm_id}/advisories", headers=_auth_headers(admin_tok)
    )
    assert list_adv.status_code == 200
    adv_body = list_adv.json()
    assert adv_body["open_high"] == 1
    assert adv_body["open_total"] == 1
    adv_id = adv_body["items"][0]["id"]
    assert adv_body["items"][0]["rule_code"] == "water_deficit_inspect"

    # Researcher blocked on PATCH advisory & convert-to-task
    assert (
        client.patch(
            f"/api/v1/advisories/{adv_id}",
            headers=_auth_headers(res_tok),
            json={"action": "acknowledge"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/advisories/{adv_id}/convert-to-task",
            headers=_auth_headers(res_tok),
            json={},
        ).status_code
        == 403
    )

    # 4. Cross-tenant & suspended assignee blocked with 422 invalid_assignee!
    cross_tenant_convert = client.post(
        f"/api/v1/advisories/{adv_id}/convert-to-task",
        headers=_auth_headers(farmer_tok),
        json={"assigned_to_user_id": str(outsider_id)},
    )
    assert cross_tenant_convert.status_code == 422
    assert cross_tenant_convert.json()["error"]["code"] == "invalid_assignee"

    suspended_create = client.post(
        f"/api/v1/farms/{farm_id}/tasks",
        headers=_auth_headers(admin_tok),
        json={"title": "Check gate", "assigned_to_user_id": str(suspended_id)},
    )
    assert suspended_create.status_code == 422
    assert suspended_create.json()["error"]["code"] == "invalid_assignee"

    # 5. Convert advisory to task assigned to active farmer -> creates task & acknowledges advisory
    convert_ok = client.post(
        f"/api/v1/advisories/{adv_id}/convert-to-task",
        headers=_auth_headers(agro_tok),
        json={
            "assigned_to_user_id": str(farmer_id),
            "due_date": date(2026, 7, 20).isoformat(),
        },
    )
    assert convert_ok.status_code == 201, convert_ok.text
    task_data = convert_ok.json()
    task_id = task_data["id"]
    assert task_data["advisory_id"] == adv_id
    assert task_data["parcel_id"] == str(parcel_id)
    assert task_data["assigned_to_user_id"] == str(farmer_id)
    assert task_data["priority"] == "high"

    # Verify advisory is now acknowledged with task_count == 1
    adv_after = client.get(
        f"/api/v1/farms/{farm_id}/advisories", headers=_auth_headers(admin_tok)
    ).json()
    assert adv_after["items"][0]["status"] == "acknowledged"
    assert adv_after["items"][0]["task_count"] == 1

    # 6. Task lifecycle: farmer marks done (sets completed_at), reopens (clears), admin archives
    done_res = client.patch(
        f"/api/v1/tasks/{task_id}",
        headers=_auth_headers(farmer_tok),
        json={"status": "done", "completion_notes": "Irrigated 25 mm."},
    )
    assert done_res.status_code == 200
    assert done_res.json()["status"] == "done"
    assert done_res.json()["completed_at"] is not None

    # Cross-tenant assignee rejected on PATCH too
    bad_reassign = client.patch(
        f"/api/v1/tasks/{task_id}",
        headers=_auth_headers(admin_tok),
        json={"assigned_to_user_id": str(outsider_id)},
    )
    assert bad_reassign.status_code == 422
    assert bad_reassign.json()["error"]["code"] == "invalid_assignee"

    reopen_res = client.patch(
        f"/api/v1/tasks/{task_id}",
        headers=_auth_headers(farmer_tok),
        json={"status": "todo"},
    )
    assert reopen_res.status_code == 200
    assert reopen_res.json()["completed_at"] is None

    # Advisory snooze, dismiss, resolve
    assert (
        client.patch(
            f"/api/v1/advisories/{adv_id}",
            headers=_auth_headers(farmer_tok),
            json={"action": "snooze", "snooze_days": 7},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/advisories/{adv_id}",
            headers=_auth_headers(admin_tok),
            json={"action": "dismiss", "dismissed_reason": "Already scheduled irrigation"},
        ).json()["status"]
        == "dismissed"
    )

    # Archive task
    del_res = client.delete(f"/api/v1/tasks/{task_id}", headers=_auth_headers(admin_tok))
    assert del_res.status_code == 200
    assert del_res.json()["archived"] is True
    assert (
        client.get(
            f"/api/v1/farms/{farm_id}/tasks", headers=_auth_headers(admin_tok)
        ).json()["total"]
        == 0
    )

    # 7. Methodology sync includes advisory-rules-v1.0
    meth = client.get("/api/v1/methodology")
    assert meth.status_code == 200
    versions = {f["method_version"] for f in meth.json()["formulas"]}
    assert "advisory-rules-v1.0" in versions


def test_snoozed_counts_kolkata_overdue_archived_parcel_guard_and_member_revocation(
    test_context: tuple[TestClient, sessionmaker[Session], EmailAdapter, Settings],
) -> None:
    from zoneinfo import ZoneInfo

    client, session_factory, _email, _settings = test_context
    now_utc = datetime.now(UTC)

    admin_tok, admin_id = _register_and_login(
        client, session_factory, email="rev-admin@example.org", display_name="Rev Admin"
    )
    farmer_tok, farmer_id = _register_and_login(
        client, session_factory, email="rev-farmer@example.org", display_name="Rev Farmer"
    )

    with session_factory() as db:
        farm = Farm(
            name="Kolkata Ops Farm",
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
        farmer_membership = FarmMembership(
            farm_id=farm.id,
            user_id=farmer_id,
            role=FarmRole.FARMER,
            status=MembershipStatus.ACTIVE,
        )
        db.add(farmer_membership)

        preset = db.execute(select(CropPreset).limit(1)).scalar_one()
        active_parcel = Parcel(
            farm_id=farm.id,
            parcel_code="K-01",
            name="Active Block",
            boundary="SRID=4326;POLYGON((70.8 22.3,70.81 22.3,70.81 22.31,70.8 22.31,70.8 22.3))",
            area_ha=10.0,
            perimeter_m=1000.0,
            perimeter_crs_epsg=32642,
            centroid="SRID=4326;POINT(70.805 22.305)",
            status=ParcelStatus.ACTIVE,
            created_by_user_id=admin_id,
        )
        archived_parcel = Parcel(
            farm_id=farm.id,
            parcel_code="K-ARCH",
            name="Archived Block",
            boundary="SRID=4326;POLYGON((70.82 22.3,70.83 22.3,70.83 22.31,70.82 22.31,70.82 22.3))",
            area_ha=10.0,
            perimeter_m=1000.0,
            perimeter_crs_epsg=32642,
            centroid="SRID=4326;POINT(70.825 22.305)",
            status=ParcelStatus.ARCHIVED,
            archived_at=now_utc,
            created_by_user_id=admin_id,
        )
        db.add_all([active_parcel, archived_parcel])
        db.flush()

        season = Season(
            parcel_id=active_parcel.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name="Winter Wheat",
            crop_preset_id=preset.id,
            status=SeasonStatus.ACTIVE,
        )
        db.add(season)
        db.flush()
        db.add(
            WaterBalance(
                parcel_id=active_parcel.id,
                farm_id=farm.id,
                season_id=season.id,
                balance_date=now_utc.date(),
                weather_data_kind=WeatherDataKind.REANALYSIS,
                weather_provider="nasa_power",
                et0_mm=5.5,
                kc=1.15,
                etc_mm=6.3,
                cumulative_deficit_mm=85.0,
                status=WaterBalanceStatus.COMPUTED,
                missing_inputs=[],
                method_version="fao56-water-balance-v1.0",
                assumptions_json=[],
                computed_at=now_utc,
            )
        )

        # Orphaned open advisory pointing to an archived parcel
        archived_adv = Advisory(
            farm_id=farm.id,
            parcel_id=archived_parcel.id,
            rule_code="water_deficit_inspect",
            fingerprint=f"water_deficit:{archived_parcel.id}:arch",
            severity="high",
            status="open",
            epistemic_badge="ESTIMATED",
            data_kind="reanalysis",
            title="Stale archived parcel advisory",
            summary="Should not convert to task.",
            recommended_action="Archive check.",
            thresholds_json={},
            evidence_json={},
            advisory_boundary_note="Model estimate.",
            first_detected_at=now_utc,
            last_evaluated_at=now_utc,
        )
        db.add(archived_adv)

        # Catalog item & inventory lot for auto-eval hook check
        spray_item = InputCatalogItem(
            farm_id=farm.id,
            name="Azoxystrobin",
            category=InputCategory.CROP_PROTECTION,
            unit=MeasurementUnit.L,
            phi_days=14,
            rei_hours=12,
            created_by_user_id=admin_id,
        )
        db.add(spray_item)
        db.flush()
        lot = InventoryLot(
            farm_id=farm.id,
            input_item_id=spray_item.id,
            batch_code="AZO-01",
            quantity_initial=Decimal("10.0"),
            quantity_remaining=Decimal("10.0"),
            purchased_at=now_utc.date(),
            created_by_user_id=admin_id,
        )
        db.add(lot)

        # Farmer turns on daily digest preference
        db.add(
            NotificationPreference(
                user_id=farmer_id,
                farm_id=farm.id,
                digest_frequency=DigestFrequency.DAILY,
                digest_hour_local=7,
            )
        )
        db.commit()

        farm_id = farm.id
        active_parcel_id = active_parcel.id
        archived_adv_id = archived_adv.id
        farmer_membership_id = farmer_membership.id
        spray_item_id = spray_item.id
        lot_id = lot.id

    # 1. Evaluate active parcel -> 1 open high advisory; snoozing drops both list AND summary counts!
    eval_resp = client.post(
        f"/api/v1/farms/{farm_id}/advisories/evaluate",
        headers=_auth_headers(admin_tok),
        json={"parcel_id": str(active_parcel_id)},
    )
    assert eval_resp.status_code == 200
    assert eval_resp.json()["created"] == 1

    active_list = client.get(
        f"/api/v1/farms/{farm_id}/advisories?parcel_id={active_parcel_id}",
        headers=_auth_headers(admin_tok),
    ).json()
    assert active_list["open_high"] == 1
    assert active_list["open_total"] == 1
    active_adv_id = active_list["items"][0]["id"]

    assert (
        client.patch(
            f"/api/v1/advisories/{active_adv_id}",
            headers=_auth_headers(admin_tok),
            json={"action": "snooze", "snooze_days": 3},
        ).status_code
        == 200
    )

    hidden_snoozed = client.get(
        f"/api/v1/farms/{farm_id}/advisories?parcel_id={active_parcel_id}&include_snoozed=false",
        headers=_auth_headers(admin_tok),
    ).json()
    assert hidden_snoozed["total"] == 0
    assert hidden_snoozed["items"] == []
    assert hidden_snoozed["open_high"] == 0
    assert hidden_snoozed["open_total"] == 0

    shown_snoozed = client.get(
        f"/api/v1/farms/{farm_id}/advisories?parcel_id={active_parcel_id}&include_snoozed=true",
        headers=_auth_headers(admin_tok),
    ).json()
    assert shown_snoozed["total"] == 1
    assert shown_snoozed["open_high"] == 1
    assert shown_snoozed["open_total"] == 1

    # 2. convert-to-task rejects archived parcel's advisory cleanly (422 invalid_input)
    arch_convert = client.post(
        f"/api/v1/advisories/{archived_adv_id}/convert-to-task",
        headers=_auth_headers(admin_tok),
        json={},
    )
    assert arch_convert.status_code == 422
    assert arch_convert.json()["error"]["code"] == "invalid_input"

    # 3. Asia/Kolkata farm_today overdue_only filter check
    kolkata_today = datetime.now(UTC).astimezone(ZoneInfo("Asia/Kolkata")).date()
    overdue_task = client.post(
        f"/api/v1/farms/{farm_id}/tasks",
        headers=_auth_headers(admin_tok),
        json={
            "title": "Overdue open task",
            "due_date": (kolkata_today - timedelta(days=1)).isoformat(),
            "assigned_to_user_id": str(farmer_id),
        },
    ).json()
    not_due_task = client.post(
        f"/api/v1/farms/{farm_id}/tasks",
        headers=_auth_headers(admin_tok),
        json={
            "title": "Due today Kolkata",
            "due_date": kolkata_today.isoformat(),
            "assigned_to_user_id": str(farmer_id),
        },
    ).json()
    done_task = client.post(
        f"/api/v1/farms/{farm_id}/tasks",
        headers=_auth_headers(admin_tok),
        json={
            "title": "Already done task",
            "due_date": (kolkata_today - timedelta(days=2)).isoformat(),
            "assigned_to_user_id": str(farmer_id),
        },
    ).json()
    client.patch(
        f"/api/v1/tasks/{done_task['id']}",
        headers=_auth_headers(farmer_tok),
        json={"status": "done"},
    )

    overdue_resp = client.get(
        f"/api/v1/farms/{farm_id}/tasks?overdue_only=true",
        headers=_auth_headers(admin_tok),
    ).json()
    assert overdue_resp["total"] == 1
    assert overdue_resp["items"][0]["id"] == overdue_task["id"]
    assert overdue_resp["items"][0]["is_overdue"] is True
    assert not_due_task["is_overdue"] is False

    # 4. POST /parcels/{id}/applications with PHI spray & lot depletion <= 15% auto-enqueues
    #    deduplicated advisories.evaluate_farm job (parcel_id=None when inventory <= 15%)
    app_resp = client.post(
        f"/api/v1/parcels/{active_parcel_id}/applications",
        headers=_auth_headers(admin_tok),
        json={
            "operation_type": "spraying",
            "input_item_id": str(spray_item_id),
            "inventory_lot_id": str(lot_id),
            "quantity_total": "9.0",
            "unit": "l",
            "applied_at": now_utc.isoformat(),
        },
    )
    assert app_resp.status_code == 201, app_resp.text

    with session_factory() as db:
        eval_jobs = list(
            db.execute(
                select(Job).where(
                    Job.farm_id == farm_id,
                    Job.job_type == "advisories.evaluate_farm",
                )
            )
            .scalars()
            .all()
        )
        assert len(eval_jobs) == 1
        assert eval_jobs[0].dedupe_key == f"advisories:{farm_id}:eval"
        assert eval_jobs[0].payload == {"farm_id": str(farm_id), "parcel_id": None}

    # 5. Suspending/removing member turns off digest_frequency AND unassigns open/in-progress tasks
    suspend_resp = client.patch(
        f"/api/v1/farms/{farm_id}/members/{farmer_membership_id}",
        headers=_auth_headers(admin_tok),
        json={"status": "suspended"},
    )
    assert suspend_resp.status_code == 200

    with session_factory() as db:
        pref = db.execute(
            select(NotificationPreference).where(
                NotificationPreference.farm_id == farm_id,
                NotificationPreference.user_id == farmer_id,
            )
        ).scalar_one()
        assert pref.digest_frequency == DigestFrequency.OFF

        t_overdue = db.get(FieldTask, uuid.UUID(overdue_task["id"]))
        t_today = db.get(FieldTask, uuid.UUID(not_due_task["id"]))
        t_done = db.get(FieldTask, uuid.UUID(done_task["id"]))
        assert t_overdue is not None and t_overdue.assigned_to_user_id is None
        assert t_today is not None and t_today.assigned_to_user_id is None
        assert t_done is not None and t_done.assigned_to_user_id == farmer_id
        assert t_done.status == TaskStatus.DONE

        revoke_audits = list(
            db.execute(
                select(AuditEvent).where(
                    AuditEvent.farm_id == farm_id,
                    AuditEvent.action == "field_task.unassign_on_member_revoke",
                )
            )
            .scalars()
            .all()
        )
        assert len(revoke_audits) == 2
