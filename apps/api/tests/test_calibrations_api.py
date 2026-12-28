# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from geoalchemy2 import WKTElement
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.config import Settings
from loamgrid_core.models.auth import AuditEvent, User
from loamgrid_core.models.farms import FarmMembership, FarmRole, MembershipStatus
from loamgrid_core.models.infra import Job
from loamgrid_core.models.parcels import CropPreset, Season, SeasonStatus
from loamgrid_core.models.research import ParcelCalibration
from loamgrid_core.models.soil import SoilSample
from loamgrid_core.models.weather import (
    WaterBalance,
    WeatherDataKind,
    WeatherGranularity,
    WeatherRecord,
)
from loamgrid_core.security import create_access_token, hash_password

POLYGON_A = {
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
            password_hash=hash_password("CalApi2026!"),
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


def test_calibrations_api_recomputes_water_balance_reverts_bounds_and_bola(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context

    _admin_id, admin_token = _create_user(
        session_factory, settings, email="cal-admin@example.org", display_name="Admin"
    )
    agro_id, agro_token = _create_user(
        session_factory, settings, email="cal-agro@example.org", display_name="Agronomist"
    )
    researcher_id, researcher_token = _create_user(
        session_factory, settings, email="cal-res@example.org", display_name="Researcher"
    )
    _outsider_id, outsider_token = _create_user(
        session_factory, settings, email="cal-out@example.org", display_name="Outsider"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Calibration Farm", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]

    with session_factory() as db:
        db.add_all(
            [
                FarmMembership(
                    farm_id=uuid.UUID(farm_id),
                    user_id=agro_id,
                    role=FarmRole.AGRONOMIST,
                    status=MembershipStatus.ACTIVE,
                ),
                FarmMembership(
                    farm_id=uuid.UUID(farm_id),
                    user_id=researcher_id,
                    role=FarmRole.RESEARCHER,
                    status=MembershipStatus.ACTIVE,
                ),
            ]
        )
        db.commit()

    parcel_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "Cal Parcel", "boundary": POLYGON_A},
    ).json()["id"]

    today = datetime.now(UTC).date()
    sowing_date = today - timedelta(days=30)

    with session_factory() as db:
        preset = CropPreset(
            slug="cal_wheat",
            name="Winter Wheat",
            color_key="wheat",
            base_temp_c=4.0,
            upper_temp_c=30.0,
            kc_ini=0.40,
            kc_mid=1.15,
            kc_end=0.25,
            stage_days_json={"ini": 10, "dev": 10, "mid": 30, "late": 20},
            source_citation="FAO-56 Table 12",
            version="fao56-t12-v1.0.0",
            region="global",
        )
        db.add(preset)
        db.flush()

        season = Season(
            parcel_id=uuid.UUID(parcel_id),
            farm_id=uuid.UUID(farm_id),
            season_year=today.year,
            crop_name="Winter Wheat",
            crop_preset_id=preset.id,
            sowing_date=sowing_date,
            status=SeasonStatus.ACTIVE,
        )
        db.add(season)
        db.flush()

        sample = SoilSample(
            parcel_id=uuid.UUID(parcel_id),
            farm_id=uuid.UUID(farm_id),
            sample_code="LAB-CAL-01",
            location=WKTElement("POINT(70.805 22.305)", srid=4326),
            sampled_at=today - timedelta(days=5),
            depth_top_cm=0,
            depth_bottom_cm=30,
            within_parcel_boundary=True,
        )
        db.add(sample)

        for i in range(31):
            d = sowing_date + timedelta(days=i)
            db.add(
                WeatherRecord(
                    parcel_id=uuid.UUID(parcel_id),
                    farm_id=uuid.UUID(farm_id),
                    provider="open_meteo",
                    data_kind=WeatherDataKind.REANALYSIS,
                    granularity=WeatherGranularity.DAILY,
                    observed_at=datetime(d.year, d.month, d.day, 12, 0, tzinfo=UTC),
                    local_date=d,
                    timezone_name="Asia/Kolkata",
                    elevation_m=120.0,
                    temp_c=22.0,
                    tmin_c=14.0,
                    tmax_c=30.0,
                    rh_pct=40.0,
                    rh_min_pct=25.0,
                    rh_max_pct=55.0,
                    precip_mm=0.0,
                    wind_2m_ms=2.8,
                    solar_rad_mj_m2=22.0,
                    source_identifier="om-test",
                    retrieved_at=datetime.now(UTC),
                )
            )
        db.commit()
        season_id = str(season.id)
        sample_id = str(sample.id)

    # 1. Researcher can read (200) -> starts at default 100 mm
    res_get = client.get(
        f"/api/v1/parcels/{parcel_id}/calibrations",
        headers=_headers(researcher_token),
    )
    assert res_get.status_code == 200, res_get.text
    assert res_get.json()["data"]["effective"]["is_calibrated"] is False
    assert res_get.json()["data"]["effective"]["taw_mm"] == 100.0

    # 2. Researcher cannot create calibration (403 insufficient_scope)
    res_forbid = client.post(
        f"/api/v1/parcels/{parcel_id}/calibrations",
        headers=_headers(researcher_token),
        json={
            "calibration_source": "lab_calibrated",
            "taw_mm": 160.0,
            "rationale": "Should be forbidden for researcher role.",
        },
    )
    assert res_forbid.status_code == 403
    assert res_forbid.json()["error"]["code"] == "insufficient_scope"

    # 3. Physical bounds validation -> 422 on out-of-range taw_mm or kc_mid_override
    for bad_payload in (
        {"calibration_source": "lab_calibrated", "taw_mm": 5.0, "rationale": "Too low TAW"},
        {"calibration_source": "lab_calibrated", "taw_mm": 500.0, "rationale": "Too high TAW"},
        {"calibration_source": "field_trial", "kc_mid_override": 2.5, "rationale": "Too high Kc"},
        {"calibration_source": "agronomist_override", "rationale": "No numeric param provided"},
    ):
        bad_resp = client.post(
            f"/api/v1/parcels/{parcel_id}/calibrations",
            headers=_headers(agro_token),
            json=bad_payload,
        )
        assert bad_resp.status_code == 422, bad_resp.text

    # 4. Outsider cannot access calibrations (403)
    out_resp = client.get(
        f"/api/v1/parcels/{parcel_id}/calibrations",
        headers=_headers(outsider_token),
    )
    assert out_resp.status_code == 403

    # 5. Agronomist creates lab_calibrated override -> recomputes water_balances immediately
    create_resp = client.post(
        f"/api/v1/parcels/{parcel_id}/calibrations",
        headers=_headers(agro_token),
        json={
            "season_id": season_id,
            "calibration_source": "lab_calibrated",
            "taw_mm": 160.0,
            "root_depth_m": 1.4,
            "kc_mid_override": 1.25,
            "soil_sample_id": sample_id,
            "rationale": "Pressure-plate AWC 160 mm from LAB-CAL-01 core and local Kc_mid=1.25",
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    cal_id = create_resp.json()["data"]["id"]
    assert create_resp.json()["data"]["soil_sample_code"] == "LAB-CAL-01"

    with session_factory() as db:
        wb_rows = list(
            db.execute(
                select(WaterBalance)
                .where(WaterBalance.parcel_id == uuid.UUID(parcel_id))
                .order_by(WaterBalance.balance_date.asc())
            ).scalars()
        )
        assert len(wb_rows) >= 31
        mid_rows = [r for r in wb_rows if r.crop_stage == "mid_season"]
        assert mid_rows and all(r.kc == 1.25 for r in mid_rows)
        max_def = max(r.cumulative_deficit_mm or 0.0 for r in wb_rows)
        assert max_def > 100.0
        assert max_def <= 160.0
        assumptions_joined = " ".join(wb_rows[-1].assumptions_json or [])
        assert "lab_calibrated" in assumptions_joined
        assert cal_id in assumptions_joined

        audit_row = db.execute(
            select(AuditEvent).where(
                AuditEvent.action == "parcel_calibration.create",
                AuditEvent.resource_id == cal_id,
            )
        ).scalar_one_or_none()
        assert audit_row is not None

    # 6. Researcher gets 403 on DELETE /calibrations/{id}
    del_forbid = client.delete(
        f"/api/v1/calibrations/{cal_id}",
        headers=_headers(researcher_token),
    )
    assert del_forbid.status_code == 403

    # 7. Agronomist deletes calibration -> immediately reverts water_balances to default 100 mm
    del_resp = client.delete(
        f"/api/v1/calibrations/{cal_id}",
        headers=_headers(agro_token),
    )
    assert del_resp.status_code == 200, del_resp.text
    assert del_resp.json()["status"] == "archived"
    assert del_resp.json()["recomputed_water_balance_days"] >= 31

    with session_factory() as db:
        wb_reverted = list(
            db.execute(
                select(WaterBalance)
                .where(WaterBalance.parcel_id == uuid.UUID(parcel_id))
                .order_by(WaterBalance.balance_date.asc())
            ).scalars()
        )
        mid_reverted = [r for r in wb_reverted if r.crop_stage == "mid_season"]
        assert mid_reverted and all(r.kc == 1.15 for r in mid_reverted)
        assert max(r.cumulative_deficit_mm or 0.0 for r in wb_reverted) <= 100.0
        assumptions_rev = " ".join(wb_reverted[-1].assumptions_json or [])
        assert "default_uncalibrated" in assumptions_rev

    after_get = client.get(
        f"/api/v1/parcels/{parcel_id}/calibrations",
        headers=_headers(researcher_token),
    )
    assert after_get.status_code == 200
    assert after_get.json()["data"]["effective"]["is_calibrated"] is False
    assert after_get.json()["data"]["effective"]["taw_mm"] == 100.0


def test_calibrations_foreign_evidence_rejection_precedence_replace_and_advisory_job(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context

    _admin_id, admin_token = _create_user(
        session_factory, settings, email="cal2-admin@example.org", display_name="Admin2"
    )
    farm_a_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Cal Farm A", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]
    farm_b_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Cal Farm B", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]

    parcel_a_id = client.post(
        f"/api/v1/farms/{farm_a_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "Plot A", "boundary": POLYGON_A},
    ).json()["id"]
    parcel_b_id = client.post(
        f"/api/v1/farms/{farm_b_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "Plot B", "boundary": POLYGON_A},
    ).json()["id"]

    today = datetime.now(UTC).date()
    sowing_date = today - timedelta(days=20)
    with session_factory() as db:
        preset = db.execute(select(CropPreset).limit(1)).scalar_one()
        season_a = Season(
            parcel_id=uuid.UUID(parcel_a_id),
            farm_id=uuid.UUID(farm_a_id),
            season_year=today.year,
            crop_name="Winter Wheat",
            crop_preset_id=preset.id,
            sowing_date=sowing_date,
            status=SeasonStatus.ACTIVE,
        )
        season_b_foreign = Season(
            parcel_id=uuid.UUID(parcel_b_id),
            farm_id=uuid.UUID(farm_b_id),
            season_year=today.year,
            crop_name="Winter Wheat",
            crop_preset_id=preset.id,
            sowing_date=sowing_date,
            status=SeasonStatus.ACTIVE,
        )
        season_a_archived = Season(
            parcel_id=uuid.UUID(parcel_a_id),
            farm_id=uuid.UUID(farm_a_id),
            season_year=today.year - 1,
            crop_name="Old Wheat",
            crop_preset_id=preset.id,
            sowing_date=sowing_date - timedelta(days=365),
            status=SeasonStatus.ACTIVE,
            archived_at=datetime.now(UTC),
        )
        sample_b_foreign = SoilSample(
            parcel_id=uuid.UUID(parcel_b_id),
            farm_id=uuid.UUID(farm_b_id),
            sample_code="FOREIGN-SMP",
            location=WKTElement("POINT(70.805 22.305)", srid=4326),
            sampled_at=today,
            depth_top_cm=0,
            depth_bottom_cm=30,
            within_parcel_boundary=True,
        )
        sample_a_archived = SoilSample(
            parcel_id=uuid.UUID(parcel_a_id),
            farm_id=uuid.UUID(farm_a_id),
            sample_code="ARCHIVED-SMP",
            location=WKTElement("POINT(70.805 22.305)", srid=4326),
            sampled_at=today,
            depth_top_cm=0,
            depth_bottom_cm=30,
            within_parcel_boundary=True,
            archived_at=datetime.now(UTC),
        )
        db.add_all(
            [season_a, season_b_foreign, season_a_archived, sample_b_foreign, sample_a_archived]
        )
        db.commit()
        season_a_id = str(season_a.id)
        foreign_season_id = str(season_b_foreign.id)
        archived_season_id = str(season_a_archived.id)
        foreign_sample_id = str(sample_b_foreign.id)
        archived_sample_id = str(sample_a_archived.id)

    # Foreign or archived season_id and soil_sample_id rejected with 422 invalid_input
    for bad_ref in (
        {"season_id": foreign_season_id, "taw_mm": 140.0, "rationale": "Cross-parcel season"},
        {"season_id": archived_season_id, "taw_mm": 140.0, "rationale": "Archived season"},
        {"soil_sample_id": foreign_sample_id, "taw_mm": 140.0, "rationale": "Cross-parcel sample"},
        {"soil_sample_id": archived_sample_id, "taw_mm": 140.0, "rationale": "Archived sample"},
    ):
        resp = client.post(
            f"/api/v1/parcels/{parcel_a_id}/calibrations",
            headers=_headers(admin_token),
            json={"calibration_source": "lab_calibrated", **bad_ref},
        )
        assert resp.status_code == 422, resp.text
        assert resp.json()["error"]["code"] == "invalid_input"

    # 1. Create parcel-wide calibration (140 mm)
    pw_resp = client.post(
        f"/api/v1/parcels/{parcel_a_id}/calibrations",
        headers=_headers(admin_token),
        json={
            "season_id": None,
            "calibration_source": "agronomist_override",
            "taw_mm": 140.0,
            "rationale": "Parcel-wide baseline AWC 140 mm",
        },
    )
    assert pw_resp.status_code == 201, pw_resp.text
    pw_id = pw_resp.json()["data"]["id"]

    # Verify deduplicated advisories.evaluate_farm job was enqueued
    with session_factory() as db:
        adv_jobs = list(
            db.execute(
                select(Job).where(
                    Job.job_type == "advisories.evaluate_farm",
                    Job.dedupe_key == f"advisories:{farm_a_id}:eval",
                )
            )
            .scalars()
            .all()
        )
        assert len(adv_jobs) == 1

    # 2. Replace parcel-wide calibration cleanly without unique constraint 500
    pw_replace = client.post(
        f"/api/v1/parcels/{parcel_a_id}/calibrations",
        headers=_headers(admin_token),
        json={
            "season_id": None,
            "calibration_source": "agronomist_override",
            "taw_mm": 145.0,
            "rationale": "Refined parcel-wide AWC 145 mm",
        },
    )
    assert pw_replace.status_code == 201, pw_replace.text
    pw_active_id = pw_replace.json()["data"]["id"]
    with session_factory() as db:
        old_pw = db.get(ParcelCalibration, uuid.UUID(pw_id))
        assert old_pw is not None and old_pw.is_active is False

    # 3. Create season-scoped calibration (175 mm, kc_mid=1.25) -> takes precedence
    sc_resp = client.post(
        f"/api/v1/parcels/{parcel_a_id}/calibrations",
        headers=_headers(admin_token),
        json={
            "season_id": season_a_id,
            "calibration_source": "lab_calibrated",
            "taw_mm": 175.0,
            "kc_mid_override": 1.25,
            "rationale": "Season-scoped lab AWC 175 mm",
        },
    )
    assert sc_resp.status_code == 201, sc_resp.text
    sc_id = sc_resp.json()["data"]["id"]

    eff_season = client.get(
        f"/api/v1/parcels/{parcel_a_id}/calibrations",
        headers=_headers(admin_token),
    ).json()["data"]["effective"]
    assert eff_season["taw_mm"] == 175.0
    assert eff_season["kc_mid_override"] == 1.25

    # 4. Archive season-scoped -> immediate fallback to parcel-wide 145 mm (NOT 100 mm)
    del_sc = client.delete(f"/api/v1/calibrations/{sc_id}", headers=_headers(admin_token))
    assert del_sc.status_code == 200
    eff_fallback = client.get(
        f"/api/v1/parcels/{parcel_a_id}/calibrations",
        headers=_headers(admin_token),
    ).json()["data"]["effective"]
    assert eff_fallback["is_calibrated"] is True
    assert eff_fallback["calibration_id"] == pw_active_id
    assert eff_fallback["taw_mm"] == 145.0

    # 5. Archive parcel-wide -> immediate fallback to 100 mm default
    del_pw = client.delete(f"/api/v1/calibrations/{pw_active_id}", headers=_headers(admin_token))
    assert del_pw.status_code == 200
    eff_default = client.get(
        f"/api/v1/parcels/{parcel_a_id}/calibrations",
        headers=_headers(admin_token),
    ).json()["data"]["effective"]
    assert eff_default["is_calibrated"] is False
    assert eff_default["taw_mm"] == 100.0
