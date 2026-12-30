# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hashlib
import io
import json
import uuid
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
import shapefile
from geoalchemy2 import Geometry
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause

from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.adapters.storage import StorageAdapter, StorageHealth, StoredObjectInfo
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import AuditEvent, AuthSession, EmailToken, User
from loamgrid_core.models.exports import ResearchExport
from loamgrid_core.models.farms import Farm, FarmMembership, FarmQuota
from loamgrid_core.models.infra import Job, JobStatus
from loamgrid_core.models.operations import InputCatalogItem, InventoryLot
from loamgrid_core.models.parcels import CropPreset, FarmFeature, Parcel, ParcelStatus, Season
from loamgrid_core.models.satellite import IndexSummary, RasterAsset, SatelliteScene
from loamgrid_core.models.scouting import Attachment, FieldEvent
from loamgrid_core.models.vra import (
    VraExportFormat,
    VraOperationType,
    VraPrescription,
    VraPrescriptionStatus,
    VraRateUnit,
    VraZoneRate,
)
from loamgrid_core.models.zones import (
    ManagementZone,
    ZoneClusteringMethod,
    ZoneMap,
    ZoneMapStatus,
)
from loamgrid_core.providers.maintenance import (
    prune_expired_vra_exports,
    sweep_orphaned_vra_objects,
)
from loamgrid_core.security import hash_password
from loamgrid_worker.raster.vra_shapefile import (
    ShapefileZoneRecord,
    _ring_signed_area,
    build_vra_shapefile_zip,
    ensure_esrifile_winding,
    truncate_utf8_bytes,
)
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


class InMemoryStorage(StorageAdapter):
    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str, datetime]] = {}

    def ensure_bucket(self) -> None:
        return None

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        self.objects[key] = (data, content_type, datetime.now(UTC))
        return key

    def get_bytes(self, key: str) -> bytes:
        return self.objects[key][0]

    def head_object(self, key: str) -> dict[str, object] | None:
        item = self.objects.get(key)
        return {"content_length": len(item[0])} if item else None

    def get_byte_range(self, key: str, num_bytes: int = 32) -> bytes:
        return self.objects[key][0][:num_bytes]

    def delete_object(self, key: str) -> None:
        self.objects.pop(key, None)

    def list_objects(self, prefix: str = "") -> list[StoredObjectInfo]:
        return [
            StoredObjectInfo(key=k, byte_size=len(v[0]), last_modified=v[2])
            for k, v in self.objects.items()
            if k.startswith(prefix)
        ]

    def presign_put(
        self,
        key: str,
        content_type: str = "application/octet-stream",
        max_bytes: int | None = None,
        expires_in: int = 300,
    ) -> str:
        return f"https://storage.invalid/put/{key}"

    def presign_get(
        self,
        key: str,
        expires_in: int = 300,
        download_filename: str | None = None,
    ) -> str:
        return f"https://storage.invalid/get/{key}"

    def health_check(self) -> StorageHealth:
        return StorageHealth(
            healthy=True,
            bucket="test",
            internal_endpoint="http://localhost:8333",
            public_endpoint="http://localhost:8333",
            detail="ok",
        )


def _worker_settings() -> Settings:
    return Settings(
        APP_ENV="local",
        DATABASE_URL="postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
        S3_INTERNAL_ENDPOINT_URL="http://localhost:8333",
        S3_PUBLIC_ENDPOINT_URL="http://localhost:8333",
        S3_ACCESS_KEY_ID="test",
        S3_SECRET_ACCESS_KEY="test",
        EXPORT_RETENTION_DAYS=7,
    )


@pytest.fixture()
def worker_db() -> Generator[tuple[sessionmaker[Session], InMemoryStorage, Settings], None, None]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn: object, _rec: object) -> None:
        cursor = dbapi_conn.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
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

    tables = [
        User.__table__,
        AuthSession.__table__,
        EmailToken.__table__,
        AuditEvent.__table__,
        Farm.__table__,
        FarmMembership.__table__,
        FarmQuota.__table__,
        Job.__table__,
        CropPreset.__table__,
        Parcel.__table__,
        FarmFeature.__table__,
        Season.__table__,
        SatelliteScene.__table__,
        RasterAsset.__table__,
        IndexSummary.__table__,
        ResearchExport.__table__,
        FieldEvent.__table__,
        Attachment.__table__,
        InputCatalogItem.__table__,
        InventoryLot.__table__,
        ZoneMap.__table__,
        ManagementZone.__table__,
        VraPrescription.__table__,
        VraZoneRate.__table__,
    ]
    for tbl in tables:
        tbl.create(bind=engine)

    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    storage = InMemoryStorage()
    settings = _worker_settings()
    try:
        yield sf, storage, settings
    finally:
        engine.dispose()


def _seed_prescription(
    sf: sessionmaker[Session],
    *,
    max_storage_mb: int = 250,
    with_hole: bool = True,
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    now = datetime.now(UTC)
    with sf() as db:
        user = User(
            email=f"vra-worker-{uuid.uuid4().hex[:8]}@example.org",
            password_hash=hash_password("VraWorker2026!"),
            display_name="VRA Worker",
            is_active=True,
            email_verified_at=now,
        )
        db.add(user)
        db.flush()

        farm = Farm(
            name="Gujarat VRA Farm",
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
                max_storage_mb=max_storage_mb,
            )
        )
        parcel = Parcel(
            farm_id=farm.id,
            parcel_code="P-VRA-01",
            name="North Loam Block",
            boundary="SRID=4326;POLYGON((70.800 22.300, 70.810 22.300, 70.810 22.310, 70.800 22.310, 70.800 22.300))",
            area_ha=10.0,
            perimeter_m=4000.0,
            perimeter_crs_epsg=32642,
            centroid="SRID=4326;POINT(70.805 22.305)",
            status=ParcelStatus.ACTIVE,
        )
        db.add(parcel)
        db.flush()

        zm = ZoneMap(
            farm_id=farm.id,
            parcel_id=parcel.id,
            title="NDMI Canopy Water 2-Zone",
            status=ZoneMapStatus.READY,
            clustering_method=ZoneClusteringMethod.KMEANS_QUANTILE_SEEDED,
            target_zone_count=2,
            actual_zone_count=2,
            index_codes_json=["ndmi"],
            start_date=date(2026, 11, 1),
            end_date=date(2026, 12, 20),
            source_scene_count=4,
            source_scene_ids_json=[
                {
                    "scene_id": str(uuid.uuid4()),
                    "stac_item_id": "S2A_MSIL2A_20261215",
                    "acquired_at": "2026-12-15T05:30:00Z",
                    "valid_pixel_fraction": 0.94,
                }
            ],
            effective_native_resolution_m=20,
            output_resolution_m=10,
            resampling_method="bilinear",
            created_by_user_id=user.id,
            completed_at=now,
        )
        db.add(zm)
        db.flush()

        rx = VraPrescription(
            farm_id=farm.id,
            parcel_id=parcel.id,
            zone_map_id=zm.id,
            title="Urea Topdress 2026",
            product_name="Urea 46%",
            operation_type=VraOperationType.FERTILIZATION,
            rate_unit=VraRateUnit.KG_HA,
            default_out_of_zone_rate=Decimal("0.0000"),
            max_allowed_rate=Decimal("250.0000"),
            total_area_ha=Decimal("10.0000"),
            total_product_quantity=Decimal("1850.0000"),
            total_product_unit="kg",
            weighted_avg_rate=Decimal("185.0000"),
            effective_native_resolution_m=20,
            source_scene_count=4,
            status=VraPrescriptionStatus.APPROVED,
            export_format=VraExportFormat.BOTH,
            label_safety_acknowledged=True,
            approved_by_user_id=user.id,
            approved_at=now,
            created_by_user_id=user.id,
        )
        db.add(rx)
        db.flush()

        # Zone 1 with an interior hole ring (supplied in CCW/wrong order on purpose to verify worker re-winding!)
        if with_hole:
            z1_geom = (
                "SRID=4326;MULTIPOLYGON(((70.800 22.300, 70.806 22.300, 70.806 22.310, 70.800 22.310, 70.800 22.300),"
                "(70.802 22.302, 70.802 22.304, 70.804 22.304, 70.804 22.302, 70.802 22.302)))"
            )
        else:
            z1_geom = (
                "SRID=4326;MULTIPOLYGON(((70.800 22.300, 70.806 22.300, 70.806 22.310, 70.800 22.310, 70.800 22.300)))"
            )
        z2_geom = (
            "SRID=4326;MULTIPOLYGON(((70.806 22.300, 70.810 22.300, 70.810 22.310, 70.806 22.310, 70.806 22.300)))"
        )

        db.add(
            VraZoneRate(
                prescription_id=rx.id,
                zone_rank=1,
                zone_code="Z1",
                zone_label="Low NDMI",
                color_hex="#C96D4B",
                geometry=z1_geom,
                area_ha=Decimal("6.0000"),
                target_rate_per_ha=Decimal("220.0000"),
                zone_total_quantity=Decimal("1320.0000"),
                rationale="Increase N on low-vigor terrace",
            )
        )
        db.add(
            VraZoneRate(
                prescription_id=rx.id,
                zone_rank=2,
                zone_code="Z2",
                zone_label="High NDMI",
                color_hex="#155734",
                geometry=z2_geom,
                area_ha=Decimal("4.0000"),
                target_rate_per_ha=Decimal("132.5000"),
                zone_total_quantity=Decimal("530.0000"),
            )
        )
        db.flush()

        dispatcher = JobDispatcher()
        job, _ = dispatcher.enqueue_unique(
            db,
            job_type="export.vra_prescription",
            dedupe_key=f"vra:{rx.id}",
            farm_id=farm.id,
            resource_type="vra_prescription",
            resource_id=rx.id,
            triggered_by_user_id=user.id,
            payload={"prescription_id": str(rx.id)},
        )
        rx.job_id = job.id
        db.commit()
        return rx.id, job.id, farm.id


def test_worker_vra_export_pyshp_roundtrip_isoxml_and_expiry(
    worker_db: tuple[sessionmaker[Session], InMemoryStorage, Settings],
) -> None:
    sf, storage, settings = worker_db
    rx_id, job_id, _farm_id = _seed_prescription(sf, max_storage_mb=250, with_hole=True)

    runner = JobRunner(
        session_factory=sf,
        context=WorkerContext(settings=settings, storage_adapter=storage, session_factory=sf),
    )
    processed = runner.drain(max_jobs=10)
    assert processed == 1

    with sf() as db:
        job = db.get(Job, job_id)
        rx = db.get(VraPrescription, rx_id)
        assert job is not None and job.status == JobStatus.SUCCEEDED
        assert rx is not None and rx.status == VraPrescriptionStatus.READY
        assert rx.shapefile_object_key is not None
        assert rx.isoxml_object_key is not None
        assert rx.shapefile_byte_size > 0
        assert rx.isoxml_byte_size > 0

        shp_zip_bytes = storage.get_bytes(rx.shapefile_object_key)
        iso_zip_bytes = storage.get_bytes(rx.isoxml_object_key)
        assert hashlib.sha256(shp_zip_bytes).hexdigest() == rx.shapefile_sha256
        assert hashlib.sha256(iso_zip_bytes).hexdigest() == rx.isoxml_sha256

    # PyShp Round-Trip Readback (including CW exterior / CCW interior hole winding & <=10 char DBF)
    with zipfile.ZipFile(io.BytesIO(shp_zip_bytes), "r") as zf:
        names = set(zf.namelist())
        shp_name = next(n for n in names if n.endswith(".shp"))
        stem = shp_name[:-4]
        assert {
            f"{stem}.shp",
            f"{stem}.shx",
            f"{stem}.dbf",
            f"{stem}.prj",
            f"{stem}.cpg",
            "PRESCRIPTION_SUMMARY.txt",
            "provenance_manifest.json",
            "ATTRIBUTIONS.txt",
        }.issubset(names)
        assert "GEOGCS" in zf.read(f"{stem}.prj").decode("ascii")
        assert zf.read(f"{stem}.cpg").decode("ascii").strip() == "UTF-8"

        manifest = json.loads(zf.read("provenance_manifest.json").decode("utf-8"))
        assert manifest["source_zone_map"]["effective_native_resolution_m"] == 20
        assert "20 m native" in manifest["source_zone_map"]["resolution_disclosure"]
        assert any("Copernicus" in a["provider"] for a in manifest["attributions"])

        reader = shapefile.Reader(
            shp=io.BytesIO(zf.read(f"{stem}.shp")),
            shx=io.BytesIO(zf.read(f"{stem}.shx")),
            dbf=io.BytesIO(zf.read(f"{stem}.dbf")),
        )
        # Every DBF field name strictly <= 10 chars (excluding DeletionFlag)
        field_names = [f[0] for f in reader.fields[1:]]
        assert field_names == [
            "ZONE_ID",
            "ZONE_RANK",
            "ZONE_LBL",
            "RATE_HA",
            "RATE_UNIT",
            "AREA_HA",
            "TOT_QTY",
            "PROD_NAME",
        ]
        assert all(len(fn) <= 10 for fn in field_names)
        assert len(reader.shapes()) == 2

        rec0 = reader.record(0).as_dict()
        assert rec0["ZONE_ID"] == "Z1"
        assert float(rec0["RATE_HA"]) == pytest.approx(220.0)
        assert float(rec0["TOT_QTY"]) == pytest.approx(1320.0)
        assert rec0["RATE_UNIT"] == "kg/ha"

        shape0 = reader.shape(0)
        assert len(shape0.parts) == 2
        ext_ring = shape0.points[shape0.parts[0] : shape0.parts[1]]
        hole_ring = shape0.points[shape0.parts[1] :]
        # ESRI Shapefile: exterior CW (< 0), interior hole CCW (> 0)
        assert _ring_signed_area(ext_ring) < 0.0
        assert _ring_signed_area(hole_ring) > 0.0

    # ISOXML ZIP verification
    with zipfile.ZipFile(io.BytesIO(iso_zip_bytes), "r") as zf:
        assert "TASKDATA/TASKDATA.XML" in zf.namelist()
        root = ET.fromstring(zf.read("TASKDATA/TASKDATA.XML"))
        assert root.tag == "ISO11783_TaskData"
        assert root.find("./TSK/TZN[@A='1']/PDV").attrib["B"] == "22000"

    # Expiry pruning & orphan sweeping
    with sf() as db:
        rx = db.get(VraPrescription, rx_id)
        assert rx is not None
        rx.expires_at = datetime.now(UTC) - timedelta(minutes=5)
        db.commit()

        prune_res = prune_expired_vra_exports(db, storage)
        assert prune_res.expired_count == 1
        assert prune_res.deleted_objects == 2

        db.refresh(rx)
        assert rx.status == VraPrescriptionStatus.EXPIRED
        assert rx.shapefile_object_key is None
        assert rx.isoxml_object_key is None
        assert storage.list_objects(prefix="vra/") == []

        # Orphan sweep for aged unreferenced blobs
        orphan_key = "vra/orphan/stale.zip"
        storage.objects[orphan_key] = (
            b"stale",
            "application/zip",
            datetime.now(UTC) - timedelta(hours=30),
        )
        sweep_res = sweep_orphaned_vra_objects(db, storage, prefix="vra/", min_age_hours=24)
        assert sweep_res.deleted_objects == 1
        assert orphan_key not in storage.objects


def test_worker_vra_quota_breach_and_midrun_archive_rollback(
    worker_db: tuple[sessionmaker[Session], InMemoryStorage, Settings],
) -> None:
    sf, storage, settings = worker_db

    # 1. Quota breach (max_storage_mb=0) fails cleanly with zero S3 uploads
    rx_quota_id, job_quota_id, _ = _seed_prescription(sf, max_storage_mb=0, with_hole=False)
    runner = JobRunner(
        session_factory=sf,
        context=WorkerContext(settings=settings, storage_adapter=storage, session_factory=sf),
    )
    runner.drain(max_jobs=5)

    with sf() as db:
        job = db.get(Job, job_quota_id)
        rx = db.get(VraPrescription, rx_quota_id)
        assert job is not None and job.status == JobStatus.FAILED
        assert job.error_code == "storage_quota_exceeded"
        assert rx is not None and rx.status == VraPrescriptionStatus.FAILED
    assert storage.list_objects(prefix="vra/") == []

    # 2. Mid-run archive after 1st ZIP already uploaded -> rolls back BOTH S3 objects cleanly
    rx_arch_id, job_arch_id, _ = _seed_prescription(sf, max_storage_mb=250, with_hole=False)

    orig_put_bytes = storage.put_bytes
    upload_calls = 0

    def _archive_during_second_upload(
        key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> str:
        nonlocal upload_calls
        upload_calls += 1
        res = orig_put_bytes(key, data, content_type)
        if upload_calls == 2:
            with sf() as db:
                row = db.get(VraPrescription, rx_arch_id)
                if row is not None and row.archived_at is None:
                    row.archived_at = datetime.now(UTC)
                    db.commit()
        return res

    storage.put_bytes = _archive_during_second_upload  # type: ignore[method-assign]
    runner.drain(max_jobs=5)

    assert upload_calls == 2
    with sf() as db:
        job = db.get(Job, job_arch_id)
        assert job is not None and job.status == JobStatus.SUCCEEDED
        assert job.result is not None and job.result["status"] == "archived"
    assert storage.list_objects(prefix="vra/") == []


def test_shapefile_multipolygon_hole_winding_degenerate_skip_and_utf8_truncation() -> None:
    utf8_label = "યુરિયા — Urea 46% Résumé Very Long Product Name Beyond Forty Bytes"
    assert len(truncate_utf8_bytes(utf8_label, 40).encode("utf-8")) <= 40
    assert len(truncate_utf8_bytes(utf8_label, 16).encode("utf-8")) <= 16
    assert ensure_esrifile_winding([[70.8, 22.3], [70.81, 22.3]], is_hole=False) == []

    # 2-part MultiPolygon: part 1 (CCW exterior + CW hole — both reversed!) + part 2 (unclosed CCW exterior)
    # plus a degenerate <4-vertex hole ring that must be skipped cleanly.
    multipoly = {
        "type": "MultiPolygon",
        "coordinates": [
            [
                [
                    [70.800, 22.300],
                    [70.805, 22.300],
                    [70.805, 22.305],
                    [70.800, 22.305],
                    [70.800, 22.300],
                ],
                [
                    [70.801, 22.301],
                    [70.801, 22.303],
                    [70.803, 22.303],
                    [70.803, 22.301],
                    [70.801, 22.301],
                ],
                [
                    [70.804, 22.304],
                    [70.8045, 22.304],
                ],
            ],
            [
                [
                    [70.807, 22.300],
                    [70.810, 22.300],
                    [70.810, 22.305],
                    [70.807, 22.305],
                ]
            ],
        ],
    }
    zip_bytes = build_vra_shapefile_zip(
        stem="Very Long Parcel Stem ગુજરાતી Name Beyond Thirty Two Characters",
        product_name=utf8_label,
        rate_unit=VraRateUnit.KG_HA,
        zones=[
            ShapefileZoneRecord(
                zone_rank=1,
                zone_code="Z1-ગુજરાતી-LongCode",
                zone_label=utf8_label,
                target_rate_per_ha=Decimal("220.0000"),
                area_ha=Decimal("5.0000"),
                zone_total_quantity=Decimal("1100.0000"),
                geometry_geojson=multipoly,
            )
        ],
        summary_txt="Summary",
        manifest_json_bytes=b"{}",
        attributions_txt="Attributions",
    )

    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        shp_name = next(n for n in zf.namelist() if n.endswith(".shp"))
        stem = shp_name[:-4]
        assert stem.isascii() and len(stem) <= 32
        reader = shapefile.Reader(
            shp=io.BytesIO(zf.read(f"{stem}.shp")),
            shx=io.BytesIO(zf.read(f"{stem}.shx")),
            dbf=io.BytesIO(zf.read(f"{stem}.dbf")),
            encoding="utf-8",
        )
        field_names = [f[0] for f in reader.fields[1:]]
        assert all(fn.isascii() and fn.isupper() and len(fn) <= 10 for fn in field_names)

        rec = reader.record(0).as_dict()
        assert len(rec["ZONE_ID"].encode("utf-8")) <= 16
        assert len(rec["ZONE_LBL"].encode("utf-8")) <= 40
        assert len(rec["PROD_NAME"].encode("utf-8")) <= 40
        assert "યુરિયા" in rec["PROD_NAME"]

        shape = reader.shape(0)
        assert len(shape.parts) == 3
        part0_ext = shape.points[shape.parts[0] : shape.parts[1]]
        part0_hole = shape.points[shape.parts[1] : shape.parts[2]]
        part1_ext = shape.points[shape.parts[2] :]
        assert _ring_signed_area(part0_ext) < 0.0
        assert _ring_signed_area(part0_hole) > 0.0
        assert _ring_signed_area(part1_ext) < 0.0
        assert part1_ext[0] == part1_ext[-1]
