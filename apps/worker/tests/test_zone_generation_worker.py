# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import os
import uuid
from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pyproj
import pytest
from geoalchemy2 import Geometry
from rasterio.crs import CRS
from rasterio.io import MemoryFile
from rasterio.transform import from_origin
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause

from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.adapters.storage import StorageAdapter, StorageHealth, StoredObjectInfo
from loamgrid_core.config import Settings
from loamgrid_core.db import create_db_engine, create_session_factory
from loamgrid_core.models.auth import AuditEvent, AuthSession, EmailToken, User
from loamgrid_core.models.farms import Farm, FarmMembership, FarmQuota
from loamgrid_core.models.infra import Job, JobStatus, ProviderCache, ProviderCircuit, ProviderRateWindow
from loamgrid_core.models.parcels import CropPreset, Parcel, ParcelStatus, Season
from loamgrid_core.models.satellite import (
    IndexSummary,
    RasterAsset,
    RasterAssetKind,
    SatelliteScene,
    SatelliteSceneStatus,
    SpectralIndexCode,
)
from loamgrid_core.models.zones import ManagementZone, ZoneClusteringMethod, ZoneMap, ZoneMapStatus
from loamgrid_core.security import hash_password
from loamgrid_worker.handlers.zone_generation import handle_zones_generate_map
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

    def presign_get(self, key: str, expires_in: int = 300, download_filename: str | None = None) -> str:
        _ = download_filename
        return f"http://localhost:8333/{key}?exp={expires_in}"

    def health_check(self) -> StorageHealth:
        return StorageHealth(
            healthy=True,
            bucket="loamgrid-test",
            internal_endpoint="http://localhost:8333",
            public_endpoint="http://localhost:8333",
            detail="ok",
        )


@pytest.fixture()
def zone_worker_db() -> Generator[tuple[sessionmaker[Session], Settings], None, None]:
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
        SatelliteScene.__table__,
        RasterAsset.__table__,
        IndexSummary.__table__,
        ZoneMap.__table__,
        ManagementZone.__table__,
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


def _make_cog_bytes(array: np.ndarray, *, origin_x: float = 685000.0, origin_y: float = 2468000.0) -> bytes:
    crs = CRS.from_epsg(32642)
    transform = from_origin(origin_x, origin_y, 10.0, 10.0)
    height, width = array.shape
    with MemoryFile() as memfile:
        with memfile.open(
            driver="GTiff",
            height=height,
            width=width,
            count=1,
            dtype="float32",
            crs=crs,
            transform=transform,
            nodata=-9999.0,
        ) as dst:
            dst.write(array.astype(np.float32), 1)
        return bytes(memfile.read())


def _seed_parcel_with_scenes(
    session_factory: sessionmaker[Session],
    storage: InMemoryStorage,
    *,
    ready_count: int,
    cloudy_count: int = 0,
    index_codes: list[str] | None = None,
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    codes = index_codes or ["ndvi"]
    crs = CRS.from_epsg(32642)
    origin_x, origin_y = 685000.0, 2468000.0
    to_wgs84 = pyproj.Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    ring_utm = [
        (origin_x, origin_y - 180.0),
        (origin_x + 180.0, origin_y - 180.0),
        (origin_x + 180.0, origin_y),
        (origin_x, origin_y),
        (origin_x, origin_y - 180.0),
    ]
    ring_wgs = [to_wgs84.transform(x, y) for x, y in ring_utm]
    wkt_poly = "SRID=4326;POLYGON((" + ",".join(f"{lon:.6f} {lat:.6f}" for lon, lat in ring_wgs) + "))"
    c_lon, c_lat = to_wgs84.transform(origin_x + 90.0, origin_y - 90.0)
    wkt_pt = f"SRID=4326;POINT({c_lon:.6f} {c_lat:.6f})"

    arr_ndvi = np.full((18, 18), np.float32(0.22), dtype=np.float32)
    arr_ndvi[6:12, :] = np.float32(0.50)
    arr_ndvi[12:18, :] = np.float32(0.78)
    arr_ndvi += np.linspace(-0.008, 0.008, 18, dtype=np.float32)[None, :]

    arr_ndmi = np.full((18, 18), np.float32(-0.05), dtype=np.float32)
    arr_ndmi[6:12, :] = np.float32(0.18)
    arr_ndmi[12:18, :] = np.float32(0.38)
    arr_ndmi += np.linspace(-0.006, 0.006, 18, dtype=np.float32)[None, :]

    with session_factory() as db:
        user = User(
            email=f"zm-worker-{uuid.uuid4().hex[:6]}@example.org",
            password_hash=hash_password("ZoneWorker2026!"),
            display_name="Zone Worker",
            is_active=True,
            email_verified_at=datetime.now(UTC),
        )
        db.add(user)
        db.flush()

        farm = Farm(
            name="Zone Worker Farm",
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
            parcel_code="P-001",
            name="Zone Block",
            boundary=wkt_poly,
            area_ha=3.24,  # 180m x 180m = 3.24 ha
            perimeter_m=720.0,
            perimeter_crs_epsg=32642,
            centroid=wkt_pt,
            status=ParcelStatus.ACTIVE,
            created_by_user_id=user.id,
        )
        db.add(parcel)
        db.flush()

        base_dt = datetime(2026, 12, 1, 5, 30, tzinfo=UTC)
        for i in range(ready_count):
            stac_id = f"S2A_READY_{i}"
            scene = SatelliteScene(
                parcel_id=parcel.id,
                farm_id=farm.id,
                stac_item_id=stac_id,
                acquired_at=base_dt + timedelta(days=i * 5),
                valid_pixel_fraction=0.95,
                cloud_shadow_fraction=0.05,
                nodata_fraction=0.0,
                status=SatelliteSceneStatus.READY,
                retrieved_at=base_dt + timedelta(days=i * 5, hours=1),
            )
            db.add(scene)
            db.flush()
            for code in codes:
                arr = arr_ndmi if code == "ndmi" else arr_ndvi
                cog_bytes = _make_cog_bytes(arr, origin_x=origin_x, origin_y=origin_y)
                key = f"satellite/{farm.id}/{parcel.id}/{stac_id}/{code}.tif"
                storage.put_bytes(key, cog_bytes, content_type="image/tiff")
                db.add(
                    RasterAsset(
                        scene_id=scene.id,
                        parcel_id=parcel.id,
                        farm_id=farm.id,
                        index_code=SpectralIndexCode(code),
                        asset_kind=RasterAssetKind.COG_FLOAT32,
                        object_key=key,
                        mime_type="image/tiff",
                        byte_size=len(cog_bytes),
                        sha256_checksum="a" * 64,
                        crs_epsg=32642,
                        native_resolution_m=20 if code in ("ndmi", "ndre") else 10,
                        output_resolution_m=10,
                        resampling_method="bilinear" if code in ("ndmi", "ndre") else "native_10m",
                        bounds_wgs84=[ring_wgs[0][0], ring_wgs[0][1], ring_wgs[1][0], ring_wgs[2][1]],
                        width_px=18,
                        height_px=18,
                        nodata_value=-9999.0,
                    )
                )

        for j in range(cloudy_count):
            stac_id = f"S2B_CLOUDY_{j}"
            db.add(
                SatelliteScene(
                    parcel_id=parcel.id,
                    farm_id=farm.id,
                    stac_item_id=stac_id,
                    acquired_at=base_dt + timedelta(days=30 + j * 5),
                    valid_pixel_fraction=0.18,
                    cloud_shadow_fraction=0.82,
                    nodata_fraction=0.0,
                    status=SatelliteSceneStatus.UNAVAILABLE_CLOUDY,
                    unavailable_reason="Cloudy scene",
                    retrieved_at=base_dt + timedelta(days=30 + j * 5, hours=1),
                )
            )

        zone_map = ZoneMap(
            farm_id=farm.id,
            parcel_id=parcel.id,
            title="Test Zone Map",
            status=ZoneMapStatus.QUEUED,
            clustering_method=ZoneClusteringMethod.KMEANS_QUANTILE_SEEDED,
            target_zone_count=3,
            index_codes_json=codes,
            start_date=date(2026, 11, 1),
            end_date=date(2026, 12, 31),
            created_by_user_id=user.id,
        )
        db.add(zone_map)
        db.flush()

        dispatcher = JobDispatcher()
        job = dispatcher.enqueue(
            db,
            job_type="zones.generate_map",
            payload={"zone_map_id": str(zone_map.id)},
            farm_id=farm.id,
            resource_type="zone_map",
            resource_id=zone_map.id,
        )
        zone_map.job_id = job.id
        db.commit()
        return farm.id, parcel.id, zone_map.id


def test_worker_drains_zone_generation_and_persists_zones(
    zone_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = zone_worker_db
    storage = InMemoryStorage()
    _farm_id, parcel_id, zone_map_id = _seed_parcel_with_scenes(
        session_factory,
        storage,
        ready_count=3,
        cloudy_count=1,
        index_codes=["ndvi", "ndmi"],
    )

    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=storage, session_factory=session_factory),
    )
    processed = runner.drain(max_jobs=5)
    assert processed == 1

    with session_factory() as db:
        zm = db.get(ZoneMap, zone_map_id)
        assert zm is not None
        assert zm.status == ZoneMapStatus.READY
        assert zm.actual_zone_count == 3
        assert zm.source_scene_count == 3
        assert zm.effective_native_resolution_m == 20
        assert zm.resampling_method == "bilinear"

        zones = list(
            db.execute(
                select(ManagementZone)
                .where(ManagementZone.zone_map_id == zone_map_id)
                .order_by(ManagementZone.zone_rank.asc())
            )
            .scalars()
            .all()
        )
        assert len(zones) == 3
        assert [z.zone_code for z in zones] == ["Z1", "Z2", "Z3"]
        total_area = sum(z.area_ha for z in zones)
        parcel = db.get(Parcel, parcel_id)
        assert parcel is not None
        assert total_area == pytest.approx(parcel.area_ha, rel=0.03)
        assert sum(z.area_pct for z in zones) == pytest.approx(100.0, abs=0.05)


def test_worker_gates_under_three_ready_scenes_to_insufficient_inputs(
    zone_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = zone_worker_db
    storage = InMemoryStorage()
    _farm_id, _parcel_id, zone_map_id = _seed_parcel_with_scenes(
        session_factory,
        storage,
        ready_count=2,
        cloudy_count=2,
        index_codes=["ndvi"],
    )

    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=storage, session_factory=session_factory),
    )
    processed = runner.drain(max_jobs=5)
    assert processed == 1

    with session_factory() as db:
        zm = db.get(ZoneMap, zone_map_id)
        assert zm is not None
        assert zm.status == ZoneMapStatus.INSUFFICIENT_INPUTS
        assert zm.actual_zone_count == 0
        assert zm.source_scene_count == 2
        assert zm.status_reason is not None
        assert "at least 3 passes" in zm.status_reason

        job = db.get(Job, zm.job_id)
        assert job is not None
        assert job.status == JobStatus.SUCCEEDED
        assert job.result is not None
        assert job.result["status"] == "insufficient_inputs"


def test_worker_flat_variance_marks_insufficient_inputs_without_retry(
    zone_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = zone_worker_db
    storage = InMemoryStorage()
    farm_id, parcel_id, zone_map_id = _seed_parcel_with_scenes(
        session_factory,
        storage,
        ready_count=3,
        cloudy_count=0,
        index_codes=["ndvi"],
    )

    # Overwrite all 3 NDVI COGs with perfectly uniform flat values (zero variance)
    flat_arr = np.full((18, 18), np.float32(0.45), dtype=np.float32)
    flat_bytes = _make_cog_bytes(flat_arr)
    for key in list(storage.objects.keys()):
        storage.put_bytes(key, flat_bytes, content_type="image/tiff")

    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(
            settings=settings, storage_adapter=storage, session_factory=session_factory
        ),
    )
    processed = runner.drain(max_jobs=5)
    assert processed == 1

    with session_factory() as db:
        zm = db.get(ZoneMap, zone_map_id)
        assert zm is not None
        assert zm.status == ZoneMapStatus.INSUFFICIENT_INPUTS
        assert zm.actual_zone_count == 0
        assert zm.status_reason == (
            "Insufficient spectral variance across parcel to separate distinct management zones"
        )
        job = db.get(Job, zm.job_id)
        assert job is not None
        assert job.status == JobStatus.SUCCEEDED
        assert job.attempts == 1


def test_worker_mid_run_archive_race_exits_cleanly_with_zero_zones(
    zone_worker_db: tuple[sessionmaker[Session], Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_factory, settings = zone_worker_db
    storage = InMemoryStorage()
    _farm_id, _parcel_id, zone_map_id = _seed_parcel_with_scenes(
        session_factory,
        storage,
        ready_count=3,
        cloudy_count=0,
        index_codes=["ndvi"],
    )

    from loamgrid_worker.handlers import zone_generation as zg_mod

    original_cluster = zg_mod.cluster_and_vectorize_zones

    def _archive_mid_run(*args: object, **kwargs: object) -> object:
        res = original_cluster(*args, **kwargs)  # type: ignore[arg-type]
        with session_factory() as db:
            zm = db.get(ZoneMap, zone_map_id)
            assert zm is not None
            zm.archived_at = datetime.now(UTC)
            db.commit()
        return res

    monkeypatch.setattr(zg_mod, "cluster_and_vectorize_zones", _archive_mid_run)

    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(
            settings=settings, storage_adapter=storage, session_factory=session_factory
        ),
    )
    processed = runner.drain(max_jobs=5)
    assert processed == 1

    with session_factory() as db:
        zm = db.get(ZoneMap, zone_map_id)
        assert zm is not None
        assert zm.archived_at is not None
        assert zm.status != ZoneMapStatus.READY
        zones = list(
            db.execute(
                select(ManagementZone).where(ManagementZone.zone_map_id == zone_map_id)
            )
            .scalars()
            .all()
        )
        assert zones == []


def test_live_postgis_zone_clipping_and_st_union_when_integration_enabled() -> None:
    if os.environ.get("LOAMGRID_RUN_INTEGRATION") != "1":
        pytest.skip("Set LOAMGRID_RUN_INTEGRATION=1 with live PostGIS to run PostGIS zone clipping.")

    db_url = os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
    )
    engine = create_db_engine(db_url)
    session_factory = create_session_factory(engine)
    storage = InMemoryStorage()

    crs = CRS.from_epsg(32642)
    origin_x, origin_y = 685000.0, 2468000.0
    to_wgs84 = pyproj.Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    ring_utm = [
        (origin_x, origin_y - 180.0),
        (origin_x + 180.0, origin_y - 180.0),
        (origin_x + 180.0, origin_y),
        (origin_x, origin_y),
        (origin_x, origin_y - 180.0),
    ]
    ring_wgs = [to_wgs84.transform(x, y) for x, y in ring_utm]
    wkt_poly = "SRID=4326;POLYGON((" + ",".join(f"{lon:.6f} {lat:.6f}" for lon, lat in ring_wgs) + "))"
    c_lon, c_lat = to_wgs84.transform(origin_x + 90.0, origin_y - 90.0)
    wkt_pt = f"SRID=4326;POINT({c_lon:.6f} {c_lat:.6f})"

    arr_ndvi = np.full((18, 18), np.float32(0.22), dtype=np.float32)
    arr_ndvi[6:12, :] = np.float32(0.50)
    arr_ndvi[12:18, :] = np.float32(0.78)
    arr_ndvi += np.linspace(-0.008, 0.008, 18, dtype=np.float32)[None, :]

    created_user_id: uuid.UUID | None = None
    created_farm_id: uuid.UUID | None = None
    try:
        with session_factory() as db:
            user = User(
                email=f"pg-zone-{uuid.uuid4().hex[:8]}@example.org",
                password_hash=hash_password("PgZoneTest2026!"),
                display_name="PG Zone",
                is_active=True,
                email_verified_at=datetime.now(UTC),
            )
            db.add(user)
            db.flush()
            created_user_id = user.id

            farm = Farm(
                name="PG Zone Farm",
                country_code="IN",
                timezone="Asia/Kolkata",
                owner_user_id=user.id,
            )
            db.add(farm)
            db.flush()
            created_farm_id = farm.id

            parcel_area_row = db.execute(
                text("SELECT ST_Area(ST_GeomFromEWKT(:wkt)::geography) / 10000.0"),
                {"wkt": wkt_poly},
            ).scalar_one()

            parcel = Parcel(
                farm_id=farm.id,
                parcel_code="P-PG1",
                name="PG Block",
                boundary=wkt_poly,
                area_ha=float(parcel_area_row),
                perimeter_m=720.0,
                perimeter_crs_epsg=32642,
                centroid=wkt_pt,
                status=ParcelStatus.ACTIVE,
                created_by_user_id=user.id,
            )
            db.add(parcel)
            db.flush()

            base_dt = datetime(2026, 12, 1, 5, 30, tzinfo=UTC)
            for i in range(3):
                stac_id = f"S2A_PG_{uuid.uuid4().hex[:6]}_{i}"
                scene = SatelliteScene(
                    parcel_id=parcel.id,
                    farm_id=farm.id,
                    stac_item_id=stac_id,
                    acquired_at=base_dt + timedelta(days=i * 5),
                    valid_pixel_fraction=0.95,
                    cloud_shadow_fraction=0.05,
                    nodata_fraction=0.0,
                    status=SatelliteSceneStatus.READY,
                    retrieved_at=base_dt + timedelta(days=i * 5, hours=1),
                )
                db.add(scene)
                db.flush()
                cog_bytes = _make_cog_bytes(arr_ndvi, origin_x=origin_x, origin_y=origin_y)
                key = f"satellite/{farm.id}/{parcel.id}/{stac_id}/ndvi.tif"
                storage.put_bytes(key, cog_bytes, content_type="image/tiff")
                db.add(
                    RasterAsset(
                        scene_id=scene.id,
                        parcel_id=parcel.id,
                        farm_id=farm.id,
                        index_code=SpectralIndexCode.NDVI,
                        asset_kind=RasterAssetKind.COG_FLOAT32,
                        object_key=key,
                        mime_type="image/tiff",
                        byte_size=len(cog_bytes),
                        sha256_checksum="a" * 64,
                        crs_epsg=32642,
                        native_resolution_m=10,
                        output_resolution_m=10,
                        resampling_method="native_10m",
                        bounds_wgs84=[ring_wgs[0][0], ring_wgs[0][1], ring_wgs[1][0], ring_wgs[2][1]],
                        width_px=18,
                        height_px=18,
                        nodata_value=-9999.0,
                    )
                )

            zm = ZoneMap(
                farm_id=farm.id,
                parcel_id=parcel.id,
                title="PG Zone Map",
                status=ZoneMapStatus.QUEUED,
                target_zone_count=3,
                index_codes_json=["ndvi"],
                start_date=date(2026, 11, 1),
                end_date=date(2026, 12, 31),
                created_by_user_id=user.id,
            )
            db.add(zm)
            db.flush()

            job = JobDispatcher().enqueue(
                db,
                job_type="zones.generate_map",
                payload={"zone_map_id": str(zm.id)},
                farm_id=farm.id,
                resource_type="zone_map",
                resource_id=zm.id,
            )
            zm.job_id = job.id
            db.commit()
            zm_id = zm.id
            pid = parcel.id

        ctx = WorkerContext(
            settings=Settings(  # type: ignore[call-arg]
                _env_file=None,
                APP_ENV="local",
                DATABASE_URL=db_url,
                S3_INTERNAL_ENDPOINT_URL="http://localhost:8333",
                S3_PUBLIC_ENDPOINT_URL="http://localhost:8333",
                S3_ACCESS_KEY_ID="loamgrid_local_key",
                S3_SECRET_ACCESS_KEY="loamgrid_local_secret",
            ),
            storage_adapter=storage,
            session_factory=session_factory,
        )
        with session_factory() as db:
            job_row = db.execute(select(Job).where(Job.resource_id == zm_id)).scalar_one()
        res = handle_zones_generate_map(job_row, ctx)
        assert res["status"] == "ready"

        with session_factory() as db:
            rows = db.execute(
                text(
                    """
                    SELECT
                        z.zone_rank,
                        z.area_ha,
                        ST_IsValid(z.geometry) AS is_valid,
                        ST_CoveredBy(z.geometry, ST_Buffer(p.boundary, 1e-9)) AS inside_parcel
                    FROM management_zones z
                    JOIN parcels p ON p.id = z.parcel_id
                    WHERE z.zone_map_id = :zm_id
                    ORDER BY z.zone_rank
                    """
                ),
                {"zm_id": zm_id},
            ).mappings().all()
            assert len(rows) == 3
            for r in rows:
                assert bool(r["is_valid"]) is True
                assert bool(r["inside_parcel"]) is True
            parcel_obj = db.get(Parcel, pid)
            assert parcel_obj is not None
            assert sum(float(r["area_ha"]) for r in rows) == pytest.approx(parcel_obj.area_ha, rel=0.02)
    finally:
        if created_farm_id is not None:
            with session_factory() as db:
                farm_obj = db.get(Farm, created_farm_id)
                if farm_obj is not None:
                    db.delete(farm_obj)
                    db.commit()
        if created_user_id is not None:
            with session_factory() as db:
                user_obj = db.get(User, created_user_id)
                if user_obj is not None:
                    db.delete(user_obj)
                    db.commit()
        engine.dispose()
