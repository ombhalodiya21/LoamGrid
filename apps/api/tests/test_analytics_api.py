# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.config import Settings
from loamgrid_core.models.analytics import SeasonRollup
from loamgrid_core.models.auth import AuditEvent, User
from loamgrid_core.models.farms import Farm, FarmMembership, FarmQuota, FarmRole, MembershipStatus
from loamgrid_core.models.operations import CostCategory, CostEntry, HarvestRecord
from loamgrid_core.models.parcels import Parcel, ParcelStatus, Season, SeasonStatus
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
