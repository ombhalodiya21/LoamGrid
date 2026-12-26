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

    urea_lot = client.post(
        f"/api/v1/farms/{farm_id}/inventory-lots",
        headers=_headers(owner_token),
        json={
            "input_item_id": urea_id,
            "batch_code": "UREA-2026-A",
            "quantity_initial": "100.0000",
            "unit_cost": "1.25",
            "currency_code": "USD",
            "purchased_at": "2026-06-01",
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
            "applied_at": "2026-06-10T08:00:00Z",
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
            "applied_at": "2026-06-11T08:00:00Z",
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
            "applied_at": "2026-06-12T08:00:00Z",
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
    npk_data = npk_resp.json()["data"]
    # Urea: 40 * 0.46 / 2 = 9.2000 kg/ha N; DAP: 50 * 0.18 / 2 = 4.5000 kg/ha N -> 13.7000 kg/ha N
    # DAP P2O5: 50 * 0.46 / 2 = 11.5000 kg/ha P2O5
    assert Decimal(npk_data["applied_n_kg_ha"]) == Decimal("13.7000")
    assert Decimal(npk_data["applied_p2o5_kg_ha"]) == Decimal("11.5000")
    assert npk_data["fertilizer_application_count"] == 2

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

    # Applied nutrients now reflects only the DAP application
    npk_after_archive = client.get(
        f"/api/v1/parcels/{parcel_id}/applied-nutrients",
        headers=_headers(owner_token),
    ).json()["data"]
    assert Decimal(npk_after_archive["applied_n_kg_ha"]) == Decimal("4.5000")
    assert Decimal(npk_after_archive["applied_p2o5_kg_ha"]) == Decimal("11.5000")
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
