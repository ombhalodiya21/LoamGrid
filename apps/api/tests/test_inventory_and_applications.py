# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_api.services.weather_service import recompute_parcel_season_water_balance
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.operations import CostEntry
from loamgrid_core.models.parcels import CropPreset, Parcel, Season, SeasonStatus
from loamgrid_core.models.weather import WaterBalance, WeatherDataKind, WeatherGranularity, WeatherRecord
from loamgrid_core.security import create_access_token, hash_password

PARCEL_POLY = {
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
            password_hash=hash_password("OpsTest2026!"),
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


def test_inventory_drawdown_insufficient_conflict_reversal_and_npk_bridge(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, owner_token = _create_user(
        session_factory, settings, email="ops-inv-owner@example.org", display_name="Owner"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(owner_token),
        json={"name": "Inventory Ledger Farm", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]

    parcel_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(owner_token),
        json={"name": "North Block", "boundary": PARCEL_POLY},
    ).json()
    parcel_id = parcel_resp["id"]
    parcel_area_ha = Decimal(str(parcel_resp["area_ha"]))

    # 1. Create Urea (46-0-0) & DAP (18-46-0) catalog items + inventory lots
    urea_resp = client.post(
        f"/api/v1/farms/{farm_id}/catalog",
        headers=_headers(owner_token),
        json={
            "name": "Granular Urea 46-0-0",
            "category": "fertilizer",
            "unit": "kg",
            "n_pct": "46.00",
            "p2o5_pct": "0.00",
            "k2o_pct": "0.00",
        },
    )
    assert urea_resp.status_code == 201
    urea_id = urea_resp.json()["id"]

    dap_resp = client.post(
        f"/api/v1/farms/{farm_id}/catalog",
        headers=_headers(owner_token),
        json={
            "name": "DAP 18-46-0",
            "category": "fertilizer",
            "unit": "kg",
            "n_pct": "18.00",
            "p2o5_pct": "46.00",
            "k2o_pct": "0.00",
        },
    )
    assert dap_resp.status_code == 201
    dap_id = dap_resp.json()["id"]

    today_date = datetime.now(UTC).date()
    today_iso = today_date.isoformat()

    urea_lot = client.post(
        f"/api/v1/farms/{farm_id}/inventory-lots",
        headers=_headers(owner_token),
        json={
            "input_item_id": urea_id,
            "batch_code": f"UREA-{today_date.year}-A",
            "quantity_initial": "100.0000",
            "unit_cost": "1.25",
            "currency_code": "USD",
            "purchased_at": f"{today_date.year}-01-01",
        },
    )
    assert urea_lot.status_code == 201
    urea_lot_id = urea_lot.json()["id"]

    # 2. Draw 40 kg from 100 kg Urea lot -> 60.0000 kg remaining + auto CostEntry ($50.00)
    app_urea = client.post(
        f"/api/v1/parcels/{parcel_id}/applications",
        headers=_headers(owner_token),
        json={
            "operation_type": "fertilization",
            "input_item_id": urea_id,
            "inventory_lot_id": urea_lot_id,
            "applied_at": f"{today_iso}T01:00:00Z",
            "quantity_total": "40.0000",
            "unit": "kg",
            "area_treated_ha": "2.0000",
            "auto_record_cost": True,
        },
    )
    assert app_urea.status_code == 201
    app_urea_body = app_urea.json()
    app_urea_id = app_urea_body["data"]["id"]
    auto_cost_id = app_urea_body["data"]["auto_cost_entry_id"]
    assert auto_cost_id is not None
    assert Decimal(app_urea_body["data"]["lot_deducted_quantity"]) == Decimal("40.0000")

    lots_after = client.get(
        f"/api/v1/farms/{farm_id}/inventory-lots",
        headers=_headers(owner_token),
    ).json()["items"]
    assert Decimal(lots_after[0]["quantity_remaining"]) == Decimal("60.0000")

    costs_after = client.get(
        f"/api/v1/farms/{farm_id}/costs",
        headers=_headers(owner_token),
    ).json()["items"]
    assert len(costs_after) == 1
    assert Decimal(costs_after[0]["amount"]) == Decimal("50.00")
    assert costs_after[0]["auto_generated"] is True

    # 3. Attempting to draw 70 kg from remaining 60 kg returns 409 insufficient_inventory
    overdraw = client.post(
        f"/api/v1/parcels/{parcel_id}/applications",
        headers=_headers(owner_token),
        json={
            "operation_type": "fertilization",
            "input_item_id": urea_id,
            "inventory_lot_id": urea_lot_id,
            "applied_at": f"{today_iso}T02:00:00Z",
            "quantity_total": "70.0000",
            "unit": "kg",
            "area_treated_ha": "2.0000",
        },
    )
    assert overdraw.status_code == 409
    assert overdraw.json()["error"]["code"] == "insufficient_inventory"

    # Confirm remaining balance stayed 60.0000
    lots_after_fail = client.get(
        f"/api/v1/farms/{farm_id}/inventory-lots",
        headers=_headers(owner_token),
    ).json()["items"]
    assert Decimal(lots_after_fail[0]["quantity_remaining"]) == Decimal("60.0000")

    # 4. Log DAP 50 kg over 2.0 ha (without lot) + check applied-nutrients bridge
    app_dap = client.post(
        f"/api/v1/parcels/{parcel_id}/applications",
        headers=_headers(owner_token),
        json={
            "operation_type": "fertilization",
            "input_item_id": dap_id,
            "applied_at": f"{today_iso}T03:00:00Z",
            "quantity_total": "50.0000",
            "unit": "kg",
            "area_treated_ha": "2.0000",
        },
    )
    assert app_dap.status_code == 201

    npk_resp = client.get(
        f"/api/v1/parcels/{parcel_id}/applied-nutrients",
        headers=_headers(owner_token),
    )
    assert npk_resp.status_code == 200
    npk_json = npk_resp.json()
    npk_data = npk_json["data"]
    # Whole-parcel weighted delivery:
    # Urea: 40 * 0.46 = 18.4 kg N; DAP: 50 * 0.18 = 9.0 kg N -> 27.4 kg N / parcel_area_ha
    # DAP P2O5: 50 * 0.46 = 23.0 kg P2O5 / parcel_area_ha
    expected_n = (Decimal("27.4000") / parcel_area_ha).quantize(Decimal("0.0001"))
    expected_p = (Decimal("23.0000") / parcel_area_ha).quantize(Decimal("0.0001"))
    assert Decimal(npk_data["applied_n_kg_ha"]) == expected_n
    assert Decimal(npk_data["applied_p2o5_kg_ha"]) == expected_p
    assert npk_data["fertilizer_application_count"] == 2
    assert npk_data["scope_note"] is not None
    assert any("Spot-treatment disclosure" in a for a in npk_json["provenance"]["assumptions"])

    # 5. Soft-archive the 40 kg Urea application -> restores 100.0000 kg and archives auto CostEntry
    del_resp = client.delete(
        f"/api/v1/applications/{app_urea_id}",
        headers=_headers(owner_token),
    )
    assert del_resp.status_code == 200
    assert del_resp.json()["archived"] is True

    lots_restored = client.get(
        f"/api/v1/farms/{farm_id}/inventory-lots",
        headers=_headers(owner_token),
    ).json()["items"]
    assert Decimal(lots_restored[0]["quantity_remaining"]) == Decimal("100.0000")

    with session_factory() as db:
        auto_cost = db.get(CostEntry, uuid.UUID(auto_cost_id))
        assert auto_cost is not None
        assert auto_cost.archived_at is not None

    # Applied nutrients now reflects only the DAP application (9.0 kg N / parcel_area_ha)
    npk_after_archive = client.get(
        f"/api/v1/parcels/{parcel_id}/applied-nutrients",
        headers=_headers(owner_token),
    ).json()["data"]
    expected_dap_n = (Decimal("9.0000") / parcel_area_ha).quantize(Decimal("0.0001"))
    assert Decimal(npk_after_archive["applied_n_kg_ha"]) == expected_dap_n
    assert Decimal(npk_after_archive["applied_p2o5_kg_ha"]) == expected_p
    assert parcel_area_ha > Decimal("0")


def test_live_fao56_irrigation_bridge_updates_and_reverts_water_balance(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, owner_token = _create_user(
        session_factory, settings, email="ops-irr-owner@example.org", display_name="Irr Owner"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(owner_token),
        json={"name": "Irrigation Bridge Farm", "country_code": "IN", "timezone": "UTC"},
    ).json()["id"]

    parcel_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(owner_token),
        json={"name": "Irrigated Wheat", "boundary": PARCEL_POLY},
    ).json()
    parcel_id = parcel_resp["id"]

    today = datetime.now(UTC).date()
    sowing_date = today - timedelta(days=4)

    # Seed season + daily weather records and compute baseline water_balances
    with session_factory() as db:
        preset = db.execute(
            select(CropPreset).where(CropPreset.slug == "winter_wheat")
        ).scalar_one()
        parcel_obj = db.get(Parcel, uuid.UUID(parcel_id))
        farm_obj = db.get(Farm, uuid.UUID(farm_id))
        assert parcel_obj is not None and farm_obj is not None

        season = Season(
            parcel_id=parcel_obj.id,
            farm_id=farm_obj.id,
            season_year=today.year,
            crop_name="Winter Wheat",
            crop_preset_id=preset.id,
            sowing_date=sowing_date,
            status=SeasonStatus.ACTIVE,
        )
        db.add(season)
        db.flush()

        for offset in range(5):
            d = sowing_date + timedelta(days=offset)
            db.add(
                WeatherRecord(
                    parcel_id=parcel_obj.id,
                    farm_id=farm_obj.id,
                    provider="open_meteo",
                    data_kind=WeatherDataKind.REANALYSIS,
                    granularity=WeatherGranularity.DAILY,
                    observed_at=datetime(d.year, d.month, d.day, 12, 0, tzinfo=UTC),
                    local_date=d,
                    timezone_name="UTC",
                    elevation_m=120.0,
                    temp_c=22.0,
                    tmin_c=14.0,
                    tmax_c=30.0,
                    rh_pct=50.0,
                    rh_min_pct=30.0,
                    rh_max_pct=70.0,
                    precip_mm=0.0,
                    wind_2m_ms=2.0,
                    solar_rad_mj_m2=20.0,
                    source_identifier="test-seed",
                    retrieved_at=datetime.now(UTC),
                )
            )
        db.flush()
        recompute_parcel_season_water_balance(
            db,
            parcel=parcel_obj,
            farm=farm_obj,
            season=season,
            commit=True,
        )
        season_id = str(season.id)

    target_date = sowing_date + timedelta(days=3)

    # Baseline cumulative deficit before irrigation
    with session_factory() as db:
        baseline_wb = db.execute(
            select(WaterBalance).where(
                WaterBalance.parcel_id == uuid.UUID(parcel_id),
                WaterBalance.balance_date == target_date,
            )
        ).scalar_one()
        assert baseline_wb.irrigation_mm == 0.0
        baseline_deficit = baseline_wb.cumulative_deficit_mm
        assert baseline_deficit is not None and baseline_deficit > 0.0

    # Log a 25 mm irrigation application on target_date
    irr_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/applications",
        headers=_headers(owner_token),
        json={
            "season_id": season_id,
            "operation_type": "irrigation",
            "applied_at": f"{target_date.isoformat()}T06:30:00Z",
            "quantity_total": "25.0",
            "unit": "mm",
            "area_treated_ha": "1.0",
        },
    )
    assert irr_resp.status_code == 201
    irr_id = irr_resp.json()["data"]["id"]
    assert Decimal(irr_resp.json()["data"]["irrigation_mm"]) == Decimal("25.00")

    # Verify water_balances.irrigation_mm == 25.0 and cumulative_deficit_mm decreased immediately
    with session_factory() as db:
        updated_wb = db.execute(
            select(WaterBalance).where(
                WaterBalance.parcel_id == uuid.UUID(parcel_id),
                WaterBalance.balance_date == target_date,
            )
        ).scalar_one()
        assert updated_wb.irrigation_mm == 25.0
        assert updated_wb.cumulative_deficit_mm is not None
        assert updated_wb.cumulative_deficit_mm < baseline_deficit

    # Archive the irrigation log -> irrigation_mm returns to 0.0 immediately
    del_irr = client.delete(
        f"/api/v1/applications/{irr_id}",
        headers=_headers(owner_token),
    )
    assert del_irr.status_code == 200

    with session_factory() as db:
        reverted_wb = db.execute(
            select(WaterBalance).where(
                WaterBalance.parcel_id == uuid.UUID(parcel_id),
                WaterBalance.balance_date == target_date,
            )
        ).scalar_one()
        assert reverted_wb.irrigation_mm == 0.0
        assert reverted_wb.cumulative_deficit_mm == baseline_deficit


def test_double_archive_idempotency_lot_edit_conflict_and_catalog_archive_reads(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, owner_token = _create_user(
        session_factory, settings, email="ops-concurrency@example.org", display_name="Concurrency Owner"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(owner_token),
        json={"name": "Lock Audit Farm", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]
    parcel_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(owner_token),
        json={"name": "South Block", "boundary": PARCEL_POLY},
    ).json()["id"]

    item_id = client.post(
        f"/api/v1/farms/{farm_id}/catalog",
        headers=_headers(owner_token),
        json={"name": "Urea 46", "category": "fertilizer", "unit": "kg", "n_pct": "46"},
    ).json()["id"]
    lot_id = client.post(
        f"/api/v1/farms/{farm_id}/inventory-lots",
        headers=_headers(owner_token),
        json={
            "input_item_id": item_id,
            "batch_code": "U-100",
            "quantity_initial": "100",
            "unit_cost": "1.00",
            "currency_code": "USD",
            "purchased_at": "2026-06-01",
        },
    ).json()["id"]

    app_id = client.post(
        f"/api/v1/parcels/{parcel_id}/applications",
        headers=_headers(owner_token),
        json={
            "operation_type": "fertilization",
            "input_item_id": item_id,
            "inventory_lot_id": lot_id,
            "applied_at": "2026-06-05T09:00:00Z",
            "quantity_total": "60",
            "unit": "kg",
        },
    ).json()["data"]["id"]

    # Attempting to reduce quantity_initial below already_used (60 kg) returns 409
    bad_patch = client.patch(
        f"/api/v1/inventory-lots/{lot_id}",
        headers=_headers(owner_token),
        json={"quantity_initial": "50"},
    )
    assert bad_patch.status_code == 409
    assert bad_patch.json()["error"]["code"] == "duplicate_or_state_conflict"
    assert bad_patch.json()["error"]["details"]["reason"] == "quantity_below_consumed"

    # Valid quantity_initial increase (100 -> 150) adjusts quantity_remaining (40 -> 90)
    ok_patch = client.patch(
        f"/api/v1/inventory-lots/{lot_id}",
        headers=_headers(owner_token),
        json={"quantity_initial": "150"},
    )
    assert ok_patch.status_code == 200
    assert Decimal(ok_patch.json()["quantity_initial"]) == Decimal("150.0000")
    assert Decimal(ok_patch.json()["quantity_remaining"]) == Decimal("90.0000")

    # Double archive: 1st returns 200 (restores +60 -> 150), 2nd returns 404 without double restore
    del1 = client.delete(f"/api/v1/applications/{app_id}", headers=_headers(owner_token))
    assert del1.status_code == 200
    del2 = client.delete(f"/api/v1/applications/{app_id}", headers=_headers(owner_token))
    assert del2.status_code == 404

    lots_after = client.get(f"/api/v1/farms/{farm_id}/inventory-lots", headers=_headers(owner_token)).json()["items"]
    assert Decimal(lots_after[0]["quantity_remaining"]) == Decimal("150.0000")

    # Re-apply 30 kg, then archive catalog item -> historical reads still succeed and re-creating same name succeeds
    client.post(
        f"/api/v1/parcels/{parcel_id}/applications",
        headers=_headers(owner_token),
        json={
            "operation_type": "fertilization",
            "input_item_id": item_id,
            "inventory_lot_id": lot_id,
            "applied_at": "2026-06-06T09:00:00Z",
            "quantity_total": "30",
            "unit": "kg",
        },
    )
    arch_cat = client.delete(f"/api/v1/catalog/{item_id}", headers=_headers(owner_token))
    assert arch_cat.status_code == 200

    assert client.get(f"/api/v1/farms/{farm_id}/inventory-lots", headers=_headers(owner_token)).status_code == 200
    assert client.get(f"/api/v1/parcels/{parcel_id}/applications", headers=_headers(owner_token)).status_code == 200
    assert (
        client.get(
            f"/api/v1/parcels/{parcel_id}/applied-nutrients",
            headers=_headers(owner_token),
        ).status_code
        == 200
    )

    recreate = client.post(
        f"/api/v1/farms/{farm_id}/catalog",
        headers=_headers(owner_token),
        json={"name": "Urea 46", "category": "fertilizer", "unit": "kg", "n_pct": "46"},
    )
    assert recreate.status_code == 201


def test_asia_kolkata_timezone_multi_irrigation_summation_and_season_npk_scoping(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, owner_token = _create_user(
        session_factory, settings, email="ops-ist@example.org", display_name="IST Owner"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(owner_token),
        json={"name": "Rajkot IST Farm", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]
    parcel_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(owner_token),
        json={"name": "IST Block", "boundary": PARCEL_POLY},
    ).json()
    parcel_id = parcel_resp["id"]
    parcel_area_ha = Decimal(str(parcel_resp["area_ha"]))

    # Target IST day: 2026-06-11 (using UTC dates near today so water balance includes it)
    today_ist = datetime.now(UTC).date()
    ist_target_day = today_ist - timedelta(days=1)
    prev_utc_day = ist_target_day - timedelta(days=1)
    sowing_date = ist_target_day - timedelta(days=3)

    with session_factory() as db:
        preset = db.execute(select(CropPreset).where(CropPreset.slug == "winter_wheat")).scalar_one()
        parcel_obj = db.get(Parcel, uuid.UUID(parcel_id))
        farm_obj = db.get(Farm, uuid.UUID(farm_id))
        assert parcel_obj is not None and farm_obj is not None

        old_season = Season(
            parcel_id=parcel_obj.id,
            farm_id=farm_obj.id,
            season_year=today_ist.year - 1,
            crop_name="Winter Wheat",
            crop_preset_id=preset.id,
            sowing_date=sowing_date - timedelta(days=365),
            status=SeasonStatus.HARVESTED,
        )
        active_season = Season(
            parcel_id=parcel_obj.id,
            farm_id=farm_obj.id,
            season_year=today_ist.year,
            crop_name="Winter Wheat",
            crop_preset_id=preset.id,
            sowing_date=sowing_date,
            status=SeasonStatus.ACTIVE,
        )
        db.add_all([old_season, active_season])
        db.flush()

        for offset in range(4):
            d = sowing_date + timedelta(days=offset)
            db.add(
                WeatherRecord(
                    parcel_id=parcel_obj.id,
                    farm_id=farm_obj.id,
                    provider="open_meteo",
                    data_kind=WeatherDataKind.REANALYSIS,
                    granularity=WeatherGranularity.DAILY,
                    observed_at=datetime(d.year, d.month, d.day, 12, 0, tzinfo=UTC),
                    local_date=d,
                    timezone_name="Asia/Kolkata",
                    elevation_m=120.0,
                    temp_c=25.0,
                    tmin_c=18.0,
                    tmax_c=33.0,
                    rh_pct=50.0,
                    rh_min_pct=30.0,
                    rh_max_pct=70.0,
                    precip_mm=0.0,
                    wind_2m_ms=2.0,
                    solar_rad_mj_m2=21.0,
                    source_identifier="ist-seed",
                    retrieved_at=datetime.now(UTC),
                )
            )
        db.commit()
        old_season_id = str(old_season.id)
        active_season_id = str(active_season.id)

    # 10 mm at 19:30 UTC on prev_utc_day (= 01:00+1 IST = ist_target_day)
    # 15 mm at 06:00 UTC on ist_target_day (= 11:30 IST = ist_target_day)
    r1 = client.post(
        f"/api/v1/parcels/{parcel_id}/applications",
        headers=_headers(owner_token),
        json={
            "season_id": active_season_id,
            "operation_type": "irrigation",
            "applied_at": f"{prev_utc_day.isoformat()}T19:30:00Z",
            "quantity_total": "10.0",
            "unit": "mm",
        },
    )
    r2 = client.post(
        f"/api/v1/parcels/{parcel_id}/applications",
        headers=_headers(owner_token),
        json={
            "season_id": active_season_id,
            "operation_type": "irrigation",
            "applied_at": f"{ist_target_day.isoformat()}T06:00:00Z",
            "quantity_total": "15.0",
            "unit": "mm",
        },
    )
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["data"]["applied_local_date"] == ist_target_day.isoformat()
    assert r2.json()["data"]["applied_local_date"] == ist_target_day.isoformat()

    with session_factory() as db:
        wb_row = db.execute(
            select(WaterBalance).where(
                WaterBalance.parcel_id == uuid.UUID(parcel_id),
                WaterBalance.balance_date == ist_target_day,
            )
        ).scalar_one()
        assert wb_row.irrigation_mm == 25.0

    # Season scoping on /applied-nutrients: old season fertilizer MUST NOT bleed into active season
    urea_id = client.post(
        f"/api/v1/farms/{farm_id}/catalog",
        headers=_headers(owner_token),
        json={"name": "Urea IST", "category": "fertilizer", "unit": "kg", "n_pct": "46"},
    ).json()["id"]
    client.post(
        f"/api/v1/parcels/{parcel_id}/applications",
        headers=_headers(owner_token),
        json={
            "season_id": old_season_id,
            "operation_type": "fertilization",
            "input_item_id": urea_id,
            "applied_at": f"{(sowing_date - timedelta(days=360)).isoformat()}T08:00:00Z",
            "quantity_total": "200.0",
            "unit": "kg",
        },
    )
    client.post(
        f"/api/v1/parcels/{parcel_id}/applications",
        headers=_headers(owner_token),
        json={
            "season_id": active_season_id,
            "operation_type": "fertilization",
            "input_item_id": urea_id,
            "applied_at": f"{ist_target_day.isoformat()}T08:00:00Z",
            "quantity_total": "100.0",
            "unit": "kg",
        },
    )

    npk_default = client.get(
        f"/api/v1/parcels/{parcel_id}/applied-nutrients",
        headers=_headers(owner_token),
    )
    assert npk_default.status_code == 200
    d_default = npk_default.json()["data"]
    assert d_default["season_id"] == active_season_id
    assert d_default["fertilizer_application_count"] == 1
    assert Decimal(d_default["applied_n_kg_ha"]) == (
        Decimal("46.0000") / parcel_area_ha
    ).quantize(Decimal("0.0001"))
