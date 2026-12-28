# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import csv
import io
import json
import uuid
import zipfile
from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from geoalchemy2 import Geometry, WKTElement
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause
from test_research_export_worker import InMemoryExportStorage

from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.config import Settings
from loamgrid_core.exports import ALL_EXPORT_DOMAINS, DEFAULT_EXPORT_DOMAINS
from loamgrid_core.models.advisories import Advisory, AdvisorySeverity, AdvisoryStatus
from loamgrid_core.models.auth import AuditEvent, AuthSession, EmailToken, User
from loamgrid_core.models.exports import ExportFormat, ExportStatus, ResearchExport
from loamgrid_core.models.farms import Farm, FarmMembership, FarmQuota
from loamgrid_core.models.infra import (
    Job,
    ProviderCache,
    ProviderCircuit,
    ProviderRateWindow,
)
from loamgrid_core.models.operations import (
    ApplicationLog,
    CostCategory,
    CostEntry,
    HarvestRecord,
    InputCatalogItem,
    InputCategory,
    InventoryLot,
    MeasurementUnit,
    OperationType,
)
from loamgrid_core.models.parcels import CropPreset, FarmFeature, Parcel, ParcelStatus, Season
from loamgrid_core.models.research import CalibrationSource, ParcelCalibration
from loamgrid_core.models.satellite import IndexSummary, RasterAsset, SatelliteScene
from loamgrid_core.models.scouting import (
    Attachment,
    AttachmentStatus,
    FieldEvent,
    FieldEventCategory,
    FieldEventSeverity,
    LocationSource,
)
from loamgrid_core.models.soil import SoilEstimate, SoilLabResult, SoilSample
from loamgrid_core.models.telemetry import (
    Device,
    DeviceStatus,
    DeviceType,
    SensorDataKind,
    SensorMetricCode,
    SensorReading,
)
from loamgrid_core.models.weather import WaterBalance, WeatherRecord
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


@pytest.fixture()
def r2_export_db() -> Generator[tuple[sessionmaker[Session], Settings], None, None]:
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


def test_worker_release2_export_domains_across_geojson_csv_json(
    r2_export_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = r2_export_db
    now = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)

    with session_factory() as db:
        user = User(
            email="r2-export@example.org",
            password_hash=hash_password("R2Export2026!"),
            display_name="R2 Exporter",
            is_active=True,
            email_verified_at=now,
        )
        db.add(user)
        db.flush()

        farm = Farm(
            name="Release 2 Export Farm",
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
                max_parcel_area_ha=2500.0,
                max_total_area_ha=10000.0,
                max_daily_stac_jobs=20,
                max_storage_mb=250,
            )
        )

        parcel = Parcel(
            farm_id=farm.id,
            parcel_code="P-R2-1",
            name="R2 Benchmark Plot",
            boundary=WKTElement(
                "POLYGON((70.800 22.300,70.810 22.300,70.810 22.310,70.800 22.310,70.800 22.300))",
                srid=4326,
            ),
            centroid=WKTElement("POINT(70.805 22.305)", srid=4326),
            area_ha=12.0,
            perimeter_m=1400.0,
            perimeter_crs_epsg=32642,
            status=ParcelStatus.ACTIVE,
            created_by_user_id=user.id,
        )
        db.add(parcel)
        db.flush()

        # Active FieldEvent with one READY attachment (sha256) and one PENDING_UPLOAD staging attachment
        ev_active = FieldEvent(
            farm_id=farm.id,
            parcel_id=parcel.id,
            client_event_id=uuid.uuid4(),
            version=2,
            category=FieldEventCategory.PEST_DISEASE,
            severity=FieldEventSeverity.MODERATE,
            title="=HYPERLINK(\"http://bad\", \"Rust Check\")",
            notes="Verified rust lesion",
            location=WKTElement("POINT(70.804 22.304)", srid=4326),
            within_parcel_boundary=True,
            gps_accuracy_m=4.5,
            location_source=LocationSource.GPS_LIVE,
            observed_at=now - timedelta(hours=3),
            synced_at=now - timedelta(hours=3),
            created_by_user_id=user.id,
        )
        ev_archived = FieldEvent(
            farm_id=farm.id,
            parcel_id=parcel.id,
            client_event_id=uuid.uuid4(),
            version=1,
            category=FieldEventCategory.GENERAL_NOTE,
            severity=FieldEventSeverity.INFO,
            title="Archived scouting note",
            location=WKTElement("POINT(70.804 22.304)", srid=4326),
            within_parcel_boundary=True,
            location_source=LocationSource.MAP_PIN,
            observed_at=now - timedelta(hours=4),
            synced_at=now - timedelta(hours=4),
            archived_at=now,
        )
        db.add_all([ev_active, ev_archived])
        db.flush()

        db.add_all(
            [
                Attachment(
                    farm_id=farm.id,
                    parcel_id=parcel.id,
                    field_event_id=ev_active.id,
                    status=AttachmentStatus.READY,
                    original_filename="leaf.jpg",
                    declared_mime_type="image/jpeg",
                    verified_mime_type="image/jpeg",
                    staging_object_key="staging/secret/do_not_leak.jpg",
                    object_key=f"scouting/{farm.id}/ready/leaf.jpg",
                    sha256_checksum="a" * 64,
                    exif_stripped=True,
                ),
                Attachment(
                    farm_id=farm.id,
                    parcel_id=parcel.id,
                    field_event_id=ev_active.id,
                    status=AttachmentStatus.PENDING_UPLOAD,
                    original_filename="raw.jpg",
                    declared_mime_type="image/jpeg",
                    staging_object_key="staging/pending/secret_raw.jpg",
                    sha256_checksum="b" * 64,
                ),
            ]
        )

        item = InputCatalogItem(
            farm_id=farm.id,
            name="Urea 46-0-0",
            category=InputCategory.FERTILIZER,
            unit=MeasurementUnit.KG,
        )
        db.add(item)
        db.flush()
        lot = InventoryLot(
            farm_id=farm.id,
            input_item_id=item.id,
            batch_code="UREA-26-A",
            quantity_initial=Decimal("500.0000"),
            quantity_remaining=Decimal("300.0000"),
            unit_cost=Decimal("0.4500"),
            currency_code="USD",
            purchased_at=date(2026, 11, 1),
        )
        db.add(lot)
        db.flush()

        app_log = ApplicationLog(
            farm_id=farm.id,
            parcel_id=parcel.id,
            operation_type=OperationType.FERTILIZATION,
            input_item_id=item.id,
            inventory_lot_id=lot.id,
            applied_at=now - timedelta(days=2),
            applied_local_date=date(2026, 12, 20),
            quantity_total=Decimal("200.0000"),
            unit=MeasurementUnit.KG,
            area_treated_ha=Decimal("10.0000"),
            rate_per_ha=Decimal("20.0000"),
            earliest_safe_harvest_date=date(2026, 12, 27),
        )
        db.add(app_log)
        db.flush()

        db.add_all(
            [
                CostEntry(
                    farm_id=farm.id,
                    parcel_id=parcel.id,
                    application_log_id=app_log.id,
                    category=CostCategory.FERTILIZER,
                    description="=CMD|' /C calc'!A0",
                    incurred_on=date(2026, 12, 20),
                    amount=Decimal("1234.56"),
                    currency_code="INR",
                    auto_generated=True,
                ),
                CostEntry(
                    farm_id=farm.id,
                    parcel_id=parcel.id,
                    category=CostCategory.OTHER,
                    description="Archived cost",
                    incurred_on=date(2026, 12, 20),
                    amount=Decimal("99.99"),
                    currency_code="USD",
                    archived_at=now,
                ),
            ]
        )

        db.add(
            HarvestRecord(
                farm_id=farm.id,
                parcel_id=parcel.id,
                harvested_at=date(2026, 12, 21),
                crop_name="Winter Wheat",
                harvested_area_ha=Decimal("10.0000"),
                gross_quantity_kg=Decimal("45000.00"),
                yield_t_ha=Decimal("4.5000"),
                sale_price_per_kg=Decimal("0.3200"),
                gross_revenue=Decimal("14400.00"),
                currency_code="USD",
                phi_warning_flag=True,
            )
        )

        db.add(
            Advisory(
                farm_id=farm.id,
                parcel_id=parcel.id,
                rule_code="ndmi_drop",
                fingerprint=f"ndmi_drop:{parcel.id}",
                severity=AdvisorySeverity.HIGH,
                status=AdvisoryStatus.OPEN,
                epistemic_badge="ESTIMATED",
                data_kind="satellite_derived",
                title="Canopy water drop on R2 Plot",
                summary="NDMI shifted by -0.16",
                recommended_action="Inspect lateral drip pressure",
                thresholds_json={"ndmi_delta": -0.15},
                evidence_json={"stac_item_id": "S2_001"},
                advisory_boundary_note="Decision-support only.",
                first_detected_at=now - timedelta(days=1),
                last_evaluated_at=now,
            )
        )

        db.add(
            ParcelCalibration(
                farm_id=farm.id,
                parcel_id=parcel.id,
                calibration_source=CalibrationSource.LAB_CALIBRATED,
                taw_mm=155.0,
                kc_mid_override=1.22,
                rationale="Calibrated from core bulk density",
                is_active=True,
                created_by_user_id=user.id,
            )
        )
        db.commit()
        user_id = user.id
        farm_id = farm.id
        parcel_id = parcel.id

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

    r2_domains = [
        "parcels",
        "field_events",
        "application_logs",
        "cost_entries",
        "harvest_records",
        "advisories",
        "parcel_calibrations",
    ]
    assert set(r2_domains).issubset(set(ALL_EXPORT_DOMAINS))
    assert set(r2_domains).issubset(set(DEFAULT_EXPORT_DOMAINS))

    exp_ids: dict[ExportFormat, uuid.UUID] = {}
    with session_factory() as db:
        for fmt in (ExportFormat.GEOJSON, ExportFormat.CSV, ExportFormat.JSON):
            exp = ResearchExport(
                farm_id=farm_id,
                requested_by_user_id=user_id,
                format=fmt,
                status=ExportStatus.QUEUED,
                title=f"R2 {fmt.value}",
                domains_json=r2_domains,
                filters_json={
                    "parcel_ids": [str(parcel_id)],
                    "include_farm_features": False,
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
            )
            exp.job_id = job.id
            exp_ids[fmt] = exp.id
        db.commit()

    assert runner.drain(max_jobs=10) == 3

    with session_factory() as db:
        # GeoJSON verification
        gj_row = db.get(ResearchExport, exp_ids[ExportFormat.GEOJSON])
        assert gj_row is not None and gj_row.object_key is not None
        gj_text = storage.get_bytes(gj_row.object_key).decode("utf-8")
        assert "staging/" not in gj_text
        gj = json.loads(gj_text)
        parcel_feats = [f for f in gj["features"] if f["properties"]["feature_kind"] == "parcel"]
        event_feats = [f for f in gj["features"] if f["properties"]["feature_kind"] == "field_event"]
        assert len(parcel_feats) == 1
        assert parcel_feats[0]["properties"]["active_calibration"]["taw_mm"] == 155.0
        assert len(event_feats) == 1
        assert event_feats[0]["geometry"]["type"] == "Point"
        assert event_feats[0]["properties"]["data_kind"] == "field_observation"
        assert event_feats[0]["properties"]["ready_attachment_count"] == 1
        assert event_feats[0]["properties"]["ready_attachment_sha256s"] == ["a" * 64]

        # CSV ZIP verification
        csv_row = db.get(ResearchExport, exp_ids[ExportFormat.CSV])
        assert csv_row is not None and csv_row.object_key is not None
        csv_bytes = storage.get_bytes(csv_row.object_key)
        with zipfile.ZipFile(io.BytesIO(csv_bytes), "r") as zf:
            names = set(zf.namelist())
            for expected_csv in (
                "field_events.csv",
                "application_logs.csv",
                "cost_entries.csv",
                "harvest_records.csv",
                "advisories.csv",
                "parcel_calibrations.csv",
            ):
                assert expected_csv in names
            assert "sensor_readings_simulated.csv" not in names

            fe_text = zf.read("field_events.csv").decode("utf-8")
            assert "staging/" not in fe_text
            fe_rows = list(csv.DictReader(io.StringIO(fe_text)))
            assert len(fe_rows) == 1
            assert fe_rows[0]["title"].startswith("'=")
            assert fe_rows[0]["ready_attachment_count"] == "1"

            cost_rows = list(csv.DictReader(io.StringIO(zf.read("cost_entries.csv").decode("utf-8"))))
            assert len(cost_rows) == 1  # archived cost excluded
            assert cost_rows[0]["amount"] == "1234.56"
            assert cost_rows[0]["currency_code"] == "INR"
            assert cost_rows[0]["description"].startswith("'=")

            cal_rows = list(
                csv.DictReader(io.StringIO(zf.read("parcel_calibrations.csv").decode("utf-8")))
            )
            assert len(cal_rows) == 1
            assert cal_rows[0]["taw_mm"] == "155.0"

        # JSON verification
        json_row = db.get(ResearchExport, exp_ids[ExportFormat.JSON])
        assert json_row is not None and json_row.object_key is not None
        doc_text = storage.get_bytes(json_row.object_key).decode("utf-8")
        assert "staging/" not in doc_text
        doc = json.loads(doc_text)
        assert "sensor_readings_simulated" not in doc
        assert len(doc["field_events"]) == 1
        assert len(doc["application_logs"]) == 1
        assert len(doc["cost_entries"]) == 1
        assert len(doc["harvest_records"]) == 1
        assert len(doc["advisories"]) == 1
        assert len(doc["parcel_calibrations"]) == 1


def test_release2_export_formula_safety_zero_staging_leak_and_water_balance_calibration_manifest(
    r2_export_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = r2_export_db
    now = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)

    with session_factory() as db:
        user = User(
            email="r2-safety@example.org",
            password_hash=hash_password("R2Safety2026!"),
            display_name="R2 Safety",
            is_active=True,
            email_verified_at=now,
        )
        db.add(user)
        db.flush()

        farm = Farm(
            name="Safety Export Farm",
            country_code="IN",
            timezone="Asia/Kolkata",
            owner_user_id=user.id,
        )
        db.add(farm)
        db.flush()

        parcel = Parcel(
            farm_id=farm.id,
            parcel_code="P-SAFE-1",
            name="Safety Plot",
            boundary=WKTElement(
                "POLYGON((70.800 22.300,70.810 22.300,70.810 22.310,70.800 22.310,70.800 22.300))",
                srid=4326,
            ),
            centroid=WKTElement("POINT(70.805 22.305)", srid=4326),
            area_ha=10.0,
            perimeter_m=1260.0,
            perimeter_crs_epsg=32642,
            status=ParcelStatus.ACTIVE,
            created_by_user_id=user.id,
        )
        db.add(parcel)
        db.flush()

        # Formula injection across field_events.notes, advisories.title, parcel_calibrations.rationale
        ev = FieldEvent(
            farm_id=farm.id,
            parcel_id=parcel.id,
            client_event_id=uuid.uuid4(),
            version=1,
            category=FieldEventCategory.SCOUTING,
            severity=FieldEventSeverity.MODERATE,
            title="Check plot",
            notes="=SUM(1,2)",
            location=WKTElement("POINT(70.805 22.305)", srid=4326),
            within_parcel_boundary=True,
            location_source=LocationSource.GPS_LIVE,
            observed_at=now,
            synced_at=now,
        )
        db.add(ev)
        db.flush()
        db.add(
            Attachment(
                farm_id=farm.id,
                parcel_id=parcel.id,
                field_event_id=ev.id,
                status=AttachmentStatus.PENDING_UPLOAD,
                original_filename="pending.jpg",
                declared_mime_type="image/jpeg",
                staging_object_key="staging/pending/secret_do_not_export.jpg",
            )
        )
        db.add(
            Advisory(
                farm_id=farm.id,
                parcel_id=parcel.id,
                rule_code="water_deficit_inspect",
                fingerprint=f"wd:{parcel.id}",
                severity=AdvisorySeverity.HIGH,
                status=AdvisoryStatus.OPEN,
                epistemic_badge="ESTIMATED",
                data_kind="reanalysis",
                title="=SUM(1,2)",
                summary="High deficit",
                recommended_action="Inspect",
                thresholds_json={"threshold": 75},
                evidence_json={"note": "=SUM(1,2)"},
                advisory_boundary_note="Decision support only.",
                first_detected_at=now,
                last_evaluated_at=now,
            )
        )
        cal = ParcelCalibration(
            farm_id=farm.id,
            parcel_id=parcel.id,
            calibration_source=CalibrationSource.LAB_CALIBRATED,
            taw_mm=165.0,
            kc_mid_override=1.24,
            rationale="=SUM(1,2)",
            is_active=True,
            created_by_user_id=user.id,
        )
        db.add(cal)

        # SYNTHETIC sensor reading that must NEVER appear when include_simulated_telemetry=False
        sim_dev = Device(
            farm_id=farm.id,
            parcel_id=parcel.id,
            device_code="VSIM-LEAK-CHECK",
            name="Virtual Node",
            device_type=DeviceType.VIRTUAL_NODE,
            location=WKTElement("POINT(70.805 22.305)", srid=4326),
            is_virtual=True,
            status=DeviceStatus.ACTIVE,
        )
        db.add(sim_dev)
        db.flush()
        db.add(
            SensorReading(
                device_id=sim_dev.id,
                farm_id=farm.id,
                parcel_id=parcel.id,
                data_kind=SensorDataKind.SIMULATED,
                metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
                value=15.0,
                unit="%",
                observed_at=now,
                ingested_at=now,
                source_tag="virtual_simulator",
                scenario_name="drought",
            )
        )
        db.commit()
        user_id = user.id
        farm_id = farm.id
        parcel_id = parcel.id
        cal_id = str(cal.id)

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

    # Note: water_balance requested WITHOUT parcel_calibrations in domains!
    domains = ["water_balance", "field_events", "advisories", "parcel_calibrations"]
    domains_no_cal = ["water_balance", "field_events", "advisories"]

    with session_factory() as db:
        exp_full = ResearchExport(
            farm_id=farm_id,
            requested_by_user_id=user_id,
            format=ExportFormat.CSV,
            status=ExportStatus.QUEUED,
            title="Formula Safety Bundle",
            domains_json=domains,
            filters_json={
                "parcel_ids": [str(parcel_id)],
                "include_farm_features": False,
                "include_simulated_telemetry": False,
            },
        )
        exp_wb_only = ResearchExport(
            farm_id=farm_id,
            requested_by_user_id=user_id,
            format=ExportFormat.CSV,
            status=ExportStatus.QUEUED,
            title="WB Auto Calibration Manifest Bundle",
            domains_json=domains_no_cal,
            filters_json={
                "parcel_ids": [str(parcel_id)],
                "include_farm_features": False,
                "include_simulated_telemetry": False,
            },
        )
        db.add_all([exp_full, exp_wb_only])
        db.flush()
        for exp in (exp_full, exp_wb_only):
            j = dispatcher.enqueue(
                db,
                job_type="export.research_bundle",
                farm_id=farm_id,
                resource_type="research_export",
                resource_id=exp.id,
                payload={"export_id": str(exp.id)},
            )
            exp.job_id = j.id
        db.commit()
        exp_full_id = exp_full.id
        exp_wb_only_id = exp_wb_only.id

    assert runner.drain(max_jobs=10) == 2

    with session_factory() as db:
        row_full = db.get(ResearchExport, exp_full_id)
        assert row_full is not None and row_full.object_key is not None
        with zipfile.ZipFile(io.BytesIO(storage.get_bytes(row_full.object_key)), "r") as zf:
            assert "sensor_readings_simulated.csv" not in zf.namelist()
            for fname in zf.namelist():
                content = zf.read(fname).decode("utf-8")
                assert "staging/" not in content
                assert "SYNTHETIC" not in content or fname == "provenance_manifest.json" or fname == "ATTRIBUTIONS.txt"
                assert "VSIM-LEAK-CHECK" not in content

            fe_rows = list(csv.DictReader(io.StringIO(zf.read("field_events.csv").decode("utf-8"))))
            assert fe_rows[0]["notes"] == "'=SUM(1,2)"
            assert fe_rows[0]["ready_attachment_count"] == "0"

            adv_rows = list(csv.DictReader(io.StringIO(zf.read("advisories.csv").decode("utf-8"))))
            assert adv_rows[0]["title"] == "'=SUM(1,2)"

            cal_rows = list(csv.DictReader(io.StringIO(zf.read("parcel_calibrations.csv").decode("utf-8"))))
            assert cal_rows[0]["rationale"] == "'=SUM(1,2)"

        row_wb_only = db.get(ResearchExport, exp_wb_only_id)
        assert row_wb_only is not None and row_wb_only.object_key is not None
        with zipfile.ZipFile(io.BytesIO(storage.get_bytes(row_wb_only.object_key)), "r") as zf:
            manifest = json.loads(zf.read("provenance_manifest.json").decode("utf-8"))
            wb_cals = manifest["domains"]["water_balance"]["active_calibrations"]
            assert len(wb_cals) == 1
            assert wb_cals[0]["calibration_id"] == cal_id
            assert wb_cals[0]["taw_mm"] == 165.0
            assert wb_cals[0]["taw_source"] == "lab_calibrated"
            assert wb_cals[0]["kc_overrides"] == {"kc_mid": 1.24}
