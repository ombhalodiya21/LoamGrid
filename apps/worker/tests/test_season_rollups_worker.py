# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import csv
import io
import json
import uuid
import zipfile
from collections.abc import Generator
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from geoalchemy2 import Geometry
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause

from loamgrid_core.adapters.storage import StorageAdapter, StorageHealth
from loamgrid_core.analytics.stale_hooks import mark_season_rollup_stale
from loamgrid_core.config import Settings
from loamgrid_core.models.advisories import Advisory
from loamgrid_core.models.analytics import RollupCalibrationStatus, SeasonRollup
from loamgrid_core.models.auth import AuditEvent, User
from loamgrid_core.models.exports import ExportFormat, ExportStatus, ResearchExport
from loamgrid_core.models.farms import Farm, FarmQuota
from loamgrid_core.models.infra import Job, JobStatus
from loamgrid_core.models.operations import (
    ApplicationLog,
    CostCategory,
    CostEntry,
    HarvestRecord,
    InputCatalogItem,
    InventoryLot,
)
from loamgrid_core.models.parcels import (
    CropPreset,
    FarmFeature,
    Parcel,
    ParcelStatus,
    Season,
    SeasonStatus,
)
from loamgrid_core.models.research import CalibrationSource, ParcelCalibration
from loamgrid_core.models.satellite import (
    IndexSummary,
    RasterAsset,
    SatelliteScene,
    SatelliteSceneStatus,
    SpectralIndexCode,
)
from loamgrid_core.models.scouting import Attachment, FieldEvent
from loamgrid_core.models.soil import SoilEstimate, SoilLabResult, SoilSample
from loamgrid_core.models.telemetry import Device, SensorReading
from loamgrid_core.models.weather import (
    WaterBalance,
    WaterBalanceStatus,
    WeatherDataKind,
    WeatherRecord,
)
from loamgrid_core.security import hash_password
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


class _MemoryStorage(StorageAdapter):
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def ensure_bucket(self) -> None:
        return None

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        self.objects[key] = data
        return key

    def get_bytes(self, key: str) -> bytes:
        return self.objects[key]

    def head_object(self, key: str) -> dict[str, object] | None:
        if key not in self.objects:
            return None
        return {"ContentLength": len(self.objects[key])}

    def get_byte_range(self, key: str, num_bytes: int = 32) -> bytes:
        return self.objects[key][:num_bytes]

    def list_objects(self, prefix: str = "") -> list[object]:
        return []

    def delete_object(self, key: str) -> None:
        self.objects.pop(key, None)

    def presign_put(
        self,
        key: str,
        content_type: str = "application/octet-stream",
        max_bytes: int | None = None,
        expires_in: int = 300,
    ) -> str:
        return f"http://localhost/{key}"

    def presign_get(self, key: str, expires_in: int = 300, download_filename: str | None = None) -> str:
        return f"http://localhost/{key}"

    def health_check(self) -> StorageHealth:
        return StorageHealth(True, "memory", "http://localhost", "http://localhost", "ok")


@pytest.fixture()
def rollup_worker_ctx() -> Generator[tuple[sessionmaker[Session], JobRunner, _MemoryStorage], None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _reg_funcs(dbapi_conn: object, _record: object) -> None:
        dbapi_conn.create_function("gen_random_uuid", 0, lambda: uuid.uuid4().hex)  # type: ignore[attr-defined]
        dbapi_conn.create_function("now", 0, lambda: datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"))  # type: ignore[attr-defined]
        dbapi_conn.create_function("RecoverGeometryColumn", 5, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("DiscardGeometryColumn", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("CreateSpatialIndex", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("DisableSpatialIndex", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("GeomFromEWKT", 1, lambda val: val)  # type: ignore[attr-defined]
        dbapi_conn.create_function("AsEWKB", 1, lambda val: val)  # type: ignore[attr-defined]
        dbapi_conn.create_function("ST_GeomFromEWKT", 1, lambda val: val)  # type: ignore[attr-defined]
        dbapi_conn.create_function("ST_AsText", 1, lambda val: val)  # type: ignore[attr-defined]

    for tbl in (
        User.__table__,
        AuditEvent.__table__,
        Farm.__table__,
        FarmQuota.__table__,
        CropPreset.__table__,
        Parcel.__table__,
        FarmFeature.__table__,
        Season.__table__,
        WeatherRecord.__table__,
        WaterBalance.__table__,
        SoilEstimate.__table__,
        SoilSample.__table__,
        SoilLabResult.__table__,
        SatelliteScene.__table__,
        RasterAsset.__table__,
        IndexSummary.__table__,
        Device.__table__,
        SensorReading.__table__,
        FieldEvent.__table__,
        Attachment.__table__,
        InputCatalogItem.__table__,
        InventoryLot.__table__,
        ApplicationLog.__table__,
        CostEntry.__table__,
        HarvestRecord.__table__,
        Advisory.__table__,
        ParcelCalibration.__table__,
        SeasonRollup.__table__,
        ResearchExport.__table__,
        Job.__table__,
    ):
        tbl.create(engine)

    sf = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    storage = _MemoryStorage()
    settings = Settings(
        _env_file=None,
        APP_ENV="local",
        DATABASE_URL="postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
        S3_INTERNAL_ENDPOINT_URL="http://localhost:8333",
        S3_PUBLIC_ENDPOINT_URL="http://localhost:8333",
        S3_ACCESS_KEY_ID="k",
        S3_SECRET_ACCESS_KEY="s",
        JWT_SECRET_KEY="test-jwt-secret-key-at-least-thirty-two-chars-long",
        WEB_BASE_URL="http://localhost:3000",
    )
    runner = JobRunner(
        session_factory=sf,
        context=WorkerContext(
            settings=settings,
            storage_adapter=storage,
            session_factory=sf,
        ),
    )
    yield sf, runner, storage
    engine.dispose()


def test_worker_refresh_season_rollups_calibration_orphan_cleanup_and_export(
    rollup_worker_ctx: tuple[sessionmaker[Session], JobRunner, _MemoryStorage],
) -> None:
    sf, runner, storage = rollup_worker_ctx
    now_utc = datetime.now(UTC)

    with sf() as db:
        user = User(
            id=uuid.uuid4(),
            email="worker-rollup@example.org",
            password_hash=hash_password("RollupPass2026!"),
            display_name="Worker User",
            email_verified_at=now_utc,
        )
        db.add(user)
        db.flush()

        farm = Farm(
            id=uuid.uuid4(),
            name="=Formula Farm",
            country_code="IN",
            timezone="Asia/Kolkata",
            owner_user_id=user.id,
        )
        db.add(farm)
        db.flush()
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
            name="North Bench",
            boundary="SRID=4326;POLYGON((70.8 22.3,70.81 22.3,70.81 22.31,70.8 22.31,70.8 22.3))",
            area_ha=1.0,
            perimeter_m=400.0,
            perimeter_crs_epsg=32642,
            centroid="SRID=4326;POINT(70.805 22.305)",
            status=ParcelStatus.ACTIVE,
        )
        db.add(parcel)
        db.flush()

        s_2024 = Season(
            id=uuid.uuid4(),
            parcel_id=parcel.id,
            farm_id=farm.id,
            season_year=2024,
            crop_name="Winter Wheat",
            sowing_date=date(2024, 1, 10),
            expected_harvest_date=date(2024, 4, 25),
            status=SeasonStatus.HARVESTED,
        )
        s_2026 = Season(
            id=uuid.uuid4(),
            parcel_id=parcel.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name="Winter Wheat",
            sowing_date=date(2026, 1, 10),
            expected_harvest_date=date(2026, 4, 25),
            status=SeasonStatus.HARVESTED,
        )
        db.add_all([s_2024, s_2026])
        db.flush()

        # Calibration strictly for 2026 (2024 stays default_uncalibrated 100.0 mm)
        cal_2026 = ParcelCalibration(
            id=uuid.uuid4(),
            farm_id=farm.id,
            parcel_id=parcel.id,
            season_id=s_2026.id,
            calibration_source=CalibrationSource.LAB_CALIBRATED,
            taw_mm=165.0,
            rationale="Lab pressure-plate core",
            is_active=True,
        )
        db.add(cal_2026)

        # Harvests & INR costs for 2024 & 2026
        db.add_all(
            [
                HarvestRecord(
                    id=uuid.uuid4(),
                    farm_id=farm.id,
                    parcel_id=parcel.id,
                    season_id=s_2024.id,
                    harvested_at=date(2024, 4, 20),
                    crop_name="Winter Wheat",
                    harvested_area_ha=Decimal("1.0000"),
                    gross_quantity_kg=Decimal("4000.00"),
                    yield_t_ha=Decimal("4.0000"),
                    sale_price_per_kg=Decimal("25.0000"),
                    gross_revenue=Decimal("100000.00"),
                    currency_code="INR",
                ),
                HarvestRecord(
                    id=uuid.uuid4(),
                    farm_id=farm.id,
                    parcel_id=parcel.id,
                    season_id=s_2026.id,
                    harvested_at=date(2026, 4, 20),
                    crop_name="Winter Wheat",
                    harvested_area_ha=Decimal("1.0000"),
                    gross_quantity_kg=Decimal("5000.00"),
                    yield_t_ha=Decimal("5.0000"),
                    sale_price_per_kg=Decimal("30.0000"),
                    gross_revenue=Decimal("150000.00"),
                    currency_code="INR",
                ),
                CostEntry(
                    id=uuid.uuid4(),
                    farm_id=farm.id,
                    parcel_id=parcel.id,
                    season_id=s_2024.id,
                    category=CostCategory.SEED,
                    description="Seed 2024",
                    incurred_on=date(2024, 1, 15),
                    amount=Decimal("20000.00"),
                    currency_code="INR",
                ),
                CostEntry(
                    id=uuid.uuid4(),
                    farm_id=farm.id,
                    parcel_id=parcel.id,
                    season_id=s_2026.id,
                    category=CostCategory.SEED,
                    description="Seed 2026",
                    incurred_on=date(2026, 1, 15),
                    amount=Decimal("25000.00"),
                    currency_code="INR",
                ),
            ]
        )

        # Water balance for 2026: 300 mm effective precip + 200 mm irrigation = 5,000 m3 -> WUE = 1.0000
        db.add(
            WaterBalance(
                id=uuid.uuid4(),
                parcel_id=parcel.id,
                farm_id=farm.id,
                season_id=s_2026.id,
                balance_date=date(2026, 2, 15),
                weather_data_kind=WeatherDataKind.REANALYSIS,
                weather_provider="open_meteo",
                et0_mm=4.0,
                kc=1.0,
                etc_mm=4.0,
                precip_mm=320.0,
                effective_precip_mm=300.0,
                irrigation_mm=200.0,
                status=WaterBalanceStatus.COMPUTED,
                missing_inputs=[],
                method_version="fao56-water-balance-v1.0",
                assumptions_json=[],
                computed_at=now_utc,
            )
        )

        # Ready Sentinel-2 scenes + intermediate cloudy scene in 2026
        sc1 = SatelliteScene(
            id=uuid.uuid4(),
            parcel_id=parcel.id,
            farm_id=farm.id,
            stac_item_id="S2A_20260201",
            acquired_at=datetime(2026, 2, 1, 5, 30, tzinfo=UTC),
            valid_pixel_fraction=0.95,
            cloud_shadow_fraction=0.0,
            nodata_fraction=0.0,
            status=SatelliteSceneStatus.READY,
            retrieved_at=now_utc,
        )
        sc_cloudy = SatelliteScene(
            id=uuid.uuid4(),
            parcel_id=parcel.id,
            farm_id=farm.id,
            stac_item_id="S2A_20260211_CLOUDY",
            acquired_at=datetime(2026, 2, 11, 5, 30, tzinfo=UTC),
            valid_pixel_fraction=0.10,
            cloud_shadow_fraction=0.5,
            nodata_fraction=0.0,
            status=SatelliteSceneStatus.UNAVAILABLE_CLOUDY,
            retrieved_at=now_utc,
        )
        sc2 = SatelliteScene(
            id=uuid.uuid4(),
            parcel_id=parcel.id,
            farm_id=farm.id,
            stac_item_id="S2A_20260221",
            acquired_at=datetime(2026, 2, 21, 5, 30, tzinfo=UTC),
            valid_pixel_fraction=0.92,
            cloud_shadow_fraction=0.0,
            nodata_fraction=0.0,
            status=SatelliteSceneStatus.READY,
            retrieved_at=now_utc,
        )
        db.add_all([sc1, sc_cloudy, sc2])
        db.flush()
        db.add_all(
            [
                IndexSummary(
                    id=uuid.uuid4(),
                    scene_id=sc1.id,
                    parcel_id=parcel.id,
                    farm_id=farm.id,
                    index_code=SpectralIndexCode.NDVI,
                    native_resolution_m=10,
                    resampling_method="native",
                    method_version="ndvi-scl-v1.0.0",
                    valid_pixel_count=100,
                    valid_pixel_fraction=0.95,
                    mean_value=0.40,
                ),
                IndexSummary(
                    id=uuid.uuid4(),
                    scene_id=sc2.id,
                    parcel_id=parcel.id,
                    farm_id=farm.id,
                    index_code=SpectralIndexCode.NDVI,
                    native_resolution_m=10,
                    resampling_method="native",
                    method_version="ndvi-scl-v1.0.0",
                    valid_pixel_count=100,
                    valid_pixel_fraction=0.92,
                    mean_value=0.80,
                ),
                IndexSummary(
                    id=uuid.uuid4(),
                    scene_id=sc2.id,
                    parcel_id=parcel.id,
                    farm_id=farm.id,
                    index_code=SpectralIndexCode.NDMI,
                    native_resolution_m=20,
                    resampling_method="bilinear",
                    method_version="ndmi-scl-v1.0.0",
                    valid_pixel_count=100,
                    valid_pixel_fraction=0.92,
                    mean_value=0.35,
                ),
            ]
        )

        # Queue analytics.refresh_season_rollups
        job = Job(
            id=uuid.uuid4(),
            job_type="analytics.refresh_season_rollups",
            payload={"farm_id": str(farm.id), "stale_only": False},
            farm_id=farm.id,
            status=JobStatus.QUEUED,
        )
        db.add(job)
        db.commit()
        farm_id = farm.id
        parcel_id = parcel.id
        s2024_id = s_2024.id
        s2026_id = s_2026.id
        user_id = user.id

    assert runner.drain(max_jobs=10) == 1

    with sf() as db:
        rollups = list(
            db.execute(
                select(SeasonRollup)
                .where(SeasonRollup.farm_id == farm_id)
                .order_by(SeasonRollup.season_year.asc())
            )
            .scalars()
            .all()
        )
        assert len(rollups) == 2
        r2024, r2026 = rollups[0], rollups[1]
        assert r2024.calibration_status == RollupCalibrationStatus.DEFAULT_UNCALIBRATED
        assert r2024.taw_mm_used == 100.0
        assert r2024.yield_t_ha == Decimal("4.0000")
        assert r2024.is_stale is False

        assert r2026.calibration_status == RollupCalibrationStatus.CALIBRATED
        assert r2026.calibration_source == "lab_calibrated"
        assert r2026.taw_mm_used == 165.0
        assert r2026.water_use_efficiency_kg_m3 == Decimal("1.0000")
        assert r2026.ready_scene_count == 2
        assert r2026.cloudy_scene_count == 1
        assert r2026.peak_ndvi == 0.8
        # (0.40 + 0.80)/2 * 20 days = 12.0 NDVI-days
        assert r2026.integrated_ndvi == 12.0
        assert r2026.spectral_20m_disclosed is True
        assert r2026.is_stale is False
        assert r2026.economics_by_currency_json[0]["net_margin"] == "125000.00"

        # Mark stale + verify maintenance sweep clears is_stale = False
        assert mark_season_rollup_stale(db, parcel_id, s2026_id) == 1
        db.commit()

    swept = runner.refresh_stale_season_rollups(max_farms=20)
    assert len(swept) == 1
    assert swept[0].stale_cleared == 1

    # Export season_rollups via CSV ZIP + JSON
    with sf() as db:
        exp_csv = ResearchExport(
            id=uuid.uuid4(),
            farm_id=farm_id,
            requested_by_user_id=user_id,
            format=ExportFormat.CSV,
            status=ExportStatus.QUEUED,
            title="Rollup CSV",
            domains_json=["season_rollups"],
            filters_json={"parcel_ids": [str(parcel_id)]},
        )
        exp_json = ResearchExport(
            id=uuid.uuid4(),
            farm_id=farm_id,
            requested_by_user_id=user_id,
            format=ExportFormat.JSON,
            status=ExportStatus.QUEUED,
            title="Rollup JSON",
            domains_json=["season_rollups"],
            filters_json={"parcel_ids": [str(parcel_id)]},
        )
        db.add_all([exp_csv, exp_json])
        db.flush()
        db.add_all(
            [
                Job(
                    id=uuid.uuid4(),
                    job_type="export.research_bundle",
                    payload={"export_id": str(exp_csv.id)},
                    farm_id=farm_id,
                    resource_id=exp_csv.id,
                    status=JobStatus.QUEUED,
                ),
                Job(
                    id=uuid.uuid4(),
                    job_type="export.research_bundle",
                    payload={"export_id": str(exp_json.id)},
                    farm_id=farm_id,
                    resource_id=exp_json.id,
                    status=JobStatus.QUEUED,
                ),
            ]
        )
        db.commit()
        csv_id = exp_csv.id
        json_id = exp_json.id

    assert runner.drain(max_jobs=10) == 2

    with sf() as db:
        csv_row = db.get(ResearchExport, csv_id)
        json_row = db.get(ResearchExport, json_id)
        assert csv_row is not None and csv_row.status == ExportStatus.SUCCEEDED
        assert json_row is not None and json_row.status == ExportStatus.SUCCEEDED
        assert csv_row.object_key is not None and json_row.object_key is not None

        with zipfile.ZipFile(io.BytesIO(storage.get_bytes(csv_row.object_key)), "r") as zf:
            assert "season_rollups.csv" in zf.namelist()
            csv_text = zf.read("season_rollups.csv").decode("utf-8")
            rows = list(csv.DictReader(io.StringIO(csv_text)))
            assert len(rows) == 2
            assert rows[1]["taw_mm_used"] == "165.0"
            assert rows[1]["water_use_efficiency_kg_m3"] == "1.0000"
            assert json.loads(rows[1]["economics_by_currency_json"])[0]["net_margin"] == "125000.00"

        parsed_json = json.loads(storage.get_bytes(json_row.object_key).decode("utf-8"))
        assert len(parsed_json["season_rollups"]) == 2
        assert parsed_json["season_rollups"][1]["calibration_status"] == "calibrated"

    # Archive 2024 season & drain refresh -> orphan rollup deleted cleanly
    with sf() as db:
        s24 = db.get(Season, s2024_id)
        assert s24 is not None
        s24.archived_at = datetime.now(UTC)
        s24.status = SeasonStatus.ARCHIVED
        db.add(
            Job(
                id=uuid.uuid4(),
                job_type="analytics.refresh_season_rollups",
                payload={"farm_id": str(farm_id), "stale_only": False},
                farm_id=farm_id,
                status=JobStatus.QUEUED,
            )
        )
        db.commit()

    assert runner.drain(max_jobs=10) == 1
    with sf() as db:
        remaining = list(
            db.execute(select(SeasonRollup).where(SeasonRollup.farm_id == farm_id))
            .scalars()
            .all()
        )
        assert len(remaining) == 1
        assert remaining[0].season_id == s2026_id


def test_season_rollups_csv_formula_injection_sanitization(
    rollup_worker_ctx: tuple[sessionmaker[Session], JobRunner, _MemoryStorage],
) -> None:
    sf, runner, storage = rollup_worker_ctx
    now_utc = datetime.now(UTC)
    with sf() as db:
        user = User(
            id=uuid.uuid4(),
            email="csv-inj@example.org",
            password_hash=hash_password("RollupPass2026!"),
            display_name="CSV Injection Tester",
            email_verified_at=now_utc,
        )
        db.add(user)
        db.flush()
        farm = Farm(
            id=uuid.uuid4(),
            name="Safe Farm",
            country_code="IN",
            timezone="Asia/Kolkata",
            owner_user_id=user.id,
        )
        db.add(farm)
        db.flush()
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
            name="@SUM(1+1)",
            boundary="SRID=4326;POLYGON((70.8 22.3,70.81 22.3,70.81 22.31,70.8 22.31,70.8 22.3))",
            area_ha=1.0,
            perimeter_m=400.0,
            perimeter_crs_epsg=32642,
            centroid="SRID=4326;POINT(70.805 22.305)",
            status=ParcelStatus.ACTIVE,
        )
        db.add(parcel)
        db.flush()
        season = Season(
            id=uuid.uuid4(),
            parcel_id=parcel.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name="=cmd|' /C calc'!A0",
            status=SeasonStatus.HARVESTED,
        )
        db.add(season)
        db.flush()
        exp = ResearchExport(
            id=uuid.uuid4(),
            farm_id=farm.id,
            requested_by_user_id=user.id,
            format=ExportFormat.CSV,
            status=ExportStatus.QUEUED,
            title="Formula Safety Export",
            domains_json=["season_rollups"],
            filters_json={"parcel_ids": [str(parcel.id)]},
        )
        db.add(exp)
        db.flush()
        db.add(
            Job(
                id=uuid.uuid4(),
                job_type="export.research_bundle",
                payload={"export_id": str(exp.id)},
                farm_id=farm.id,
                resource_id=exp.id,
                status=JobStatus.QUEUED,
            )
        )
        db.commit()
        exp_id = exp.id

    assert runner.drain(max_jobs=10) == 1
    with sf() as db:
        row = db.get(ResearchExport, exp_id)
        assert row is not None and row.status == ExportStatus.SUCCEEDED
        assert row.object_key is not None
        with zipfile.ZipFile(io.BytesIO(storage.get_bytes(row.object_key)), "r") as zf:
            csv_text = zf.read("season_rollups.csv").decode("utf-8")
            rows = list(csv.DictReader(io.StringIO(csv_text)))
            assert len(rows) == 1
            assert rows[0]["crop_name"] == "'=cmd|' /C calc'!A0"
            assert rows[0]["parcel_name"] == "'@SUM(1+1)"
            assert "assumptions" in rows[0]
