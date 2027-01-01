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
from loamgrid_core.models.research import ParcelCalibration
from loamgrid_core.models.satellite import IndexSummary, SatelliteScene
from loamgrid_core.models.telemetry import Device, SensorReading
from loamgrid_core.models.weather import (
    WaterBalance,
    WaterBalanceStatus,
    WeatherDataKind,
    WeatherGranularity,
    WeatherRecord,
)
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
def weather_worker_db() -> Generator[tuple[sessionmaker[Session], Settings], None, None]:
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


def _seed_parcel_with_optional_season(
    session_factory: sessionmaker[Session],
    *,
    sowing_date: date | None,
    with_preset: bool,
) -> tuple[uuid.UUID, uuid.UUID]:
    with session_factory() as db:
        user = User(
            email="agromet-worker@example.org",
            password_hash=hash_password("AgrometWorker2026!"),
            display_name="Agromet Worker",
            is_active=True,
            email_verified_at=datetime.now(UTC),
        )
        db.add(user)
        db.flush()

        farm = Farm(
            name="Gujarat Demo Bench",
            country_code="IN",
            timezone="Asia/Kolkata",
            owner_user_id=user.id,
        )
        db.add(farm)
        db.flush()

        preset_id: uuid.UUID | None = None
        if with_preset:
            preset = CropPreset(
                slug="winter_wheat",
                name="Winter Wheat",
                color_key="wheat",
                base_temp_c=4.0,
                upper_temp_c=30.0,
                kc_ini=0.40,
                kc_mid=1.15,
                kc_end=0.25,
                stage_days_json={"ini": 30, "dev": 140, "mid": 40, "late": 30},
                source_citation="FAO-56 Table 12",
                version="fao56-t12-v1.0.0",
                region="global",
            )
            db.add(preset)
            db.flush()
            preset_id = preset.id

        parcel = Parcel(
            farm_id=farm.id,
            parcel_code="P-001",
            name="Rajkot Block A",
            boundary="SRID=4326;POLYGON((70.80 22.30,70.81 22.30,70.81 22.31,70.80 22.31,70.80 22.30))",
            area_ha=12.4,
            perimeter_m=1410.0,
            perimeter_crs_epsg=32642,
            centroid="SRID=4326;POINT(70.805 22.305)",
            status=ParcelStatus.ACTIVE,
            created_by_user_id=user.id,
        )
        db.add(parcel)
        db.flush()

        if sowing_date is not None or with_preset:
            season = Season(
                parcel_id=parcel.id,
                farm_id=farm.id,
                season_year=datetime.now(UTC).year,
                crop_name="Winter Wheat",
                crop_preset_id=preset_id,
                sowing_date=sowing_date,
                status=SeasonStatus.ACTIVE,
            )
            db.add(season)

        db.commit()
        return farm.id, parcel.id


def test_weather_sync_full_open_meteo_forecast_archive_water_balance_and_prune(
    weather_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = weather_worker_db
    today = datetime.now(UTC).date()
    sowing_date = today - timedelta(days=20)
    farm_id, parcel_id = _seed_parcel_with_optional_season(
        session_factory,
        sowing_date=sowing_date,
        with_preset=True,
    )

    # Seed an old (>7d) hourly forecast row to verify pruning protects storage
    with session_factory() as db:
        db.add(
            WeatherRecord(
                parcel_id=parcel_id,
                farm_id=farm_id,
                provider="open_meteo",
                data_kind=WeatherDataKind.FORECAST,
                granularity=WeatherGranularity.HOURLY,
                observed_at=datetime.now(UTC) - timedelta(days=10),
                local_date=today - timedelta(days=10),
                timezone_name="Asia/Kolkata",
                temp_c=20.0,
                source_identifier="stale-hourly",
                retrieved_at=datetime.now(UTC) - timedelta(days=10),
            )
        )
        db.commit()

    def _om_handler(request: httpx.Request) -> httpx.Response:
        if "archive-api.open-meteo.com" in str(request.url):
            arch_days = [
                (sowing_date + timedelta(days=i)).isoformat()
                for i in range(13)  # sowing_date up to today-8d
            ]
            return httpx.Response(
                200,
                json={
                    "elevation": 138.0,
                    "daily": {
                        "time": arch_days,
                        "temperature_2m_max": [27.0] * len(arch_days),
                        "temperature_2m_min": [12.0] * len(arch_days),
                        "temperature_2m_mean": [19.5] * len(arch_days),
                        "relative_humidity_2m_mean": [55.0] * len(arch_days),
                        "relative_humidity_2m_max": [75.0] * len(arch_days),
                        "relative_humidity_2m_min": [35.0] * len(arch_days),
                        "precipitation_sum": [0.0] * len(arch_days),
                        "wind_speed_10m_max": [4.2] * len(arch_days),
                        "wind_speed_10m_mean": [2.4] * len(arch_days),
                        "shortwave_radiation_sum": [17.2] * len(arch_days),
                    },
                },
            )

        # Forecast endpoint (past 7d + 7d ahead + 48h hourly)
        f_days = [(today + timedelta(days=i)).isoformat() for i in range(-7, 7)]
        now_utc = datetime.now(UTC)
        h_times = [
            (now_utc + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00")
            for h in range(1, 49)
        ]
        return httpx.Response(
            200,
            json={
                "elevation": 138.0,
                "daily": {
                    "time": f_days,
                    "temperature_2m_max": [26.0] * len(f_days),
                    "temperature_2m_min": [11.5] * len(f_days),
                    "temperature_2m_mean": [18.8] * len(f_days),
                    "relative_humidity_2m_mean": [52.0] * len(f_days),
                    "relative_humidity_2m_max": [74.0] * len(f_days),
                    "relative_humidity_2m_min": [32.0] * len(f_days),
                    "precipitation_sum": [0.0] * len(f_days),
                    "precipitation_probability_max": [10.0] * len(f_days),
                    "wind_speed_10m_max": [4.0] * len(f_days),
                    "wind_speed_10m_mean": [2.3] * len(f_days),
                    "shortwave_radiation_sum": [16.9] * len(f_days),
                },
                "hourly": {
                    "time": h_times,
                    "temperature_2m": [22.0] * len(h_times),
                    "relative_humidity_2m": [58.0] * len(h_times),
                    "precipitation": [0.0] * len(h_times),
                    "precipitation_probability": [5.0] * len(h_times),
                    "wind_speed_10m": [2.5] * len(h_times),
                    "wind_gusts_10m": [4.2] * len(h_times),
                    "shortwave_radiation": [400.0] * len(h_times),
                },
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
            payload={"parcel_id": str(parcel_id), "farm_id": str(farm_id)},
        )
        db.commit()
        job_id = job.id

    om_transport = httpx.MockTransport(_om_handler)
    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=MagicMock()),
        handlers={
            "enrichment.weather_sync": lambda j, c: handle_enrichment_weather_sync(
                j, c, open_meteo_transport=om_transport
            ),
            "advisories.evaluate_farm": handle_advisories_evaluate_farm,
        },
    )
    assert runner.drain(max_jobs=5) == 2

    with session_factory() as db:
        done_job = db.get(Job, job_id)
        assert done_job is not None
        assert done_job.status == JobStatus.SUCCEEDED
        assert done_job.result is not None
        assert done_job.result["nasa_fallback_used"] is False
        assert done_job.result["pruned_hourly_records"] == 1
        assert done_job.result["water_balance_days"] >= 20

        reanalysis_rows = list(
            db.execute(
                select(WeatherRecord).where(
                    WeatherRecord.parcel_id == parcel_id,
                    WeatherRecord.granularity == WeatherGranularity.DAILY,
                    WeatherRecord.data_kind == WeatherDataKind.REANALYSIS,
                )
            ).scalars()
        )
        forecast_rows = list(
            db.execute(
                select(WeatherRecord).where(
                    WeatherRecord.parcel_id == parcel_id,
                    WeatherRecord.granularity == WeatherGranularity.DAILY,
                    WeatherRecord.data_kind == WeatherDataKind.FORECAST,
                )
            ).scalars()
        )
        assert len(reanalysis_rows) >= 15
        assert len(forecast_rows) == 7
        assert all(r.local_date < today for r in reanalysis_rows)
        assert all(r.local_date >= today for r in forecast_rows)
        assert all(r.elevation_m == 138.0 for r in forecast_rows)

        wb_rows = list(
            db.execute(
                select(WaterBalance).where(WaterBalance.parcel_id == parcel_id)
            ).scalars()
        )
        assert len(wb_rows) >= 20
        assert all(w.status == WaterBalanceStatus.COMPUTED for w in wb_rows)
        assert all(w.et0_mm is not None and w.etc_mm is not None for w in wb_rows)


def test_weather_sync_nasa_power_fallback_sanitizes_minus_999_sentinel(
    weather_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = weather_worker_db
    today = datetime.now(UTC).date()
    sowing_date = today - timedelta(days=12)
    farm_id, parcel_id = _seed_parcel_with_optional_season(
        session_factory,
        sowing_date=sowing_date,
        with_preset=True,
    )

    def _om_handler(request: httpx.Request) -> httpx.Response:
        if "archive-api.open-meteo.com" in str(request.url):
            return httpx.Response(503, text="Open-Meteo archive temporarily unavailable")
        f_days = [(today + timedelta(days=i)).isoformat() for i in range(-7, 3)]
        return httpx.Response(
            200,
            json={
                "elevation": 140.0,
                "daily": {
                    "time": f_days,
                    "temperature_2m_max": [26.0] * len(f_days),
                    "temperature_2m_min": [12.0] * len(f_days),
                    "temperature_2m_mean": [19.0] * len(f_days),
                    "relative_humidity_2m_mean": [55.0] * len(f_days),
                    "relative_humidity_2m_max": [75.0] * len(f_days),
                    "relative_humidity_2m_min": [35.0] * len(f_days),
                    "precipitation_sum": [0.0] * len(f_days),
                    "precipitation_probability_max": [5.0] * len(f_days),
                    "wind_speed_10m_max": [3.5] * len(f_days),
                    "wind_speed_10m_mean": [2.2] * len(f_days),
                    "shortwave_radiation_sum": [16.5] * len(f_days),
                },
                "hourly": {"time": []},
            },
        )

    sentinel_day = (sowing_date).strftime("%Y%m%d")
    valid_day = (sowing_date + timedelta(days=1)).strftime("%Y%m%d")

    def _nasa_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "geometry": {"type": "Point", "coordinates": [70.805, 22.305, 142.0]},
                "properties": {
                    "parameter": {
                        "T2M_MIN": {sentinel_day: -999.0, valid_day: 11.5},
                        "T2M_MAX": {sentinel_day: 25.0, valid_day: 26.5},
                        "RH2M": {sentinel_day: -999.0, valid_day: 58.0},
                        "WS2M": {sentinel_day: 2.0, valid_day: 2.1},
                        "ALLSKY_SFC_SW_DWN": {sentinel_day: -999.0, valid_day: 16.0},
                        "PRECTOTCORR": {sentinel_day: 0.0, valid_day: 0.0},
                    }
                },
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
                j,
                c,
                open_meteo_transport=httpx.MockTransport(_om_handler),
                nasa_power_transport=httpx.MockTransport(_nasa_handler),
            ),
            "advisories.evaluate_farm": handle_advisories_evaluate_farm,
        },
    )
    assert runner.drain(max_jobs=5) == 2

    with session_factory() as db:
        done_job = db.get(Job, job_id)
        assert done_job is not None
        assert done_job.status == JobStatus.SUCCEEDED
        assert done_job.result is not None
        assert done_job.result["nasa_fallback_used"] is True

        nasa_rows = list(
            db.execute(
                select(WeatherRecord)
                .where(
                    WeatherRecord.parcel_id == parcel_id,
                    WeatherRecord.provider == "nasa_power",
                )
                .order_by(WeatherRecord.local_date.asc())
            ).scalars()
        )
        assert len(nasa_rows) == 2
        assert nasa_rows[0].tmin_c is None  # -999 sanitized to None, never stored as -999
        assert nasa_rows[0].rh_pct is None
        assert nasa_rows[0].solar_rad_mj_m2 is None
        assert nasa_rows[1].tmin_c == 11.5

        sentinel_wb = db.execute(
            select(WaterBalance).where(
                WaterBalance.parcel_id == parcel_id,
                WaterBalance.balance_date == sowing_date,
            )
        ).scalar_one()
        assert sentinel_wb.status == WaterBalanceStatus.INSUFFICIENT_INPUTS
        assert "tmin_c" in sentinel_wb.missing_inputs
        assert "solar_rad_mj_m2" in sentinel_wb.missing_inputs
        assert sentinel_wb.et0_mm is None


def test_weather_sync_without_sowing_date_succeeds_with_missing_inputs(
    weather_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = weather_worker_db
    farm_id, parcel_id = _seed_parcel_with_optional_season(
        session_factory,
        sowing_date=None,
        with_preset=False,
    )
    today = datetime.now(UTC).date()
    f_days = [(today + timedelta(days=i)).isoformat() for i in range(-2, 3)]

    om_transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200,
            json={
                "elevation": 138.0,
                "daily": {
                    "time": f_days,
                    "temperature_2m_max": [26.0] * len(f_days),
                    "temperature_2m_min": [12.0] * len(f_days),
                    "temperature_2m_mean": [19.0] * len(f_days),
                    "relative_humidity_2m_mean": [55.0] * len(f_days),
                    "relative_humidity_2m_max": [75.0] * len(f_days),
                    "relative_humidity_2m_min": [35.0] * len(f_days),
                    "precipitation_sum": [0.0] * len(f_days),
                    "precipitation_probability_max": [5.0] * len(f_days),
                    "wind_speed_10m_max": [3.5] * len(f_days),
                    "wind_speed_10m_mean": [2.2] * len(f_days),
                    "shortwave_radiation_sum": [16.5] * len(f_days),
                },
                "hourly": {"time": []},
            },
        )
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
                j, c, open_meteo_transport=om_transport
            ),
            "advisories.evaluate_farm": handle_advisories_evaluate_farm,
        },
    )
    assert runner.drain(max_jobs=5) == 2

    with session_factory() as db:
        done_job = db.get(Job, job_id)
        assert done_job is not None
        assert done_job.status == JobStatus.SUCCEEDED
        assert done_job.result is not None
        assert done_job.result["daily_records_upserted"] == 5
        assert "season.sowing_date" in done_job.result["missing_inputs"]
        assert "season.crop_preset" in done_job.result["missing_inputs"]


def test_weather_sync_era5_4day_trailing_null_lag_overlap_with_forecast_past_days(
    weather_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    """4-day ERA5 trailing-null lag overlapping Forecast past_days=7 produces zero gaps."""
    session_factory, settings = weather_worker_db
    today = datetime.now(UTC).date()
    sowing_date = today - timedelta(days=14)
    farm_id, parcel_id = _seed_parcel_with_optional_season(
        session_factory,
        sowing_date=sowing_date,
        with_preset=True,
    )

    def _om_handler(request: httpx.Request) -> httpx.Response:
        if "archive-api.open-meteo.com" in str(request.url):
            # Archive covers sowing_date .. today-1 (14 days), with last 4 days all null!
            arch_days = [(sowing_date + timedelta(days=i)).isoformat() for i in range(14)]
            valid_count = 10
            null_tail = 4
            return httpx.Response(
                200,
                json={
                    "elevation": 138.0,
                    "daily": {
                        "time": arch_days,
                        "temperature_2m_max": [27.0] * valid_count + [None] * null_tail,
                        "temperature_2m_min": [12.0] * valid_count + [None] * null_tail,
                        "temperature_2m_mean": [19.5] * valid_count + [None] * null_tail,
                        "relative_humidity_2m_mean": [55.0] * valid_count + [None] * null_tail,
                        "relative_humidity_2m_max": [75.0] * valid_count + [None] * null_tail,
                        "relative_humidity_2m_min": [35.0] * valid_count + [None] * null_tail,
                        "precipitation_sum": [1.0] * valid_count + [None] * null_tail,
                        "wind_speed_10m_max": [4.0] * valid_count + [None] * null_tail,
                        "wind_speed_10m_mean": [2.2] * valid_count + [None] * null_tail,
                        "shortwave_radiation_sum": [17.0] * valid_count + [None] * null_tail,
                    },
                },
            )

        f_days = [(today + timedelta(days=i)).isoformat() for i in range(-7, 7)]
        return httpx.Response(
            200,
            json={
                "elevation": 138.0,
                "daily": {
                    "time": f_days,
                    "temperature_2m_max": [26.0] * len(f_days),
                    "temperature_2m_min": [11.5] * len(f_days),
                    "temperature_2m_mean": [18.8] * len(f_days),
                    "relative_humidity_2m_mean": [52.0] * len(f_days),
                    "relative_humidity_2m_max": [74.0] * len(f_days),
                    "relative_humidity_2m_min": [32.0] * len(f_days),
                    "precipitation_sum": [0.5] * len(f_days),
                    "precipitation_probability_max": [10.0] * len(f_days),
                    "wind_speed_10m_max": [4.0] * len(f_days),
                    "wind_speed_10m_mean": [2.3] * len(f_days),
                    "shortwave_radiation_sum": [16.9] * len(f_days),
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

        daily = list(
            db.execute(
                select(WeatherRecord)
                .where(
                    WeatherRecord.parcel_id == parcel_id,
                    WeatherRecord.granularity == WeatherGranularity.DAILY,
                )
                .order_by(WeatherRecord.local_date.asc())
            ).scalars()
        )
        # Every single day from sowing_date through today+6 has valid non-null Tmax/Tmin
        dates = [r.local_date for r in daily]
        expected_dates = [sowing_date + timedelta(days=i) for i in range(21)]
        assert dates == expected_dates
        assert all(r.tmax_c is not None and r.tmin_c is not None for r in daily)
        assert all(
            r.data_kind == (WeatherDataKind.REANALYSIS if r.local_date < today else WeatherDataKind.FORECAST)
            for r in daily
        )

        wb_rows = list(
            db.execute(
                select(WaterBalance)
                .where(WaterBalance.parcel_id == parcel_id)
                .order_by(WaterBalance.balance_date.asc())
            ).scalars()
        )
        assert len(wb_rows) == 21
        assert all(w.status == WaterBalanceStatus.COMPUTED for w in wb_rows)


def test_open_meteo_hourly_utc_to_ist_and_america_new_york_dst_boundaries(
    weather_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    """Verify hourly timestamps stay UTC while local_date matches IST (+05:30) and NY DST."""
    from zoneinfo import ZoneInfo

    from loamgrid_worker.providers.open_meteo import OpenMeteoConnector, _parse_open_meteo_hourly

    session_factory, _settings = weather_worker_db

    # 1. Asia/Kolkata (+05:30): 2026-12-22T18:00Z = 2026-12-22 23:30 IST,
    #    2026-12-22T19:00Z = 2026-12-23 00:30 IST (date boundary!)
    fixed_now = datetime(2026, 12, 22, 17, 0, tzinfo=UTC)
    ist_payload = {
        "elevation": 138.0,
        "timezone": "GMT",
        "utc_offset_seconds": 0,
        "hourly": {
            "time": ["2026-12-22T18:00", "2026-12-22T19:00"],
            "temperature_2m": [20.0, 19.5],
            "relative_humidity_2m": [60.0, 62.0],
            "precipitation": [0.0, 0.0],
            "precipitation_probability": [5.0, 5.0],
            "wind_speed_10m": [2.0, 2.0],
            "wind_gusts_10m": [3.5, 3.5],
            "shortwave_radiation": [0.0, 0.0],
        },
    }
    ist_rows = _parse_open_meteo_hourly(
        ist_payload,
        lat=22.3,
        lon=70.8,
        timezone_name="Asia/Kolkata",
        retrieved_at=fixed_now,
        is_stale_cache=False,
        now_utc=fixed_now,
        source_timezone="UTC",
    )
    assert len(ist_rows) == 2
    assert ist_rows[0].observed_at == datetime(2026, 12, 22, 18, 0, tzinfo=UTC)
    assert ist_rows[0].local_date == date(2026, 12, 22)
    assert ist_rows[1].observed_at == datetime(2026, 12, 22, 19, 0, tzinfo=UTC)
    assert ist_rows[1].local_date == date(2026, 12, 23)

    # 2. America/New_York fall-back DST fold (2026-11-01 01:00 repeated EDT->EST)
    ny_now = datetime(2026, 11, 1, 4, 0, tzinfo=UTC)
    ny_payload = {
        "elevation": 10.0,
        "timezone": "America/New_York",
        "hourly": {
            "time": [
                "2026-11-01T00:00",
                "2026-11-01T01:00",  # 05:00Z (EDT, fold=0)
                "2026-11-01T01:00",  # 06:00Z (EST, fold=1)
                "2026-11-01T02:00",  # 07:00Z (EST)
            ],
            "temperature_2m": [12.0, 11.5, 11.0, 10.5],
            "relative_humidity_2m": [75.0, 78.0, 80.0, 82.0],
            "precipitation": [0.0, 0.0, 0.0, 0.0],
            "precipitation_probability": [0.0, 0.0, 0.0, 0.0],
            "wind_speed_10m": [2.0, 2.0, 2.0, 2.0],
            "wind_gusts_10m": [3.0, 3.0, 3.0, 3.0],
            "shortwave_radiation": [0.0, 0.0, 0.0, 0.0],
        },
    }
    ny_rows = _parse_open_meteo_hourly(
        ny_payload,
        lat=40.7,
        lon=-74.0,
        timezone_name="America/New_York",
        retrieved_at=ny_now,
        is_stale_cache=False,
        now_utc=ny_now,
    )
    assert [r.observed_at for r in ny_rows] == [
        datetime(2026, 11, 1, 4, 0, tzinfo=UTC),
        datetime(2026, 11, 1, 5, 0, tzinfo=UTC),
        datetime(2026, 11, 1, 6, 0, tzinfo=UTC),
        datetime(2026, 11, 1, 7, 0, tzinfo=UTC),
    ]
    assert all(r.observed_at.tzinfo == UTC for r in ny_rows)
    assert all(r.local_date == date(2026, 11, 1) for r in ny_rows)

    # 3. Verify OpenMeteoConnector.fetch_forecast explicitly passes timezone=GMT for hourly
    seen_timezones: list[str] = []

    def _tz_handler(request: httpx.Request) -> httpx.Response:
        seen_timezones.append(request.url.params.get("timezone", ""))
        if request.url.params.get("timezone") == "GMT":
            return httpx.Response(200, json=ist_payload)
        return httpx.Response(
            200,
            json={
                "elevation": 138.0,
                "daily": {
                    "time": ["2026-12-22"],
                    "temperature_2m_max": [26.0],
                    "temperature_2m_min": [12.0],
                    "temperature_2m_mean": [19.0],
                    "relative_humidity_2m_mean": [55.0],
                    "relative_humidity_2m_max": [75.0],
                    "relative_humidity_2m_min": [35.0],
                    "precipitation_sum": [0.0],
                    "precipitation_probability_max": [5.0],
                    "wind_speed_10m_max": [3.5],
                    "wind_speed_10m_mean": [2.2],
                    "shortwave_radiation_sum": [16.5],
                },
            },
        )

    with OpenMeteoConnector(
        transport=httpx.MockTransport(_tz_handler),
        now_fn=lambda: fixed_now,
    ) as conn:
        bundle = conn.fetch_forecast(
            session_factory,
            lat=22.3,
            lon=70.8,
            timezone_name="Asia/Kolkata",
        )
    assert "Asia/Kolkata" in seen_timezones
    assert "GMT" in seen_timezones
    assert len(bundle.hourly_rows) == 2
    assert bundle.hourly_rows[1].observed_at.astimezone(ZoneInfo("Asia/Kolkata")).hour == 0


def test_weather_sync_preserves_logged_parcel_irrigation_mm(
    weather_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    """Scheduled or manual worker weather sync MUST preserve logged ApplicationLog irrigation_mm."""
    from decimal import Decimal

    from loamgrid_core.models.operations import MeasurementUnit, OperationType

    session_factory, settings = weather_worker_db
    today = datetime.now(UTC).date()
    sowing_date = today - timedelta(days=10)
    irr_date = today - timedelta(days=2)
    farm_id, parcel_id = _seed_parcel_with_optional_season(
        session_factory,
        sowing_date=sowing_date,
        with_preset=True,
    )

    with session_factory() as db:
        season = db.execute(
            select(Season).where(Season.parcel_id == parcel_id)
        ).scalar_one()
        db.add(
            ApplicationLog(
                farm_id=farm_id,
                parcel_id=parcel_id,
                season_id=season.id,
                operation_type=OperationType.IRRIGATION,
                applied_at=datetime(irr_date.year, irr_date.month, irr_date.day, 6, 0, tzinfo=UTC),
                applied_local_date=irr_date,
                quantity_total=Decimal("25.0000"),
                unit=MeasurementUnit.MM,
                area_treated_ha=Decimal("12.4000"),
                irrigation_mm=Decimal("25.00"),
            )
        )
        db.commit()

    def _om_handler(request: httpx.Request) -> httpx.Response:
        if "archive-api.open-meteo.com" in str(request.url):
            arch_days = [(sowing_date + timedelta(days=i)).isoformat() for i in range(4)]
            return httpx.Response(
                200,
                json={
                    "elevation": 138.0,
                    "daily": {
                        "time": arch_days,
                        "temperature_2m_max": [27.0] * len(arch_days),
                        "temperature_2m_min": [12.0] * len(arch_days),
                        "temperature_2m_mean": [19.5] * len(arch_days),
                        "relative_humidity_2m_mean": [55.0] * len(arch_days),
                        "relative_humidity_2m_max": [75.0] * len(arch_days),
                        "relative_humidity_2m_min": [35.0] * len(arch_days),
                        "precipitation_sum": [0.0] * len(arch_days),
                        "wind_speed_10m_max": [4.0] * len(arch_days),
                        "wind_speed_10m_mean": [2.2] * len(arch_days),
                        "shortwave_radiation_sum": [17.0] * len(arch_days),
                    },
                },
            )
        f_days = [(today + timedelta(days=i)).isoformat() for i in range(-7, 3)]
        return httpx.Response(
            200,
            json={
                "elevation": 138.0,
                "daily": {
                    "time": f_days,
                    "temperature_2m_max": [26.0] * len(f_days),
                    "temperature_2m_min": [11.5] * len(f_days),
                    "temperature_2m_mean": [18.8] * len(f_days),
                    "relative_humidity_2m_mean": [52.0] * len(f_days),
                    "relative_humidity_2m_max": [74.0] * len(f_days),
                    "relative_humidity_2m_min": [32.0] * len(f_days),
                    "precipitation_sum": [0.0] * len(f_days),
                    "precipitation_probability_max": [5.0] * len(f_days),
                    "wind_speed_10m_max": [4.0] * len(f_days),
                    "wind_speed_10m_mean": [2.3] * len(f_days),
                    "shortwave_radiation_sum": [16.9] * len(f_days),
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
            payload={"parcel_id": str(parcel_id), "force_refresh": True},
        )
        db.commit()
        job_id = job.id

    om_transport = httpx.MockTransport(_om_handler)
    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=MagicMock()),
        handlers={
            "enrichment.weather_sync": lambda j, c: handle_enrichment_weather_sync(
                j, c, open_meteo_transport=om_transport
            ),
            "advisories.evaluate_farm": handle_advisories_evaluate_farm,
        },
    )
    assert runner.drain(max_jobs=5) == 2

    with session_factory() as db:
        done_job = db.get(Job, job_id)
        assert done_job is not None and done_job.status == JobStatus.SUCCEEDED

        irr_wb = db.execute(
            select(WaterBalance).where(
                WaterBalance.parcel_id == parcel_id,
                WaterBalance.balance_date == irr_date,
            )
        ).scalar_one()
        assert irr_wb.irrigation_mm == 25.0
        assert irr_wb.status == WaterBalanceStatus.COMPUTED

        # Re-run worker sync a second time (conflict-update path) -> irrigation_mm stays 25.0
        job2 = dispatcher.enqueue(
            db,
            job_type="enrichment.weather_sync",
            provider="open_meteo",
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_id,
            payload={"parcel_id": str(parcel_id), "force_refresh": True},
        )
        db.commit()
        job2_id = job2.id

    assert runner.drain(max_jobs=5) == 2
    with session_factory() as db:
        done_job2 = db.get(Job, job2_id)
        assert done_job2 is not None and done_job2.status == JobStatus.SUCCEEDED
        irr_wb_after = db.execute(
            select(WaterBalance).where(
                WaterBalance.parcel_id == parcel_id,
                WaterBalance.balance_date == irr_date,
            )
        ).scalar_one()
        assert irr_wb_after.irrigation_mm == 25.0
