# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from unittest.mock import MagicMock

import httpx
import pytest
from geoalchemy2 import Geometry
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause

from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.agromet.fao56 import (
    CropPresetParams,
    DailyWeatherInput,
    compute_water_balance_series,
)
from loamgrid_core.config import Settings
from loamgrid_core.models.advisories import Advisory, FieldTask
from loamgrid_core.models.analytics import SeasonRollup
from loamgrid_core.models.auth import AuditEvent, AuthSession, EmailToken, User
from loamgrid_core.models.farms import Farm, FarmMembership, FarmQuota
from loamgrid_core.models.infra import (
    Job,
    JobStatus,
    ProviderCache,
    ProviderCircuit,
    ProviderRateWindow,
)
from loamgrid_core.models.operations import ApplicationLog, InputCatalogItem, InventoryLot
from loamgrid_core.models.parcels import CropPreset, Parcel, ParcelStatus, Season, SeasonStatus
from loamgrid_core.models.research import CalibrationSource, ParcelCalibration
from loamgrid_core.models.satellite import IndexSummary, SatelliteScene
from loamgrid_core.models.soil import SoilSample
from loamgrid_core.models.telemetry import Device, SensorReading
from loamgrid_core.models.weather import WaterBalance, WeatherRecord
from loamgrid_core.operations.calibration_bridge import load_active_parcel_calibration
from loamgrid_core.security import hash_password
from loamgrid_worker.handlers.advisories_eval import handle_advisories_evaluate_farm
from loamgrid_worker.handlers.weather_sync import handle_enrichment_weather_sync
from loamgrid_worker.runner import JobRunner, WorkerContext


@compiles(CITEXT, "sqlite")
def _compile_citext_sqlite(_type: object, _compiler: object, **_kw: object) -> str:
    return "TEXT COLLATE NOCASE"


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_type: object, _compiler: object, **_kw: object) -> str:
    return "JSON"


@compiles(UUID, "sqlite")
def _compile_uuid_sqlite(_type: object, _compiler: object, **_kw: object) -> str:
    return "CHAR(36)"


@compiles(Geometry, "sqlite")
def _compile_geometry_sqlite(_type: object, _compiler: object, **_kw: object) -> str:
    return "TEXT"


@compiles(TextClause, "sqlite")
def _compile_textclause_sqlite(
    element: TextClause,
    compiler: object,
    **kw: object,
) -> str:
    if element.text == "'{}'::jsonb":
        return "'{}'"
    if element.text == "'[]'::jsonb":
        return "'[]'"
    return str(compiler.visit_textclause(element, **kw))  # type: ignore[attr-defined]


@pytest.fixture()
def cal_worker_db() -> Generator[tuple[sessionmaker[Session], Settings], None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _register_sqlite_funcs(dbapi_conn: object, _record: object) -> None:
        dbapi_conn.create_function("gen_random_uuid", 0, lambda: uuid.uuid4().hex)  # type: ignore[attr-defined]
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "now", 0, lambda: datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S.%f")
        )
        dbapi_conn.create_function("RecoverGeometryColumn", 5, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("DiscardGeometryColumn", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("CreateSpatialIndex", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("DisableSpatialIndex", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("GeomFromEWKT", 1, lambda val: val)  # type: ignore[attr-defined]
        dbapi_conn.create_function("AsEWKB", 1, lambda val: val)  # type: ignore[attr-defined]
        dbapi_conn.create_function("ST_GeomFromEWKT", 1, lambda val: val)  # type: ignore[attr-defined]
        dbapi_conn.create_function("ST_AsText", 1, lambda val: val)  # type: ignore[attr-defined]

    for table in (
        User.__table__,
        AuthSession.__table__,
        EmailToken.__table__,
        Farm.__table__,
        FarmMembership.__table__,
        FarmQuota.__table__,
        AuditEvent.__table__,
        Job.__table__,
        ProviderCache.__table__,
        ProviderCircuit.__table__,
        ProviderRateWindow.__table__,
        CropPreset.__table__,
        Parcel.__table__,
        Season.__table__,
        SoilSample.__table__,
        ParcelCalibration.__table__,
        WeatherRecord.__table__,
        WaterBalance.__table__,
        InputCatalogItem.__table__,
        InventoryLot.__table__,
        ApplicationLog.__table__,
        SatelliteScene.__table__,
        IndexSummary.__table__,
        Device.__table__,
        SensorReading.__table__,
        Advisory.__table__,
        FieldTask.__table__,
        SeasonRollup.__table__,
    ):
        table.create(engine)

    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_ENV="local",
        DATABASE_URL="postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
        S3_INTERNAL_ENDPOINT_URL="http://localhost:8333",
        S3_PUBLIC_ENDPOINT_URL="http://localhost:8333",
        S3_ACCESS_KEY_ID="loamgrid_local_key",
        S3_SECRET_ACCESS_KEY="loamgrid_local_secret",
    )
    yield session_factory, settings
    engine.dispose()


def test_fao56_kc_overrides_and_taw_provenance_notes() -> None:
    sowing = date(2026, 11, 1)
    preset = CropPresetParams(
        slug="winter_wheat",
        name="Winter Wheat",
        base_temp_c=4.0,
        upper_temp_c=30.0,
        kc_ini=0.40,
        kc_mid=1.15,
        kc_end=0.25,
        stage_days_json={"ini": 2, "dev": 2, "mid": 5, "late": 5},
    )
    weather = [
        DailyWeatherInput(
            local_date=sowing + timedelta(days=i),
            tmin_c=10.0,
            tmax_c=26.0,
            rh_mean_pct=50.0,
            rh_min_pct=35.0,
            rh_max_pct=70.0,
            wind_2m_ms=2.0,
            solar_rad_mj_m2=18.0,
            precip_mm=0.0,
            latitude_deg=22.3,
            elevation_m=120.0,
        )
        for i in range(6)
    ]

    cal_id = str(uuid.uuid4())
    wb_res = compute_water_balance_series(
        weather,
        sowing,
        preset,
        taw_mm=160.0,
        taw_source="lab_calibrated",
        kc_overrides={"kc_mid": 1.25},
        calibration_id=cal_id,
    )
    assert wb_res.status == "computed"
    # Day index 4 (day 5) is mid-season -> uses overridden kc_mid=1.25
    assert wb_res.rows[4].crop_stage == "mid_season"
    assert wb_res.rows[4].kc == 1.25
    assert any("160 mm" in a and "lab_calibrated" in a and cal_id in a for a in wb_res.assumptions)
    assert any("kc_mid=1.25" in a for a in wb_res.assumptions)


def test_worker_weather_sync_preserves_active_parcel_calibration(
    cal_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = cal_worker_db
    today = datetime.now(UTC).date()
    sowing_date = today - timedelta(days=45)

    with session_factory() as db:
        user = User(
            email="cal-worker@example.org",
            password_hash=hash_password("CalWorker2026!"),
            display_name="Cal Worker",
            is_active=True,
            email_verified_at=datetime.now(UTC),
        )
        db.add(user)
        db.flush()

        farm = Farm(
            name="Calibration Bench Farm",
            country_code="IN",
            timezone="Asia/Kolkata",
            owner_user_id=user.id,
        )
        db.add(farm)
        db.flush()

        preset = CropPreset(
            slug="winter_wheat",
            name="Winter Wheat",
            color_key="wheat",
            base_temp_c=4.0,
            upper_temp_c=30.0,
            kc_ini=0.40,
            kc_mid=1.15,
            kc_end=0.25,
            stage_days_json={"ini": 15, "dev": 20, "mid": 30, "late": 20},
            source_citation="FAO-56 Table 12",
            version="fao56-t12-v1.0.0",
            region="global",
        )
        db.add(preset)
        db.flush()

        parcel = Parcel(
            farm_id=farm.id,
            parcel_code="P-CAL-1",
            name="Calibrated North Block",
            boundary="SRID=4326;POLYGON((70.80 22.30,70.81 22.30,70.81 22.31,70.80 22.31,70.80 22.30))",
            area_ha=10.0,
            perimeter_m=1260.0,
            perimeter_crs_epsg=32642,
            centroid="SRID=4326;POINT(70.805 22.305)",
            status=ParcelStatus.ACTIVE,
            created_by_user_id=user.id,
        )
        db.add(parcel)
        db.flush()

        season = Season(
            parcel_id=parcel.id,
            farm_id=farm.id,
            season_year=today.year,
            crop_name="Winter Wheat",
            crop_preset_id=preset.id,
            sowing_date=sowing_date,
            status=SeasonStatus.ACTIVE,
        )
        db.add(season)
        db.flush()

        parcel_cal = ParcelCalibration(
            farm_id=farm.id,
            parcel_id=parcel.id,
            season_id=None,
            calibration_source=CalibrationSource.AGRONOMIST_OVERRIDE,
            taw_mm=130.0,
            kc_mid_override=1.18,
            rationale="Parcel-wide initial estimate",
            is_active=True,
            created_by_user_id=user.id,
        )
        season_cal = ParcelCalibration(
            farm_id=farm.id,
            parcel_id=parcel.id,
            season_id=season.id,
            calibration_source=CalibrationSource.LAB_CALIBRATED,
            taw_mm=160.0,
            kc_mid_override=1.25,
            rationale="Lab pressure-plate AWC 160 mm and lysimeter Kc_mid 1.25",
            is_active=True,
            created_by_user_id=user.id,
        )
        db.add_all([parcel_cal, season_cal])
        db.commit()

        farm_id = farm.id
        parcel_id = parcel.id
        season_id = season.id
        season_cal_id = season_cal.id

        # Season-scoped calibration takes precedence over parcel-wide
        resolved = load_active_parcel_calibration(db, parcel_id, season_id=season_id)
        assert resolved is not None
        assert resolved.calibration_id == season_cal_id
        assert resolved.taw_mm == 160.0
        assert resolved.kc_overrides == {"kc_mid": 1.25}

    def _om_handler(request: httpx.Request) -> httpx.Response:
        if "archive-api.open-meteo.com" in str(request.url):
            arch_days = [(sowing_date + timedelta(days=i)).isoformat() for i in range(38)]
            return httpx.Response(
                200,
                json={
                    "elevation": 125.0,
                    "daily": {
                        "time": arch_days,
                        "temperature_2m_max": [30.0] * len(arch_days),
                        "temperature_2m_min": [14.0] * len(arch_days),
                        "temperature_2m_mean": [22.0] * len(arch_days),
                        "relative_humidity_2m_mean": [42.0] * len(arch_days),
                        "relative_humidity_2m_max": [60.0] * len(arch_days),
                        "relative_humidity_2m_min": [28.0] * len(arch_days),
                        "precipitation_sum": [0.0] * len(arch_days),
                        "wind_speed_10m_max": [4.5] * len(arch_days),
                        "wind_speed_10m_mean": [2.8] * len(arch_days),
                        "shortwave_radiation_sum": [21.0] * len(arch_days),
                    },
                },
            )
        f_days = [(today + timedelta(days=i)).isoformat() for i in range(-7, 5)]
        return httpx.Response(
            200,
            json={
                "elevation": 125.0,
                "daily": {
                    "time": f_days,
                    "temperature_2m_max": [30.0] * len(f_days),
                    "temperature_2m_min": [14.0] * len(f_days),
                    "temperature_2m_mean": [22.0] * len(f_days),
                    "relative_humidity_2m_mean": [42.0] * len(f_days),
                    "relative_humidity_2m_max": [60.0] * len(f_days),
                    "relative_humidity_2m_min": [28.0] * len(f_days),
                    "precipitation_sum": [0.0] * len(f_days),
                    "precipitation_probability_max": [0.0] * len(f_days),
                    "wind_speed_10m_max": [4.5] * len(f_days),
                    "wind_speed_10m_mean": [2.8] * len(f_days),
                    "shortwave_radiation_sum": [21.0] * len(f_days),
                },
                "hourly": {"time": []},
            },
        )

    dispatcher = JobDispatcher()
    with session_factory() as db:
        job = dispatcher.enqueue(
            db,
            job_type="enrichment.weather_sync",
            provider="open_meteo",
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_id,
            payload={"parcel_id": str(parcel_id)},
        )
        db.commit()
        job_id = job.id

    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=MagicMock()),
        handlers={
            "enrichment.weather_sync": lambda j, c: handle_enrichment_weather_sync(
                j, c, open_meteo_transport=httpx.MockTransport(_om_handler)
            ),
            "advisories.evaluate_farm": handle_advisories_evaluate_farm,
        },
    )
    assert runner.drain(max_jobs=5) == 2

    with session_factory() as db:
        done_job = db.get(Job, job_id)
        assert done_job is not None and done_job.status == JobStatus.SUCCEEDED

        wb_rows = list(
            db.execute(
                select(WaterBalance)
                .where(WaterBalance.parcel_id == parcel_id)
                .order_by(WaterBalance.balance_date.asc())
            ).scalars()
        )
        assert len(wb_rows) >= 45
        mid_rows = [r for r in wb_rows if r.crop_stage == "mid_season"]
        assert mid_rows
        assert all(r.kc == 1.25 for r in mid_rows)
        # Dry 45+ day window exceeds default 100 mm TAW and reaches calibrated 160 mm TAW ceiling
        max_deficit = max(r.cumulative_deficit_mm or 0.0 for r in wb_rows)
        assert max_deficit > 100.0
        assert max_deficit <= 160.0
        assumptions_text = " ".join(wb_rows[-1].assumptions_json or [])
        assert "160 mm" in assumptions_text
        assert "lab_calibrated" in assumptions_text
        assert str(season_cal_id) in assumptions_text


def test_3tier_calibration_precedence_worker_survival_and_archive_fallback(
    cal_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = cal_worker_db
    today = datetime.now(UTC).date()
    sowing_date = today - timedelta(days=50)

    with session_factory() as db:
        user = User(
            email="cal-3tier@example.org",
            password_hash=hash_password("Cal3Tier2026!"),
            display_name="Cal 3Tier",
            is_active=True,
            email_verified_at=datetime.now(UTC),
        )
        db.add(user)
        db.flush()

        farm = Farm(
            name="3-Tier Precedence Farm",
            country_code="IN",
            timezone="Asia/Kolkata",
            owner_user_id=user.id,
        )
        db.add(farm)
        db.flush()

        preset = CropPreset(
            slug="tier_wheat",
            name="Winter Wheat",
            color_key="wheat",
            base_temp_c=4.0,
            upper_temp_c=30.0,
            kc_ini=0.40,
            kc_mid=1.15,
            kc_end=0.25,
            stage_days_json={"ini": 15, "dev": 20, "mid": 35, "late": 20},
            source_citation="FAO-56 Table 12",
            version="fao56-t12-v1.0.0",
            region="global",
        )
        db.add(preset)
        db.flush()

        parcel = Parcel(
            farm_id=farm.id,
            parcel_code="P-3T-1",
            name="3-Tier Block",
            boundary="SRID=4326;POLYGON((70.80 22.30,70.81 22.30,70.81 22.31,70.80 22.31,70.80 22.30))",
            area_ha=10.0,
            perimeter_m=1260.0,
            perimeter_crs_epsg=32642,
            centroid="SRID=4326;POINT(70.805 22.305)",
            status=ParcelStatus.ACTIVE,
            created_by_user_id=user.id,
        )
        db.add(parcel)
        db.flush()

        season = Season(
            parcel_id=parcel.id,
            farm_id=farm.id,
            season_year=today.year,
            crop_name="Winter Wheat",
            crop_preset_id=preset.id,
            sowing_date=sowing_date,
            status=SeasonStatus.ACTIVE,
        )
        db.add(season)
        db.flush()

        # 1. Parcel-wide calibration (TAW=140) + Season-scoped calibration (TAW=175, kc_mid=1.25)
        parcel_cal = ParcelCalibration(
            farm_id=farm.id,
            parcel_id=parcel.id,
            season_id=None,
            calibration_source=CalibrationSource.AGRONOMIST_OVERRIDE,
            taw_mm=140.0,
            rationale="Parcel-wide 140 mm baseline",
            is_active=True,
            created_by_user_id=user.id,
        )
        season_cal = ParcelCalibration(
            farm_id=farm.id,
            parcel_id=parcel.id,
            season_id=season.id,
            calibration_source=CalibrationSource.LAB_CALIBRATED,
            taw_mm=175.0,
            kc_mid_override=1.25,
            rationale="Season-scoped 175 mm & Kc_mid 1.25",
            is_active=True,
            created_by_user_id=user.id,
        )
        db.add_all([parcel_cal, season_cal])
        db.commit()
        farm_id = farm.id
        parcel_id = parcel.id
        season_id = season.id
        parcel_cal_id = parcel_cal.id
        season_cal_id = season_cal.id

    def _om_handler(request: httpx.Request) -> httpx.Response:
        if "archive-api.open-meteo.com" in str(request.url):
            arch_days = [(sowing_date + timedelta(days=i)).isoformat() for i in range(43)]
            return httpx.Response(
                200,
                json={
                    "elevation": 125.0,
                    "daily": {
                        "time": arch_days,
                        "temperature_2m_max": [32.0] * len(arch_days),
                        "temperature_2m_min": [16.0] * len(arch_days),
                        "temperature_2m_mean": [24.0] * len(arch_days),
                        "relative_humidity_2m_mean": [35.0] * len(arch_days),
                        "relative_humidity_2m_max": [50.0] * len(arch_days),
                        "relative_humidity_2m_min": [20.0] * len(arch_days),
                        "precipitation_sum": [0.0] * len(arch_days),
                        "wind_speed_10m_max": [5.0] * len(arch_days),
                        "wind_speed_10m_mean": [3.0] * len(arch_days),
                        "shortwave_radiation_sum": [23.0] * len(arch_days),
                    },
                },
            )
        f_days = [(today + timedelta(days=i)).isoformat() for i in range(-7, 5)]
        return httpx.Response(
            200,
            json={
                "elevation": 125.0,
                "daily": {
                    "time": f_days,
                    "temperature_2m_max": [32.0] * len(f_days),
                    "temperature_2m_min": [16.0] * len(f_days),
                    "temperature_2m_mean": [24.0] * len(f_days),
                    "relative_humidity_2m_mean": [35.0] * len(f_days),
                    "relative_humidity_2m_max": [50.0] * len(f_days),
                    "relative_humidity_2m_min": [20.0] * len(f_days),
                    "precipitation_sum": [0.0] * len(f_days),
                    "precipitation_probability_max": [0.0] * len(f_days),
                    "wind_speed_10m_max": [5.0] * len(f_days),
                    "wind_speed_10m_mean": [3.0] * len(f_days),
                    "shortwave_radiation_sum": [23.0] * len(f_days),
                },
                "hourly": {"time": []},
            },
        )

    dispatcher = JobDispatcher()
    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=MagicMock()),
        handlers={
            "enrichment.weather_sync": lambda j, c: handle_enrichment_weather_sync(
                j, c, open_meteo_transport=httpx.MockTransport(_om_handler)
            ),
            "advisories.evaluate_farm": handle_advisories_evaluate_farm,
        },
    )

    def _enqueue_and_run_weather_sync() -> None:
        with session_factory() as db:
            dispatcher.enqueue(
                db,
                job_type="enrichment.weather_sync",
                provider="open_meteo",
                farm_id=farm_id,
                resource_type="parcel",
                resource_id=parcel_id,
                payload={"parcel_id": str(parcel_id), "force_refresh": True},
            )
            db.commit()
        runner.drain(max_jobs=5)

    # Run worker weather_sync -> asserts 175 mm & 1.25 survive!
    _enqueue_and_run_weather_sync()
    with session_factory() as db:
        wb_rows = list(
            db.execute(select(WaterBalance).where(WaterBalance.parcel_id == parcel_id)).scalars()
        )
        mid_rows = [r for r in wb_rows if r.crop_stage == "mid_season"]
        assert mid_rows and all(r.kc == 1.25 for r in mid_rows)
        assert max(r.cumulative_deficit_mm or 0.0 for r in wb_rows) > 140.0
        assert max(r.cumulative_deficit_mm or 0.0 for r in wb_rows) <= 175.0
        assert "175 mm" in " ".join(wb_rows[-1].assumptions_json or [])

        # Archive season-scoped calibration -> immediate fallback to parcel-wide 140 mm (NOT 100 mm)
        sc = db.get(ParcelCalibration, season_cal_id)
        assert sc is not None
        sc.is_active = False
        sc.archived_at = datetime.now(UTC)
        db.commit()

        cfg_mid = load_active_parcel_calibration(db, parcel_id, season_id=season_id)
        assert cfg_mid is not None
        assert cfg_mid.calibration_id == parcel_cal_id
        assert cfg_mid.taw_mm == 140.0

    _enqueue_and_run_weather_sync()
    with session_factory() as db:
        wb_pw = list(
            db.execute(select(WaterBalance).where(WaterBalance.parcel_id == parcel_id)).scalars()
        )
        mid_pw = [r for r in wb_pw if r.crop_stage == "mid_season"]
        assert mid_pw and all(r.kc == 1.15 for r in mid_pw)
        assert max(r.cumulative_deficit_mm or 0.0 for r in wb_pw) > 100.0
        assert max(r.cumulative_deficit_mm or 0.0 for r in wb_pw) <= 140.0
        assert "140 mm" in " ".join(wb_pw[-1].assumptions_json or [])

        # Archive parcel-wide calibration -> fallback to 100 mm default
        pc = db.get(ParcelCalibration, parcel_cal_id)
        assert pc is not None
        pc.is_active = False
        pc.archived_at = datetime.now(UTC)
        db.commit()

        assert load_active_parcel_calibration(db, parcel_id, season_id=season_id) is None

    _enqueue_and_run_weather_sync()
    with session_factory() as db:
        wb_def = list(
            db.execute(select(WaterBalance).where(WaterBalance.parcel_id == parcel_id)).scalars()
        )
        assert max(r.cumulative_deficit_mm or 0.0 for r in wb_def) <= 100.0
        assert "default_uncalibrated" in " ".join(wb_def[-1].assumptions_json or [])
