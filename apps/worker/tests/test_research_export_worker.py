# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hashlib
import io
import json
import uuid
import zipfile
from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta

import pytest
from geoalchemy2 import Geometry, WKTElement
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause

from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.adapters.storage import StorageAdapter, StorageHealth, StoredObjectInfo
from loamgrid_core.config import Settings
from loamgrid_core.exports import ALL_EXPORT_DOMAINS, DEFAULT_EXPORT_DOMAINS
from loamgrid_core.models.advisories import Advisory
from loamgrid_core.models.analytics import SeasonRollup
from loamgrid_core.models.auth import AuditEvent, AuthSession, EmailToken, User
from loamgrid_core.models.exports import ExportFormat, ExportStatus, ResearchExport
from loamgrid_core.models.farms import Farm, FarmMembership, FarmQuota
from loamgrid_core.models.infra import (
    Job,
    JobStatus,
    ProviderCache,
    ProviderCircuit,
    ProviderRateWindow,
)
from loamgrid_core.models.operations import (
    ApplicationLog,
    CostEntry,
    HarvestRecord,
    InputCatalogItem,
    InventoryLot,
)
from loamgrid_core.models.parcels import (
    CropPreset,
    FarmFeature,
    FarmFeatureCategory,
    FeatureGeometryType,
    IrrigationMethod,
    Parcel,
    ParcelStatus,
    Season,
    SeasonStatus,
)
from loamgrid_core.models.research import ParcelCalibration
from loamgrid_core.models.satellite import (
    IndexSummary,
    RasterAsset,
    SatelliteScene,
    SatelliteSceneStatus,
    SpectralIndexCode,
)
from loamgrid_core.models.scouting import Attachment, FieldEvent
from loamgrid_core.models.soil import (
    SoilAnalyteCode,
    SoilDepthInterval,
    SoilEstimate,
    SoilEstimateStatus,
    SoilLabResult,
    SoilPropertyCode,
    SoilSample,
)
from loamgrid_core.models.telemetry import (
    Device,
    DeviceStatus,
    DeviceType,
    SensorDataKind,
    SensorMetricCode,
    SensorReading,
)
from loamgrid_core.models.weather import (
    WaterBalance,
    WaterBalanceStatus,
    WeatherDataKind,
    WeatherGranularity,
    WeatherRecord,
)
from loamgrid_core.providers.maintenance import (
    prune_expired_research_exports,
    sweep_orphaned_export_objects,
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


class InMemoryExportStorage(StorageAdapter):
    """In-memory StorageAdapter verifying worker export artifact uploads and deletions."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str, datetime]] = {}
        self.deleted_keys: list[str] = []

    def ensure_bucket(self) -> None:
        return None

    def put_bytes(
        self,
        key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> str:
        self.objects[key] = (data, content_type, datetime.now(UTC))
        return key

    def get_bytes(self, key: str) -> bytes:
        return self.objects[key][0]

    def head_object(self, key: str) -> dict[str, object] | None:
        item = self.objects.get(key)
        if item is None:
            return None
        return {"content_length": len(item[0]), "content_type": item[1], "etag": "mem"}

    def get_byte_range(self, key: str, num_bytes: int = 32) -> bytes:
        return self.objects[key][0][:num_bytes]

    def delete_object(self, key: str) -> None:
        self.objects.pop(key, None)
        self.deleted_keys.append(key)

    def list_objects(self, prefix: str = "") -> list[StoredObjectInfo]:
        return [
            StoredObjectInfo(key=k, byte_size=len(v[0]), last_modified=v[2])
            for k, v in self.objects.items()
            if not prefix or k.startswith(prefix)
        ]

    def presign_put(
        self,
        key: str,
        content_type: str = "application/octet-stream",
        max_bytes: int | None = None,
        expires_in: int = 300,
    ) -> str:
        _ = max_bytes
        return f"http://localhost:8333/{key}?exp={expires_in}&ct={content_type}"

    def presign_get(
        self,
        key: str,
        expires_in: int = 300,
        download_filename: str | None = None,
    ) -> str:
        return f"http://localhost:8333/{key}?exp={expires_in}&fn={download_filename or ''}"

    def health_check(self) -> StorageHealth:
        return StorageHealth(
            healthy=True,
            bucket="loamgrid-test",
            internal_endpoint="http://localhost:8333",
            public_endpoint="http://localhost:8333",
            detail="ok",
        )


@pytest.fixture()
def export_worker_db() -> Generator[tuple[sessionmaker[Session], Settings], None, None]:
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


def _seed_full_farm_data(session_factory: sessionmaker[Session]) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=UTC)
    with session_factory() as db:
        user = User(
            email="export-worker@example.org",
            password_hash=hash_password("ExportWorker2026!"),
            display_name="Worker Researcher",
            is_active=True,
            email_verified_at=now,
        )
        db.add(user)
        db.flush()

        farm = Farm(
            name="Research Benchmark Farm",
            country_code="IN",
            timezone="Asia/Kolkata",
            owner_user_id=user.id,
        )
        db.add(farm)
        db.flush()

        quota = FarmQuota(
            farm_id=farm.id,
            max_parcels=25,
            max_parcel_area_ha=2500.0,
            max_total_area_ha=10000.0,
            max_daily_stac_jobs=20,
            max_storage_mb=250,
        )
        db.add(quota)

        preset = CropPreset(
            slug="winter_wheat",
            name="Winter Wheat",
            color_key="wheat",
            base_temp_c=4.0,
            upper_temp_c=30.0,
            kc_ini=0.4,
            kc_mid=1.15,
            kc_end=0.25,
            stage_days_json={"ini": 30, "dev": 140, "mid": 40, "late": 30},
            source_citation="FAO-56 Table 12",
            version="fao56-t12-v1.0.0",
        )
        db.add(preset)
        db.flush()

        parcel = Parcel(
            farm_id=farm.id,
            parcel_code="P-001",
            name="Benchmark Plot A",
            boundary=WKTElement(
                "POLYGON((70.800 22.300,70.810 22.300,70.810 22.310,70.800 22.310,70.800 22.300))",
                srid=4326,
            ),
            centroid=WKTElement("POINT(70.805 22.305)", srid=4326),
            area_ha=11.5,
            perimeter_m=1360.0,
            perimeter_crs_epsg=32642,
            status=ParcelStatus.ACTIVE,
            created_by_user_id=user.id,
        )
        db.add(parcel)
        db.flush()

        feature = FarmFeature(
            farm_id=farm.id,
            name="North Bore Well",
            category=FarmFeatureCategory.BORE_WELL,
            geometry_type=FeatureGeometryType.POINT,
            geometry=WKTElement("POINT(70.806 22.306)", srid=4326),
            created_by_user_id=user.id,
        )
        db.add(feature)

        season = Season(
            parcel_id=parcel.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name="Winter Wheat",
            crop_preset_id=preset.id,
            sowing_date=date(2026, 11, 1),
            irrigation_method=IrrigationMethod.DRIP,
            status=SeasonStatus.ACTIVE,
        )
        db.add(season)
        db.flush()

        db.add(
            WeatherRecord(
                parcel_id=parcel.id,
                farm_id=farm.id,
                provider="nasa_power",
                data_kind=WeatherDataKind.REANALYSIS,
                granularity=WeatherGranularity.DAILY,
                observed_at=now - timedelta(days=1),
                local_date=date(2026, 12, 19),
                timezone_name="Asia/Kolkata",
                elevation_m=120.0,
                temp_c=19.2,
                tmin_c=11.0,
                tmax_c=27.4,
                rh_pct=55.0,
                precip_mm=0.0,
                wind_2m_ms=1.9,
                solar_rad_mj_m2=16.8,
                source_identifier="POWER_20261219",
                retrieved_at=now,
            )
        )
        db.add(
            WaterBalance(
                parcel_id=parcel.id,
                farm_id=farm.id,
                season_id=season.id,
                balance_date=date(2026, 12, 19),
                weather_data_kind=WeatherDataKind.REANALYSIS,
                weather_provider="nasa_power",
                et0_mm=3.6,
                kc=1.15,
                etc_mm=4.14,
                crop_stage="mid",
                precip_mm=0.0,
                effective_precip_mm=0.0,
                irrigation_mm=0.0,
                daily_balance_mm=-4.14,
                cumulative_deficit_mm=18.2,
                gdd_daily=15.2,
                gdd_cumulative=412.0,
                status=WaterBalanceStatus.COMPUTED,
                missing_inputs=[],
                method_version="fao56-water-balance-v1.0",
                assumptions_json=["FAO-56 single crop coefficient"],
                computed_at=now,
            )
        )
        db.add(
            SoilEstimate(
                parcel_id=parcel.id,
                farm_id=farm.id,
                spatial_cell_key="cell_22.305_70.805",
                query_lon=70.805,
                query_lat=22.305,
                property_code=SoilPropertyCode.SOC,
                depth_label=SoilDepthInterval.D0_5,
                depth_top_cm=0,
                depth_bottom_cm=5,
                mean_value=8.7,
                q05_value=5.2,
                q50_value=8.4,
                q95_value=13.5,
                uncertainty_value=8.3,
                unit="g/kg",
                mapped_unit="dg/kg",
                conversion_factor=10.0,
                status=SoilEstimateStatus.AVAILABLE,
                source_identifier="sg_soc_0_5",
                retrieved_at=now,
            )
        )
        sample = SoilSample(
            parcel_id=parcel.id,
            farm_id=farm.id,
            sample_code="LAB-P1-01",
            location=WKTElement("POINT(70.804 22.304)", srid=4326),
            sampled_at=date(2026, 12, 10),
            depth_top_cm=0,
            depth_bottom_cm=15,
            lab_name="Saurashtra Lab",
            lab_report_id="CERT-001",
            within_parcel_boundary=True,
            created_by_user_id=user.id,
        )
        db.add(sample)
        db.flush()
        db.add(
            SoilLabResult(
                sample_id=sample.id,
                analyte_code=SoilAnalyteCode.ORGANIC_CARBON_PCT,
                measured_value=1.12,
                unit="%",
                analytical_method="Walkley-Black",
            )
        )

        sc_ready = SatelliteScene(
            parcel_id=parcel.id,
            farm_id=farm.id,
            stac_item_id="S2A_READY_001",
            acquired_at=now - timedelta(days=3),
            valid_pixel_fraction=0.95,
            cloud_shadow_fraction=0.05,
            nodata_fraction=0.0,
            status=SatelliteSceneStatus.READY,
            retrieved_at=now,
        )
        sc_cloudy = SatelliteScene(
            parcel_id=parcel.id,
            farm_id=farm.id,
            stac_item_id="S2B_CLOUDY_002",
            acquired_at=now - timedelta(days=1),
            valid_pixel_fraction=0.14,
            cloud_shadow_fraction=0.86,
            nodata_fraction=0.0,
            status=SatelliteSceneStatus.UNAVAILABLE_CLOUDY,
            unavailable_reason="Cloud cover exceeded threshold",
            retrieved_at=now,
        )
        db.add_all([sc_ready, sc_cloudy])
        db.flush()
        db.add(
            IndexSummary(
                scene_id=sc_ready.id,
                parcel_id=parcel.id,
                farm_id=farm.id,
                index_code=SpectralIndexCode.NDMI,
                native_resolution_m=20,
                resampling_method="bilinear",
                method_version="ndmi-scl-v1.0.0",
                valid_pixel_count=380,
                valid_pixel_fraction=0.95,
                mean_value=0.28,
                median_value=0.29,
                std_value=0.04,
                min_value=0.15,
                max_value=0.38,
                p10_value=0.21,
                p25_value=0.25,
                p75_value=0.32,
                p90_value=0.35,
            )
        )

        hw_dev = Device(
            farm_id=farm.id,
            parcel_id=parcel.id,
            device_code="HW-01",
            name="Field Probe",
            device_type=DeviceType.SOIL_PROBE,
            location=WKTElement("POINT(70.805 22.305)", srid=4326),
            is_virtual=False,
            status=DeviceStatus.ACTIVE,
        )
        vsim_dev = Device(
            farm_id=farm.id,
            parcel_id=parcel.id,
            device_code="VSIM-01",
            name="Virtual Node",
            device_type=DeviceType.VIRTUAL_NODE,
            location=WKTElement("POINT(70.805 22.305)", srid=4326),
            is_virtual=True,
            status=DeviceStatus.ACTIVE,
        )
        db.add_all([hw_dev, vsim_dev])
        db.flush()
        db.add_all(
            [
                SensorReading(
                    device_id=hw_dev.id,
                    farm_id=farm.id,
                    parcel_id=parcel.id,
                    data_kind=SensorDataKind.OBSERVED,
                    metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
                    value=25.4,
                    unit="%",
                    observed_at=now - timedelta(hours=2),
                    ingested_at=now - timedelta(hours=2),
                    source_tag="device_ingest_http",
                ),
                SensorReading(
                    device_id=vsim_dev.id,
                    farm_id=farm.id,
                    parcel_id=parcel.id,
                    data_kind=SensorDataKind.SIMULATED,
                    metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
                    value=18.2,
                    unit="%",
                    observed_at=now - timedelta(hours=1),
                    ingested_at=now - timedelta(hours=1),
                    source_tag="virtual_simulator",
                    scenario_name="drought",
                ),
            ]
        )
        db.commit()
        return user.id, farm.id, parcel.id


def test_worker_research_export_formats_checksum_quota_and_pruner(
    export_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = export_worker_db
    user_id, farm_id, parcel_id = _seed_full_farm_data(session_factory)
    storage = InMemoryExportStorage()
    dispatcher = JobDispatcher()
    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(
            settings=settings,
            storage_adapter=storage,
            session_factory=session_factory,
        ),
    )

    # 1. Queue geojson, csv (without simulated), and json (with simulated) exports
    export_ids: dict[ExportFormat, uuid.UUID] = {}
    with session_factory() as db:
        for fmt, include_sim in (
            (ExportFormat.GEOJSON, False),
            (ExportFormat.CSV, False),
            (ExportFormat.JSON, True),
        ):
            domains = list(ALL_EXPORT_DOMAINS if include_sim else DEFAULT_EXPORT_DOMAINS)
            exp = ResearchExport(
                farm_id=farm_id,
                requested_by_user_id=user_id,
                format=fmt,
                status=ExportStatus.QUEUED,
                title=f"Benchmark {fmt.value}",
                domains_json=domains,
                filters_json={
                    "parcel_ids": [str(parcel_id)],
                    "start_date": None,
                    "end_date": None,
                    "include_farm_features": True,
                    "include_simulated_telemetry": include_sim,
                },
            )
            db.add(exp)
            db.flush()
            job = dispatcher.enqueue(
                db,
                job_type="export.research_bundle",
                farm_id=farm_id,
                resource_type="research_export",
                resource_id=exp.id,
                payload={"export_id": str(exp.id)},
                triggered_by_user_id=user_id,
            )
            exp.job_id = job.id
            export_ids[fmt] = exp.id
        db.commit()

    drained = runner.drain(max_jobs=10)
    assert drained == 3

    with session_factory() as db:
        for fmt, exp_id in export_ids.items():
            row = db.get(ResearchExport, exp_id)
            assert row is not None
            assert row.status == ExportStatus.SUCCEEDED
            assert row.object_key is not None
            assert row.sha256_checksum is not None
            assert row.byte_size is not None and row.byte_size > 0
            assert row.expires_at is not None

            blob = storage.get_bytes(row.object_key)
            assert len(blob) == row.byte_size
            assert hashlib.sha256(blob).hexdigest() == row.sha256_checksum

            if fmt == ExportFormat.GEOJSON:
                gj = json.loads(blob.decode("utf-8"))
                assert gj["type"] == "FeatureCollection"
                assert "loamgrid_provenance" in gj
            elif fmt == ExportFormat.CSV:
                with zipfile.ZipFile(io.BytesIO(blob), "r") as zf:
                    assert "provenance_manifest.json" in zf.namelist()
                    assert "ATTRIBUTIONS.txt" in zf.namelist()
                    assert "sensor_readings_observed.csv" in zf.namelist()
                    assert "sensor_readings_simulated.csv" not in zf.namelist()
            elif fmt == ExportFormat.JSON:
                doc = json.loads(blob.decode("utf-8"))
                assert len(doc["sensor_readings_observed"]) == 1
                assert len(doc["sensor_readings_simulated"]) == 1

    # 2. Storage quota breach fails cleanly without uploading orphan blob
    with session_factory() as db:
        quota = db.query(FarmQuota).filter(FarmQuota.farm_id == farm_id).one()
        quota.max_storage_mb = 0  # Force failure against >0 byte export
        fail_exp = ResearchExport(
            farm_id=farm_id,
            requested_by_user_id=user_id,
            format=ExportFormat.JSON,
            status=ExportStatus.QUEUED,
            title="Quota Fail Test",
            domains_json=list(DEFAULT_EXPORT_DOMAINS),
            filters_json={"parcel_ids": [str(parcel_id)], "include_simulated_telemetry": False},
        )
        db.add(fail_exp)
        db.flush()
        fail_job = dispatcher.enqueue(
            db,
            job_type="export.research_bundle",
            farm_id=farm_id,
            resource_type="research_export",
            resource_id=fail_exp.id,
            payload={"export_id": str(fail_exp.id)},
            triggered_by_user_id=user_id,
        )
        fail_exp.job_id = fail_job.id
        db.commit()
        fail_exp_id = fail_exp.id
        fail_job_id = fail_job.id

    before_keys = set(storage.objects.keys())
    runner.drain(max_jobs=5)
    after_keys = set(storage.objects.keys())
    assert after_keys == before_keys

    with session_factory() as db:
        failed_exp = db.get(ResearchExport, fail_exp_id)
        failed_job = db.get(Job, fail_job_id)
        assert failed_exp is not None
        assert failed_exp.status == ExportStatus.FAILED
        assert failed_exp.error_code == "quota_exceeded"
        assert failed_job is not None
        assert failed_job.status == JobStatus.FAILED
        assert failed_job.error_code == "quota_exceeded"

    # 3. Expiry pruner deletes expired S3 objects and leaves unexpired ones intact
    expired_id = export_ids[ExportFormat.GEOJSON]
    unexpired_id = export_ids[ExportFormat.CSV]
    with session_factory() as db:
        exp_old = db.get(ResearchExport, expired_id)
        assert exp_old is not None
        expired_key = exp_old.object_key
        assert expired_key is not None
        exp_old.expires_at = datetime.now(UTC) - timedelta(hours=2)
        db.commit()

        prune_res = prune_expired_research_exports(db, storage)
        assert prune_res.expired_count == 1
        assert prune_res.deleted_objects == 1

    assert expired_key not in storage.objects
    with session_factory() as db:
        exp_old_after = db.get(ResearchExport, expired_id)
        exp_keep_after = db.get(ResearchExport, unexpired_id)
        assert exp_old_after is not None
        assert exp_old_after.status == ExportStatus.EXPIRED
        assert exp_old_after.object_key is None
        assert exp_old_after.byte_size == 0
        assert exp_keep_after is not None
        assert exp_keep_after.status == ExportStatus.SUCCEEDED
        assert exp_keep_after.object_key in storage.objects


def test_worker_mid_run_archive_rollback_and_orphan_export_scrubber(
    export_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = export_worker_db
    user_id, farm_id, parcel_id = _seed_full_farm_data(session_factory)
    dispatcher = JobDispatcher()

    class MidRunArchivingStorage(InMemoryExportStorage):
        def __init__(self, target_export_id: uuid.UUID) -> None:
            super().__init__()
            self.target_export_id = target_export_id

        def put_bytes(
            self,
            key: str,
            data: bytes,
            content_type: str = "application/octet-stream",
        ) -> str:
            super().put_bytes(key, data, content_type=content_type)
            with session_factory() as db:
                row = db.get(ResearchExport, self.target_export_id)
                assert row is not None
                row.archived_at = datetime.now(UTC)
                db.commit()
            return key

    with session_factory() as db:
        exp = ResearchExport(
            farm_id=farm_id,
            requested_by_user_id=user_id,
            format=ExportFormat.JSON,
            status=ExportStatus.QUEUED,
            title="Mid-Run Archive Test",
            domains_json=list(DEFAULT_EXPORT_DOMAINS),
            filters_json={"parcel_ids": [str(parcel_id)], "include_simulated_telemetry": False},
        )
        db.add(exp)
        db.flush()
        job = dispatcher.enqueue(
            db,
            job_type="export.research_bundle",
            farm_id=farm_id,
            resource_type="research_export",
            resource_id=exp.id,
            payload={"export_id": str(exp.id)},
            triggered_by_user_id=user_id,
        )
        exp.job_id = job.id
        db.commit()
        exp_id = exp.id
        job_id = job.id

    storage = MidRunArchivingStorage(exp_id)
    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(
            settings=settings,
            storage_adapter=storage,
            session_factory=session_factory,
        ),
    )

    runner.drain(max_jobs=5)

    # Newly uploaded S3 blob was rolled back immediately; export status never flipped to succeeded
    assert len(storage.objects) == 0
    assert len(storage.deleted_keys) == 1
    with session_factory() as db:
        exp_after = db.get(ResearchExport, exp_id)
        job_after = db.get(Job, job_id)
        assert exp_after is not None
        assert exp_after.archived_at is not None
        assert exp_after.status != ExportStatus.SUCCEEDED
        assert exp_after.object_key is None
        assert job_after is not None
        assert job_after.status == JobStatus.FAILED
        assert job_after.error_code == "resource_archived"

    # Orphan scrubber deletes >24h unreferenced export blobs and preserves fresh (<24h) + referenced blobs
    now = datetime.now(UTC)
    ref_key = f"exports/{farm_id}/active/ref.zip"
    young_orphan_key = f"exports/{farm_id}/orphan/young.zip"
    old_orphan_key = f"exports/{farm_id}/orphan/old.zip"

    with session_factory() as db:
        active_exp = ResearchExport(
            farm_id=farm_id,
            requested_by_user_id=user_id,
            format=ExportFormat.CSV,
            status=ExportStatus.SUCCEEDED,
            title="Referenced Active Export",
            domains_json=["parcels"],
            filters_json={"parcel_ids": [str(parcel_id)]},
            object_key=ref_key,
            filename="ref.zip",
            mime_type="application/zip",
            byte_size=10,
            sha256_checksum="d" * 64,
            expires_at=now + timedelta(days=5),
        )
        db.add(active_exp)
        db.commit()

    storage.objects[ref_key] = (b"ref", "application/zip", now - timedelta(hours=48))
    storage.objects[young_orphan_key] = (b"young", "application/zip", now - timedelta(hours=2))
    storage.objects[old_orphan_key] = (b"old", "application/zip", now - timedelta(hours=30))

    with session_factory() as db:
        sweep_res = sweep_orphaned_export_objects(
            db,
            storage,
            prefix="exports/",
            min_age_hours=24,
            now=now,
        )
        assert sweep_res.scanned_objects == 3
        assert sweep_res.referenced_objects == 1
        assert sweep_res.orphan_candidates == 1
        assert sweep_res.deleted_objects == 1
        assert sweep_res.deleted_keys == [old_orphan_key]

    assert ref_key in storage.objects
    assert young_orphan_key in storage.objects
    assert old_orphan_key not in storage.objects


def test_worker_strict_epistemic_and_soft_delete_firewall_across_all_formats(
    export_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = export_worker_db
    user_id, farm_id, active_parcel_id = _seed_full_farm_data(session_factory)
    now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=UTC)

    # Seed soft-archived parcel, feature, soil sample, and device + extra simulated reading
    with session_factory() as db:
        arch_parcel = Parcel(
            farm_id=farm_id,
            parcel_code="P-ARCH",
            name="Archived Leak Parcel",
            boundary=WKTElement(
                "POLYGON((70.820 22.320,70.830 22.320,70.830 22.330,70.820 22.330,70.820 22.320))",
                srid=4326,
            ),
            centroid=WKTElement("POINT(70.825 22.325)", srid=4326),
            area_ha=5.0,
            perimeter_m=900.0,
            perimeter_crs_epsg=32642,
            status=ParcelStatus.ARCHIVED,
            created_by_user_id=user_id,
            archived_at=now,
        )
        db.add(arch_parcel)
        db.flush()

        db.add(
            FarmFeature(
                farm_id=farm_id,
                name="Archived Feature Leak",
                category=FarmFeatureCategory.GATE,
                geometry_type=FeatureGeometryType.POINT,
                geometry=WKTElement("POINT(70.807 22.307)", srid=4326),
                created_by_user_id=user_id,
                archived_at=now,
            )
        )
        arch_sample = SoilSample(
            parcel_id=active_parcel_id,
            farm_id=farm_id,
            sample_code="LAB-ARCH-99",
            location=WKTElement("POINT(70.804 22.304)", srid=4326),
            sampled_at=date(2026, 12, 11),
            depth_top_cm=0,
            depth_bottom_cm=15,
            lab_name="Archived Lab",
            lab_report_id="CERT-ARCH-99",
            within_parcel_boundary=True,
            created_by_user_id=user_id,
            archived_at=now,
        )
        db.add(arch_sample)
        db.flush()
        db.add(
            SoilLabResult(
                sample_id=arch_sample.id,
                analyte_code=SoilAnalyteCode.PH,
                measured_value=7.1,
                unit="pH",
            )
        )
        arch_dev = Device(
            farm_id=farm_id,
            parcel_id=active_parcel_id,
            device_code="HW-ARCH-99",
            name="Archived Probe Leak",
            device_type=DeviceType.SOIL_PROBE,
            location=WKTElement("POINT(70.805 22.305)", srid=4326),
            is_virtual=False,
            status=DeviceStatus.ARCHIVED,
            archived_at=now,
        )
        db.add(arch_dev)
        db.flush()
        db.add(
            SensorReading(
                device_id=arch_dev.id,
                farm_id=farm_id,
                parcel_id=active_parcel_id,
                data_kind=SensorDataKind.OBSERVED,
                metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
                value=99.0,
                unit="%",
                observed_at=now,
                ingested_at=now,
                source_tag="archived_probe",
            )
        )
        db.commit()

    storage = InMemoryExportStorage()
    dispatcher = JobDispatcher()
    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(
            settings=settings,
            storage_adapter=storage,
            session_factory=session_factory,
        ),
    )

    exp_ids: dict[ExportFormat, uuid.UUID] = {}
    with session_factory() as db:
        for fmt in (ExportFormat.GEOJSON, ExportFormat.CSV, ExportFormat.JSON):
            exp = ResearchExport(
                farm_id=farm_id,
                requested_by_user_id=user_id,
                format=fmt,
                status=ExportStatus.QUEUED,
                title=f"Firewall {fmt.value}",
                domains_json=list(DEFAULT_EXPORT_DOMAINS),
                filters_json={
                    "parcel_ids": [],
                    "include_farm_features": True,
                    "include_simulated_telemetry": False,
                },
            )
            db.add(exp)
            db.flush()
            job = dispatcher.enqueue(
                db,
                job_type="export.research_bundle",
                farm_id=farm_id,
                resource_type="research_export",
                resource_id=exp.id,
                payload={"export_id": str(exp.id)},
                triggered_by_user_id=user_id,
            )
            exp.job_id = job.id
            exp_ids[fmt] = exp.id
        db.commit()

    assert runner.drain(max_jobs=10) == 3

    with session_factory() as db:
        for fmt, eid in exp_ids.items():
            row = db.get(ResearchExport, eid)
            assert row is not None and row.object_key is not None
            raw = storage.get_bytes(row.object_key)

            if fmt == ExportFormat.GEOJSON:
                text = raw.decode("utf-8")
                assert "P-ARCH" not in text
                assert "Archived Feature Leak" not in text
                assert "LAB-ARCH-99" not in text
                assert "HW-ARCH-99" not in text
                assert "VSIM-01" not in text
                assert "drought" not in text
            elif fmt == ExportFormat.JSON:
                text = raw.decode("utf-8")
                assert "P-ARCH" not in text
                assert "Archived Feature Leak" not in text
                assert "LAB-ARCH-99" not in text
                assert "HW-ARCH-99" not in text
                doc = json.loads(text)
                assert "sensor_readings_simulated" not in doc
                cloudy = next(
                    s
                    for s in doc["satellite_scenes_and_indices"]
                    if s["scene_status"] == "unavailable_cloudy"
                )
                assert cloudy["mean_value"] is None
                assert cloudy["median_value"] is None
                assert cloudy["valid_pixel_fraction"] == 0.14
                assert cloudy["scl_mask_version"] == "scl-mask-v1.0"
            elif fmt == ExportFormat.CSV:
                import csv

                with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
                    assert "sensor_readings_simulated.csv" not in zf.namelist()
                    for member in zf.namelist():
                        content = zf.read(member).decode("utf-8")
                        assert "P-ARCH" not in content
                        assert "Archived Feature Leak" not in content
                        assert "LAB-ARCH-99" not in content
                        assert "HW-ARCH-99" not in content
                    sat_rows = list(
                        csv.DictReader(
                            io.StringIO(zf.read("satellite_index_summaries.csv").decode("utf-8"))
                        )
                    )
                    cloudy_row = next(
                        r for r in sat_rows if r["scene_status"] == "unavailable_cloudy"
                    )
                    assert cloudy_row["mean_value"] == ""
                    assert cloudy_row["valid_pixel_fraction"] == "0.14"
                    assert cloudy_row["scl_mask_version"] == "scl-mask-v1.0"


def test_worker_export_per_domain_row_cap_fails_fast(
    export_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, base_settings = export_worker_db
    user_id, farm_id, parcel_id = _seed_full_farm_data(session_factory)
    capped_settings = base_settings.model_copy(update={"EXPORT_MAX_ROWS_PER_DOMAIN": 2})

    now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=UTC)
    with session_factory() as db:
        for offset_days in (2, 3, 4):
            db.add(
                WeatherRecord(
                    parcel_id=parcel_id,
                    farm_id=farm_id,
                    provider="nasa_power",
                    data_kind=WeatherDataKind.REANALYSIS,
                    granularity=WeatherGranularity.DAILY,
                    observed_at=now - timedelta(days=offset_days),
                    local_date=date(2026, 12, 19) - timedelta(days=offset_days),
                    timezone_name="Asia/Kolkata",
                    temp_c=20.0,
                    source_identifier=f"POWER_CAP_{offset_days}",
                    retrieved_at=now,
                )
            )
        db.commit()

    storage = InMemoryExportStorage()
    dispatcher = JobDispatcher()
    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(
            settings=capped_settings,
            storage_adapter=storage,
            session_factory=session_factory,
        ),
    )

    with session_factory() as db:
        exp = ResearchExport(
            farm_id=farm_id,
            requested_by_user_id=user_id,
            format=ExportFormat.JSON,
            status=ExportStatus.QUEUED,
            title="Row Cap Breach",
            domains_json=["parcels", "weather_daily"],
            filters_json={"parcel_ids": [str(parcel_id)], "include_simulated_telemetry": False},
        )
        db.add(exp)
        db.flush()
        job = dispatcher.enqueue(
            db,
            job_type="export.research_bundle",
            farm_id=farm_id,
            resource_type="research_export",
            resource_id=exp.id,
            payload={"export_id": str(exp.id)},
            triggered_by_user_id=user_id,
        )
        exp.job_id = job.id
        db.commit()
        exp_id = exp.id
        job_id = job.id

    assert runner.drain(max_jobs=5) == 1
    assert len(storage.objects) == 0

    with session_factory() as db:
        exp_after = db.get(ResearchExport, exp_id)
        job_after = db.get(Job, job_id)
        assert exp_after is not None
        assert exp_after.status == ExportStatus.FAILED
        assert exp_after.error_code == "export_size_exceeded"
        assert job_after is not None
        assert job_after.status == JobStatus.FAILED
        assert job_after.error_code == "export_size_exceeded"
