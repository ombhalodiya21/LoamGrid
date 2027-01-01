# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_api.services.analytics_service import get_multi_season_analytics
from loamgrid_core.analytics.rollups import recompute_season_rollups
from loamgrid_core.config import Settings
from loamgrid_core.models.analytics import RollupCalibrationStatus, SeasonRollup
from loamgrid_core.models.auth import AuditEvent, User
from loamgrid_core.models.farms import Farm, FarmMembership, FarmQuota, FarmRole, MembershipStatus
from loamgrid_core.models.operations import CostCategory, CostEntry, HarvestRecord
from loamgrid_core.models.parcels import Parcel, ParcelStatus, Season, SeasonStatus
from loamgrid_core.models.research import CalibrationSource, ParcelCalibration
from loamgrid_core.models.weather import WaterBalance, WaterBalanceStatus, WeatherDataKind
from loamgrid_core.security import create_access_token, hash_password


def _create_user(
    sf: sessionmaker[Session],
    settings: Settings,
    *,
    email: str,
    display_name: str,
) -> tuple[uuid.UUID, str]:
    now = datetime.now(UTC)
    with sf() as db:
        u = User(
            email=email.lower(),
            password_hash=hash_password("AnalyticsPass2026!"),
            display_name=display_name,
            is_active=True,
            email_verified_at=now,
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        tok, _ = create_access_token(user_id=u.id, email=u.email, settings=settings, now=now)
        return u.id, tok


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_multi_season_null_fallow_gap_stale_hooks_rotation_and_4_role_bola(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, sf, _email, settings = test_context

    admin_id, admin_tok = _create_user(
        sf, settings, email="an-admin@example.org", display_name="Admin"
    )
    farmer_id, farmer_tok = _create_user(
        sf, settings, email="an-farmer@example.org", display_name="Farmer"
    )
    agro_id, agro_tok = _create_user(
        sf, settings, email="an-agro@example.org", display_name="Agronomist"
    )
    res_id, res_tok = _create_user(
        sf, settings, email="an-res@example.org", display_name="Researcher"
    )
    _outsider_id, outsider_tok = _create_user(
        sf, settings, email="an-out@example.org", display_name="Outsider"
    )

    with sf() as db:
        farm = Farm(
            id=uuid.uuid4(),
            name="Multi-Season Farm",
            country_code="IN",
            timezone="Asia/Kolkata",
            owner_user_id=admin_id,
        )
        db.add(farm)
        db.flush()
        for uid, role in (
            (admin_id, FarmRole.ADMIN),
            (farmer_id, FarmRole.FARMER),
            (agro_id, FarmRole.AGRONOMIST),
            (res_id, FarmRole.RESEARCHER),
        ):
            db.add(
                FarmMembership(
                    farm_id=farm.id,
                    user_id=uid,
                    role=role,
                    status=MembershipStatus.ACTIVE,
                )
            )
        db.add(
            FarmQuota(
                farm_id=farm.id,
                max_parcels=25,
                max_parcel_area_ha=500.0,
                max_total_area_ha=2000.0,
                max_daily_stac_jobs=20,
                max_storage_mb=250,
            )
        )

        # Parcel A: 2024 Winter Wheat, 2025 fallow (missing year!), 2026 Winter Wheat
        parcel_a = Parcel(
            id=uuid.uuid4(),
            farm_id=farm.id,
            parcel_code="P-01",
            name="North Block",
            boundary="SRID=4326;POLYGON((70.8 22.3,70.81 22.3,70.81 22.31,70.8 22.31,70.8 22.3))",
            area_ha=2.0,
            perimeter_m=600.0,
            perimeter_crs_epsg=32642,
            centroid="SRID=4326;POINT(70.805 22.305)",
            status=ParcelStatus.ACTIVE,
        )
        # Parcel B: consecutive wheat streak 2024 -> 2025 -> soybean 2026 (no gap on parcel B for rotation test)
        parcel_b = Parcel(
            id=uuid.uuid4(),
            farm_id=farm.id,
            parcel_code="P-02",
            name="South Bench",
            boundary="SRID=4326;POLYGON((70.82 22.3,70.83 22.3,70.83 22.31,70.82 22.31,70.82 22.3))",
            area_ha=2.0,
            perimeter_m=600.0,
            perimeter_crs_epsg=32642,
            centroid="SRID=4326;POINT(70.825 22.305)",
            status=ParcelStatus.ACTIVE,
        )
        db.add_all([parcel_a, parcel_b])
        db.flush()

        s_a_2024 = Season(
            id=uuid.uuid4(),
            parcel_id=parcel_a.id,
            farm_id=farm.id,
            season_year=2024,
            crop_name="Soybean",
            sowing_date=date(2024, 1, 10),
            expected_harvest_date=date(2024, 4, 25),
            status=SeasonStatus.HARVESTED,
        )
        s_a_2026 = Season(
            id=uuid.uuid4(),
            parcel_id=parcel_a.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name="Winter Wheat",
            sowing_date=date(2026, 1, 10),
            expected_harvest_date=date(2026, 4, 25),
            status=SeasonStatus.ACTIVE,
        )
        s_b_2024 = Season(
            id=uuid.uuid4(),
            parcel_id=parcel_b.id,
            farm_id=farm.id,
            season_year=2024,
            crop_name="Wheat",
            status=SeasonStatus.HARVESTED,
        )
        s_b_2025 = Season(
            id=uuid.uuid4(),
            parcel_id=parcel_b.id,
            farm_id=farm.id,
            season_year=2025,
            crop_name="Wheat",
            status=SeasonStatus.HARVESTED,
        )
        s_b_2026 = Season(
            id=uuid.uuid4(),
            parcel_id=parcel_b.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name="Soybean",
            status=SeasonStatus.ACTIVE,
        )
        db.add_all([s_a_2024, s_a_2026, s_b_2024, s_b_2025, s_b_2026])
        db.flush()

        # Parcel A 2024: 4.0 t/ha in INR; 2026: USD cost + USD revenue
        db.add_all(
            [
                HarvestRecord(
                    id=uuid.uuid4(),
                    farm_id=farm.id,
                    parcel_id=parcel_a.id,
                    season_id=s_a_2024.id,
                    harvested_at=date(2024, 4, 20),
                    crop_name="Soybean",
                    harvested_area_ha=Decimal("2.0000"),
                    gross_quantity_kg=Decimal("8000.00"),
                    yield_t_ha=Decimal("4.0000"),
                    sale_price_per_kg=Decimal("20.0000"),
                    gross_revenue=Decimal("160000.00"),
                    currency_code="INR",
                ),
                CostEntry(
                    id=uuid.uuid4(),
                    farm_id=farm.id,
                    parcel_id=parcel_a.id,
                    season_id=s_a_2024.id,
                    category=CostCategory.SEED,
                    description="Seed 2024",
                    incurred_on=date(2024, 1, 12),
                    amount=Decimal("40000.00"),
                    currency_code="INR",
                ),
                CostEntry(
                    id=uuid.uuid4(),
                    farm_id=farm.id,
                    parcel_id=parcel_a.id,
                    season_id=s_a_2026.id,
                    category=CostCategory.SEED,
                    description="Seed 2026",
                    incurred_on=date(2026, 1, 12),
                    amount=Decimal("600.00"),
                    currency_code="USD",
                ),
                WaterBalance(
                    id=uuid.uuid4(),
                    parcel_id=parcel_a.id,
                    farm_id=farm.id,
                    season_id=s_a_2026.id,
                    balance_date=date(2026, 2, 15),
                    weather_data_kind=WeatherDataKind.REANALYSIS,
                    weather_provider="open_meteo",
                    et0_mm=4.0,
                    kc=1.0,
                    etc_mm=4.0,
                    precip_mm=200.0,
                    effective_precip_mm=150.0,
                    irrigation_mm=100.0,
                    status=WaterBalanceStatus.COMPUTED,
                    missing_inputs=[],
                    method_version="fao56-water-balance-v1.0",
                    assumptions_json=[],
                    computed_at=datetime.now(UTC),
                ),
            ]
        )
        db.commit()
        farm_id = farm.id
        parcel_a_id = parcel_a.id
        parcel_b_id = parcel_b.id
        s_a_2026_id = s_a_2026.id

    # 1. Parcel A multi-season timeline emits continuous 2024, 2025 (null gap!), 2026
    p_res = client.get(
        f"/api/v1/parcels/{parcel_a_id}/analytics/multi-season",
        headers=_auth(res_tok),
    )
    assert p_res.status_code == 200
    p_data = p_res.json()["data"]
    assert [pt["season_year"] for pt in p_data["yearly_farm_series"]] == [2024, 2025, 2026]
    pt_2024, pt_2025, pt_2026 = p_data["yearly_farm_series"]
    assert pt_2024["has_seasons"] is True
    assert pt_2024["weighted_yield_t_ha"] == "4.0000"
    assert pt_2024["calibration_marker"] == "default_uncalibrated"

    # Fallow/missing 2025 year MUST be strictly null (never 0.0!)
    assert pt_2025["has_seasons"] is False
    assert pt_2025["weighted_yield_t_ha"] is None
    assert pt_2025["weighted_wue_kg_m3"] is None
    assert pt_2025["mean_peak_ndvi"] is None
    assert pt_2025["calibration_marker"] == "none"

    # Currency isolation: 2024 INR vs 2026 USD
    assert set(p_data["available_currencies"]) == {"INR", "USD"}
    assert [c["currency_code"] for c in pt_2024["economics_by_currency"]] == ["INR"]
    assert [c["currency_code"] for c in pt_2026["economics_by_currency"]] == ["USD"]
    assert pt_2026["economics_by_currency"][0]["economics_status"] == "cost_only_missing_revenue"
    assert pt_2026["economics_by_currency"][0]["net_margin"] is None

    # 2. Live Stale-Flag Hook Test:
    # (a) Record new harvest on Parcel A 2026 -> season_rollups.is_stale MUST become True immediately!
    harv_res = client.post(
        f"/api/v1/parcels/{parcel_a_id}/harvests",
        headers=_auth(farmer_tok),
        json={
            "season_id": str(s_a_2026_id),
            "harvested_at": "2026-04-20",
            "crop_name": "Winter Wheat",
            "harvested_area_ha": "2.0000",
            "gross_quantity_kg": "10000.00",
            "sale_price_per_kg": "0.3000",
            "currency_code": "USD",
        },
    )
    assert harv_res.status_code == 201
    with sf() as db:
        r26 = db.execute(
            select(SeasonRollup).where(SeasonRollup.season_id == s_a_2026_id)
        ).scalar_one()
        assert r26.is_stale is True

    # Next read auto-recomputes cleanly and clears is_stale!
    recomputed = client.get(
        f"/api/v1/farms/{farm_id}/analytics/multi-season",
        headers=_auth(res_tok),
        params={"parcel_id": str(parcel_a_id)},
    )
    assert recomputed.status_code == 200
    r26_item = next(
        item
        for item in recomputed.json()["data"]["parcel_rollups"]
        if item["season_year"] == 2026
    )
    assert r26_item["is_stale"] is False
    assert r26_item["yield_t_ha"] == "5.0000"
    # 10,000 kg / ((150 + 100) * 10 * 2.0) = 10,000 / 5,000 = 2.0000 kg/m3
    assert r26_item["water_use_efficiency_kg_m3"] == "2.0000"
    assert r26_item["economics_by_currency"][0]["net_margin"] == "2400.00"

    # (b) Create a ParcelCalibration on Parcel A 2026 -> marks stale immediately -> next read marks calibrated!
    cal_res = client.post(
        f"/api/v1/parcels/{parcel_a_id}/calibrations",
        headers=_auth(agro_tok),
        json={
            "season_id": str(s_a_2026_id),
            "calibration_source": "lab_calibrated",
            "taw_mm": 170.0,
            "rationale": "Measured laboratory field capacity",
        },
    )
    assert cal_res.status_code == 201
    with sf() as db:
        r26_cal = db.execute(
            select(SeasonRollup).where(SeasonRollup.season_id == s_a_2026_id)
        ).scalar_one()
        assert r26_cal.is_stale is True

    cal_read = client.get(
        f"/api/v1/parcels/{parcel_a_id}/analytics/multi-season",
        headers=_auth(res_tok),
    ).json()["data"]
    pts_by_y = {pt["season_year"]: pt for pt in cal_read["yearly_farm_series"]}
    assert pts_by_y[2024]["calibration_marker"] == "default_uncalibrated"
    assert pts_by_y[2026]["calibration_marker"] == "calibrated"
    assert pts_by_y[2026]["calibrated_parcel_count"] == 1

    # 3. Crop Rotation Matrix endpoint
    rot_res = client.get(f"/api/v1/farms/{farm_id}/analytics/rotation", headers=_auth(res_tok))
    assert rot_res.status_code == 200
    rot_data = rot_res.json()["data"]
    assert rot_data["years"] == [2024, 2025, 2026]
    assert rot_data["parcels_with_streak_count"] == 1
    row_b = next(p for p in rot_data["parcels"] if p["parcel_id"] == str(parcel_b_id))
    assert row_b["consecutive_same_crop_count"] == 2
    assert row_b["streaks"][0]["crop_name"] == "Wheat"

    # 4. 4-Role BOLA Matrix + Methodology check
    # Researcher can read analytics and export season_rollups, but CANNOT trigger /analytics/refresh (403)
    exp_res = client.post(
        "/api/v1/exports",
        headers=_auth(res_tok),
        json={
            "farm_id": str(farm_id),
            "format": "csv",
            "domains": ["season_rollups"],
        },
    )
    assert exp_res.status_code in (201, 202)

    assert (
        client.post(f"/api/v1/farms/{farm_id}/analytics/refresh", headers=_auth(res_tok)).status_code
        == 403
    )
    for tok in (agro_tok, farmer_tok, admin_tok):
        ok_ref = client.post(f"/api/v1/farms/{farm_id}/analytics/refresh", headers=_auth(tok))
        assert ok_ref.status_code == 200
        assert ok_ref.json()["seasons_computed"] == 5

    # Non-member receives 403 everywhere
    assert (
        client.get(
            f"/api/v1/farms/{farm_id}/analytics/multi-season", headers=_auth(outsider_tok)
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/parcels/{parcel_a_id}/analytics/multi-season", headers=_auth(outsider_tok)
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/farms/{farm_id}/analytics/rotation", headers=_auth(outsider_tok)
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/farms/{farm_id}/analytics/refresh", headers=_auth(outsider_tok)
        ).status_code
        == 403
    )

    # Audit event logged
    with sf() as db:
        audit = db.execute(
            select(AuditEvent).where(
                AuditEvent.farm_id == farm_id,
                AuditEvent.action == "season_rollups.refresh",
            )
        ).scalars().all()
        assert len(audit) == 3

    # Methodology includes multi-season-analytics-v1.0
    meth = client.get("/api/v1/methodology")
    assert meth.status_code == 200
    assert any(
        f["method_version"] == "multi-season-analytics-v1.0"
        for f in meth.json()["formulas"]
    )


def test_stale_hooks_scouting_cost_edit_and_archive_pruning(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, sf, _email, settings = test_context
    admin_id, admin_tok = _create_user(
        sf, settings, email="stale-admin@example.org", display_name="Stale Admin"
    )
    with sf() as db:
        farm = Farm(
            id=uuid.uuid4(),
            name="Stale Hook Farm",
            country_code="IN",
            timezone="Asia/Kolkata",
            owner_user_id=admin_id,
        )
        db.add(farm)
        db.flush()
        db.add(
            FarmMembership(
                farm_id=farm.id,
                user_id=admin_id,
                role=FarmRole.ADMIN,
                status=MembershipStatus.ACTIVE,
            )
        )
        db.add(
            FarmQuota(
                farm_id=farm.id,
                max_parcels=25,
                max_parcel_area_ha=500.0,
                max_total_area_ha=2000.0,
                max_daily_stac_jobs=20,
                max_storage_mb=250,
            )
        )
        parcel = Parcel(
            id=uuid.uuid4(),
            farm_id=farm.id,
            parcel_code="P-01",
            name="Hook Block",
            boundary="SRID=4326;POLYGON((70.8 22.3,70.81 22.3,70.81 22.31,70.8 22.31,70.8 22.3))",
            area_ha=2.0,
            perimeter_m=600.0,
            perimeter_crs_epsg=32642,
            centroid="SRID=4326;POINT(70.805 22.305)",
            status=ParcelStatus.ACTIVE,
        )
        db.add(parcel)
        db.flush()
        s2026 = Season(
            id=uuid.uuid4(),
            parcel_id=parcel.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name="Winter Wheat",
            sowing_date=date(2026, 1, 10),
            expected_harvest_date=date(2026, 4, 25),
            status=SeasonStatus.ACTIVE,
        )
        db.add(s2026)
        db.commit()
        farm_id = farm.id
        parcel_id = parcel.id
        season_id = s2026.id

    # Materialize initial rollup
    init_res = client.get(
        f"/api/v1/farms/{farm_id}/analytics/multi-season", headers=_auth(admin_tok)
    )
    assert init_res.status_code == 200
    assert init_res.json()["data"]["parcel_rollups"][0]["scouting_event_count"] == 0

    # 1. Log a scouting field_event -> marks rollup stale -> next read increments count to 1
    ev_res = client.post(
        f"/api/v1/parcels/{parcel_id}/field-events",
        headers=_auth(admin_tok),
        json={
            "client_event_id": str(uuid.uuid4()),
            "season_id": str(season_id),
            "category": "scouting",
            "severity": "low",
            "title": "Stand count check",
            "longitude": 70.805,
            "latitude": 22.305,
            "observed_at": "2026-02-15T06:00:00Z",
        },
    )
    assert ev_res.status_code == 201
    with sf() as db:
        row = db.execute(
            select(SeasonRollup).where(SeasonRollup.season_id == season_id)
        ).scalar_one()
        assert row.is_stale is True

    after_scout = client.get(
        f"/api/v1/farms/{farm_id}/analytics/multi-season", headers=_auth(admin_tok)
    ).json()["data"]["parcel_rollups"][0]
    assert after_scout["is_stale"] is False
    assert after_scout["scouting_event_count"] == 1

    # 2. Create and PATCH a cost entry -> marks stale -> next read reflects updated amount
    cost_res = client.post(
        f"/api/v1/farms/{farm_id}/costs",
        headers=_auth(admin_tok),
        json={
            "parcel_id": str(parcel_id),
            "season_id": str(season_id),
            "category": "seed",
            "description": "Initial seed",
            "incurred_on": "2026-01-12",
            "amount": "1000.00",
            "currency_code": "INR",
        },
    )
    assert cost_res.status_code == 201
    cost_id = cost_res.json()["id"]
    assert (
        client.get(
            f"/api/v1/farms/{farm_id}/analytics/multi-season", headers=_auth(admin_tok)
        ).json()["data"]["parcel_rollups"][0]["economics_by_currency"][0]["direct_cost"]
        == "1000.00"
    )

    patch_res = client.patch(
        f"/api/v1/costs/{cost_id}",
        headers=_auth(admin_tok),
        json={"amount": "1750.00"},
    )
    assert patch_res.status_code == 200
    with sf() as db:
        row = db.execute(
            select(SeasonRollup).where(SeasonRollup.season_id == season_id)
        ).scalar_one()
        assert row.is_stale is True

    after_patch = client.get(
        f"/api/v1/farms/{farm_id}/analytics/multi-season", headers=_auth(admin_tok)
    ).json()["data"]["parcel_rollups"][0]
    assert after_patch["economics_by_currency"][0]["direct_cost"] == "1750.00"

    # 3. Archive season -> immediately deletes orphaned SeasonRollup row
    del_season = client.delete(f"/api/v1/seasons/{season_id}", headers=_auth(admin_tok))
    assert del_season.status_code == 200
    with sf() as db:
        remaining = db.execute(
            select(SeasonRollup).where(SeasonRollup.season_id == season_id)
        ).scalars().all()
        assert remaining == []


def test_truthful_historical_calibration_non_back_projection(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, sf, _email, settings = test_context
    admin_id, admin_tok = _create_user(
        sf, settings, email="cal-hist@example.org", display_name="Hist Cal"
    )
    now_utc = datetime.now(UTC)

    with sf() as db:
        farm = Farm(
            id=uuid.uuid4(),
            name="Historical Calibration Farm",
            country_code="IN",
            timezone="Asia/Kolkata",
            owner_user_id=admin_id,
        )
        db.add(farm)
        db.flush()
        db.add(
            FarmMembership(
                farm_id=farm.id,
                user_id=admin_id,
                role=FarmRole.ADMIN,
                status=MembershipStatus.ACTIVE,
            )
        )
        parcel = Parcel(
            id=uuid.uuid4(),
            farm_id=farm.id,
            parcel_code="P-01",
            name="Benchmark Block",
            boundary="SRID=4326;POLYGON((70.8 22.3,70.81 22.3,70.81 22.31,70.8 22.31,70.8 22.3))",
            area_ha=2.0,
            perimeter_m=600.0,
            perimeter_crs_epsg=32642,
            centroid="SRID=4326;POINT(70.805 22.305)",
            status=ParcelStatus.ACTIVE,
        )
        db.add(parcel)
        db.flush()
        s2024 = Season(
            id=uuid.uuid4(),
            parcel_id=parcel.id,
            farm_id=farm.id,
            season_year=2024,
            crop_name="Winter Wheat",
            sowing_date=date(2024, 1, 10),
            expected_harvest_date=date(2024, 4, 25),
            status=SeasonStatus.HARVESTED,
        )
        s2026 = Season(
            id=uuid.uuid4(),
            parcel_id=parcel.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name="Winter Wheat",
            sowing_date=date(2026, 1, 10),
            expected_harvest_date=date(2026, 4, 25),
            status=SeasonStatus.ACTIVE,
        )
        db.add_all([s2024, s2026])
        db.flush()

        # 2024 computed water_balance ran uncalibrated at 100.0 mm
        db.add(
            WaterBalance(
                id=uuid.uuid4(),
                parcel_id=parcel.id,
                farm_id=farm.id,
                season_id=s2024.id,
                balance_date=date(2024, 2, 15),
                weather_data_kind=WeatherDataKind.REANALYSIS,
                weather_provider="open_meteo",
                et0_mm=4.0,
                kc=1.0,
                etc_mm=4.0,
                precip_mm=200.0,
                effective_precip_mm=160.0,
                irrigation_mm=80.0,
                status=WaterBalanceStatus.COMPUTED,
                missing_inputs=[],
                method_version="fao56-water-balance-v1.0",
                assumptions_json=[
                    (
                        "Uncalibrated default root-zone TAW = 100 mm "
                        "(source: default_uncalibrated); calibrate with soil lab/sensor data "
                        "in Phases 9/15."
                    )
                ],
                computed_at=now_utc,
            )
        )

        # Later in 2026, user creates a parcel-wide calibration (season_id IS NULL, 165 mm) + 2026 WB
        cal_2026 = ParcelCalibration(
            id=uuid.uuid4(),
            farm_id=farm.id,
            parcel_id=parcel.id,
            season_id=None,
            calibration_source=CalibrationSource.LAB_CALIBRATED,
            taw_mm=165.0,
            rationale="2026 pressure-plate lab assay",
            is_active=True,
        )
        db.add(cal_2026)
        db.flush()
        db.add(
            WaterBalance(
                id=uuid.uuid4(),
                parcel_id=parcel.id,
                farm_id=farm.id,
                season_id=s2026.id,
                balance_date=date(2026, 2, 15),
                weather_data_kind=WeatherDataKind.REANALYSIS,
                weather_provider="open_meteo",
                et0_mm=4.0,
                kc=1.0,
                etc_mm=4.0,
                precip_mm=220.0,
                effective_precip_mm=176.0,
                irrigation_mm=90.0,
                status=WaterBalanceStatus.COMPUTED,
                missing_inputs=[],
                method_version="fao56-water-balance-v1.0",
                assumptions_json=[
                    f"Calibrated TAW = 165 mm (lab_calibrated, calibration_id={cal_2026.id})."
                ],
                computed_at=now_utc,
            )
        )
        db.commit()
        farm_id = farm.id

    res = client.get(
        f"/api/v1/farms/{farm_id}/analytics/multi-season",
        headers=_auth(admin_tok),
    )
    assert res.status_code == 200
    rollups_by_year = {
        r["season_year"]: r for r in res.json()["data"]["parcel_rollups"]
    }
    assert rollups_by_year[2024]["calibration_status"] == RollupCalibrationStatus.DEFAULT_UNCALIBRATED.value
    assert rollups_by_year[2024]["taw_mm_used"] == 100.0
    assert rollups_by_year[2026]["calibration_status"] == RollupCalibrationStatus.CALIBRATED.value
    assert rollups_by_year[2026]["taw_mm_used"] == 165.0


def test_double_crop_same_year_zero_cost_double_counting_and_rotation(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, sf, _email, settings = test_context
    admin_id, admin_tok = _create_user(
        sf, settings, email="double-crop@example.org", display_name="Double Crop"
    )
    with sf() as db:
        farm = Farm(
            id=uuid.uuid4(),
            name="Double Crop Farm",
            country_code="IN",
            timezone="Asia/Kolkata",
            owner_user_id=admin_id,
        )
        db.add(farm)
        db.flush()
        db.add(
            FarmMembership(
                farm_id=farm.id,
                user_id=admin_id,
                role=FarmRole.ADMIN,
                status=MembershipStatus.ACTIVE,
            )
        )
        parcel = Parcel(
            id=uuid.uuid4(),
            farm_id=farm.id,
            parcel_code="P-01",
            name="Irrigated Plot",
            boundary="SRID=4326;POLYGON((70.8 22.3,70.81 22.3,70.81 22.31,70.8 22.31,70.8 22.3))",
            area_ha=2.0,
            perimeter_m=600.0,
            perimeter_crs_epsg=32642,
            centroid="SRID=4326;POINT(70.805 22.305)",
            status=ParcelStatus.ACTIVE,
        )
        db.add(parcel)
        db.flush()

        # Two seasons inside 2026: Kharif Cotton (open expected_harvest_date) + Rabi Wheat
        kharif = Season(
            id=uuid.uuid4(),
            parcel_id=parcel.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name="Cotton",
            sowing_date=date(2026, 6, 15),
            expected_harvest_date=None,
            status=SeasonStatus.HARVESTED,
        )
        rabi = Season(
            id=uuid.uuid4(),
            parcel_id=parcel.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name="Winter Wheat",
            sowing_date=date(2026, 11, 5),
            expected_harvest_date=date(2027, 3, 20),
            status=SeasonStatus.ACTIVE,
        )
        db.add_all([kharif, rabi])
        db.flush()

        # Unlinked cost (season_id=None) during Kharif + unlinked cost during Rabi
        db.add_all(
            [
                CostEntry(
                    id=uuid.uuid4(),
                    farm_id=farm.id,
                    parcel_id=parcel.id,
                    season_id=None,
                    category=CostCategory.SEED,
                    description="Unlinked Kharif seed",
                    incurred_on=date(2026, 7, 10),
                    amount=Decimal("800.00"),
                    currency_code="INR",
                ),
                CostEntry(
                    id=uuid.uuid4(),
                    farm_id=farm.id,
                    parcel_id=parcel.id,
                    season_id=None,
                    category=CostCategory.SEED,
                    description="Unlinked Rabi seed",
                    incurred_on=date(2026, 11, 12),
                    amount=Decimal("1500.00"),
                    currency_code="INR",
                ),
            ]
        )
        db.commit()
        farm_id = farm.id
        kharif_id = kharif.id
        rabi_id = rabi.id

    ms_res = client.get(
        f"/api/v1/farms/{farm_id}/analytics/multi-season",
        headers=_auth(admin_tok),
    )
    assert ms_res.status_code == 200
    data = ms_res.json()["data"]
    by_sid = {r["season_id"]: r for r in data["parcel_rollups"]}
    assert by_sid[str(kharif_id)]["economics_by_currency"][0]["direct_cost"] == "800.00"
    assert by_sid[str(rabi_id)]["economics_by_currency"][0]["direct_cost"] == "1500.00"
    # Yearly total must be exact sum 2300.00 (zero double-counting!) and parcel_count == 1
    yr_2026 = data["yearly_farm_series"][0]
    assert yr_2026["season_count"] == 2
    assert yr_2026["parcel_count"] == 1
    assert yr_2026["economics_by_currency"][0]["direct_cost"] == "2300.00"

    # Rotation preserves BOTH seasons inside the same 2026 column
    rot_res = client.get(f"/api/v1/farms/{farm_id}/analytics/rotation", headers=_auth(admin_tok))
    assert rot_res.status_code == 200
    p_seasons = rot_res.json()["data"]["parcels"][0]["seasons"]
    assert len(p_seasons) == 2
    assert [s["crop_name"] for s in p_seasons] == ["Cotton", "Winter Wheat"]


def test_constant_query_count_scaling_and_concurrent_upserts(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    _client, sf, _email, settings = test_context
    admin_id, _admin_tok = _create_user(
        sf, settings, email="scale-admin@example.org", display_name="Scale Admin"
    )

    def _seed_farm(n_parcels: int, years: list[int]) -> uuid.UUID:
        with sf() as db:
            farm = Farm(
                id=uuid.uuid4(),
                name=f"Scale {n_parcels}x{len(years)}",
                country_code="IN",
                timezone="Asia/Kolkata",
                owner_user_id=admin_id,
            )
            db.add(farm)
            db.flush()
            for pi in range(n_parcels):
                p = Parcel(
                    id=uuid.uuid4(),
                    farm_id=farm.id,
                    parcel_code=f"P-{pi + 1:02d}",
                    name=f"Parcel {pi + 1}",
                    boundary="SRID=4326;POLYGON((70.8 22.3,70.81 22.3,70.81 22.31,70.8 22.31,70.8 22.3))",
                    area_ha=2.0,
                    perimeter_m=600.0,
                    perimeter_crs_epsg=32642,
                    centroid="SRID=4326;POINT(70.805 22.305)",
                    status=ParcelStatus.ACTIVE,
                )
                db.add(p)
                db.flush()
                for yr in years:
                    s = Season(
                        id=uuid.uuid4(),
                        parcel_id=p.id,
                        farm_id=farm.id,
                        season_year=yr,
                        crop_name="Winter Wheat",
                        sowing_date=date(yr, 1, 10),
                        expected_harvest_date=date(yr, 4, 20),
                        status=SeasonStatus.HARVESTED,
                    )
                    db.add(s)
                    db.flush()
                    db.add(
                        HarvestRecord(
                            id=uuid.uuid4(),
                            farm_id=farm.id,
                            parcel_id=p.id,
                            season_id=s.id,
                            harvested_at=date(yr, 4, 15),
                            crop_name="Winter Wheat",
                            harvested_area_ha=Decimal("2.0000"),
                            gross_quantity_kg=Decimal("8000.00"),
                            yield_t_ha=Decimal("4.0000"),
                            currency_code="INR",
                        )
                    )
            db.commit()
            return farm.id

    farm_1x2 = _seed_farm(1, [2025, 2026])
    farm_4x3 = _seed_farm(4, [2024, 2025, 2026])

    def _measure_recompute_and_read(fid: uuid.UUID) -> int:
        with sf() as db:
            farm_obj = db.get(Farm, fid)
            assert farm_obj is not None
            engine = db.get_bind()
            count = 0

            def _before_cursor(*_args: object) -> None:
                nonlocal count
                count += 1

            event.listen(engine, "before_cursor_execute", _before_cursor)
            try:
                recompute_season_rollups(db, fid, farm_timezone=farm_obj.timezone)
                db.commit()
                res = get_multi_season_analytics(
                    db, farm=farm_obj, auto_compute_missing=False
                )
                assert len(res.data.parcel_rollups) > 0
            finally:
                event.remove(engine, "before_cursor_execute", _before_cursor)
            return count

    q_1x2 = _measure_recompute_and_read(farm_1x2)
    q_4x3 = _measure_recompute_and_read(farm_4x3)
    assert q_1x2 <= 16
    assert q_4x3 <= 16
    assert q_4x3 == q_1x2

    # Repeated/overlapping upsert on farm_4x3 clears safely with zero UniqueViolation
    with sf() as db:
        res2 = recompute_season_rollups(db, farm_4x3, stale_only=False)
        db.commit()
        assert res2.seasons_computed == 12
