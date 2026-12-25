# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import numpy as np
import pyproj
import pytest
import rasterio
from geoalchemy2 import Geometry
from rasterio.crs import CRS
from rasterio.transform import from_origin
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause

from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.adapters.storage import StorageAdapter, StorageHealth
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import AuditEvent, AuthSession, EmailToken, User
from loamgrid_core.models.farms import Farm, FarmMembership, FarmQuota
from loamgrid_core.models.infra import (
    CircuitState,
    Job,
    JobStatus,
    ProviderCache,
    ProviderCircuit,
    ProviderRateWindow,
)
from loamgrid_core.models.parcels import CropPreset, Parcel, ParcelStatus, Season
from loamgrid_core.models.satellite import (
    IndexSummary,
    RasterAsset,
    SatelliteScene,
    SatelliteSceneStatus,
)
from loamgrid_core.models.soil import SoilEstimate
from loamgrid_core.models.weather import WaterBalance, WeatherRecord
from loamgrid_core.security import hash_password
from loamgrid_worker.handlers.satellite_discovery import handle_enrichment_satellite_discovery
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


class InMemoryStorageAdapter(StorageAdapter):
    """In-memory StorageAdapter verifying worker uploads without SeaweedFS."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}

    def ensure_bucket(self) -> None:
        return None

    def put_bytes(
        self,
        key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> str:
        self.objects[key] = (data, content_type)
        return key

    def get_bytes(self, key: str) -> bytes:
        return self.objects[key][0]

    def delete_object(self, key: str) -> None:
        self.objects.pop(key, None)

    def presign_put(
        self,
        key: str,
        content_type: str = "application/octet-stream",
        expires_in: int = 300,
    ) -> str:
        return f"http://localhost:8333/{key}?exp={expires_in}&ct={content_type}"

    def presign_get(self, key: str, expires_in: int = 300) -> str:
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
def sat_worker_db() -> Generator[tuple[sessionmaker[Session], Settings], None, None]:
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
        WeatherRecord.__table__,
        WaterBalance.__table__,
        SoilEstimate.__table__,
        SatelliteScene.__table__,
        RasterAsset.__table__,
        IndexSummary.__table__,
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


def _create_parcel_utm_aligned(
    session_factory: sessionmaker[Session],
    *,
    max_storage_mb: int = 250,
) -> tuple[uuid.UUID, uuid.UUID, str]:
    crs = CRS.from_epsg(32642)
    origin_x, origin_y = 685000.0, 2468000.0
    to_wgs84 = pyproj.Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    ring_utm = [
        (origin_x + 20.0, origin_y - 180.0),
        (origin_x + 180.0, origin_y - 180.0),
        (origin_x + 180.0, origin_y - 20.0),
        (origin_x + 20.0, origin_y - 20.0),
        (origin_x + 20.0, origin_y - 180.0),
    ]
    ring_wgs = [to_wgs84.transform(x, y) for x, y in ring_utm]
    wkt_poly = "SRID=4326;POLYGON((" + ",".join(f"{lon:.6f} {lat:.6f}" for lon, lat in ring_wgs) + "))"
    c_lon, c_lat = to_wgs84.transform(origin_x + 100.0, origin_y - 100.0)
    wkt_pt = f"SRID=4326;POINT({c_lon:.6f} {c_lat:.6f})"

    with session_factory() as db:
        user = User(
            email=f"sat-worker-{uuid.uuid4().hex[:6]}@example.org",
            password_hash=hash_password("SatWorker2026!"),
            display_name="Sat Worker",
            is_active=True,
            email_verified_at=datetime.now(UTC),
        )
        db.add(user)
        db.flush()

        farm = Farm(
            name="Sat Worker Farm",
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
            parcel_code="P-001",
            name="Sat Block",
            boundary=wkt_poly,
            area_ha=2.56,
            perimeter_m=640.0,
            perimeter_crs_epsg=32642,
            centroid=wkt_pt,
            status=ParcelStatus.ACTIVE,
            created_by_user_id=user.id,
        )
        db.add(parcel)
        db.commit()
        return farm.id, parcel.id, wkt_poly


def _write_scene_geotiffs(base_dir: Path, *, cloudy: bool) -> dict[str, str]:
    base_dir.mkdir(parents=True, exist_ok=True)
    crs = CRS.from_epsg(32642)
    t10 = from_origin(685000.0, 2468000.0, 10.0, 10.0)
    t20 = from_origin(685000.0, 2468000.0, 20.0, 20.0)

    bands_10 = {
        "B02": np.full((20, 20), 1500, dtype=np.uint16),
        "B04": np.full((20, 20), 2000, dtype=np.uint16),
        "B08": np.full((20, 20), 5000, dtype=np.uint16),
    }
    bands_20 = {
        "B05": np.full((10, 10), 2500, dtype=np.uint16),
        "B11": np.full((10, 10), 3000, dtype=np.uint16),
    }
    scl = np.full((10, 10), 4, dtype=np.uint8)
    if cloudy:
        scl[1:8, :] = 9  # Cloud high across 70% of parcel

    hrefs: dict[str, str] = {}
    for name, arr in bands_10.items():
        p = base_dir / f"{name}.tif"
        with rasterio.open(
            p,
            "w",
            driver="GTiff",
            height=arr.shape[0],
            width=arr.shape[1],
            count=1,
            dtype=arr.dtype,
            crs=crs,
            transform=t10,
            nodata=0,
        ) as dst:
            dst.write(arr, 1)
        hrefs[name] = str(p)

    for name, arr in bands_20.items():
        p = base_dir / f"{name}.tif"
        with rasterio.open(
            p,
            "w",
            driver="GTiff",
            height=arr.shape[0],
            width=arr.shape[1],
            count=1,
            dtype=arr.dtype,
            crs=crs,
            transform=t20,
            nodata=0,
        ) as dst:
            dst.write(arr, 1)
        hrefs[name] = str(p)

    scl_p = base_dir / "SCL.tif"
    with rasterio.open(
        scl_p,
        "w",
        driver="GTiff",
        height=scl.shape[0],
        width=scl.shape[1],
        count=1,
        dtype=scl.dtype,
        crs=crs,
        transform=t20,
        nodata=0,
    ) as dst:
        dst.write(scl, 1)
    hrefs["SCL"] = str(scl_p)
    return hrefs


def _build_stac_item(item_id: str, dt_iso: str, hrefs: dict[str, str], cloud_pct: float) -> dict[str, object]:
    return {
        "id": item_id,
        "collection": "sentinel-2-l2a",
        "properties": {
            "datetime": dt_iso,
            "eo:cloud_cover": cloud_pct,
            "s2:processing_baseline": "05.11",
        },
        "assets": {
            band: {
                "href": href,
                "raster:bands": [{"scale": 0.0001, "offset": -0.1}],
            }
            for band, href in hrefs.items()
        },
    }


def test_satellite_worker_persists_ready_and_cloudy_scenes_via_mock_transport(
    sat_worker_db: tuple[sessionmaker[Session], Settings],
    tmp_path: Path,
) -> None:
    session_factory, settings = sat_worker_db
    farm_id, parcel_id, _ = _create_parcel_utm_aligned(session_factory)
    storage = InMemoryStorageAdapter()
    dispatcher = JobDispatcher()

    clear_hrefs = _write_scene_geotiffs(tmp_path / "clear", cloudy=False)
    cloudy_hrefs = _write_scene_geotiffs(tmp_path / "cloudy", cloudy=True)

    stac_calls = {"search": 0}

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/stac/v1/search"):
            stac_calls["search"] += 1
            payload = {
                "type": "FeatureCollection",
                "features": [
                    _build_stac_item(
                        "S2A_MSIL2A_20261220T053211_N0511_R105_T42QWF_20261220T084112",
                        "2026-12-20T05:32:11Z",
                        clear_hrefs,
                        8.0,
                    ),
                    _build_stac_item(
                        "S2B_MSIL2A_20261215T053209_N0511_R105_T42QWF_20261215T083000",
                        "2026-12-15T05:32:09Z",
                        cloudy_hrefs,
                        72.0,
                    ),
                ],
            }
            return httpx.Response(200, json=payload)
        return httpx.Response(404, json={"error": "unexpected_url"})

    transport = httpx.MockTransport(_handler)

    with session_factory() as db:
        job = dispatcher.enqueue(
            db,
            job_type="enrichment.satellite_discovery",
            provider="planetary_computer",
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_id,
            payload={"parcel_id": str(parcel_id), "farm_id": str(farm_id)},
        )
        db.commit()
        job_id = job.id

    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=storage),
        handlers={
            "enrichment.satellite_discovery": lambda j, c: handle_enrichment_satellite_discovery(
                j, c, stac_transport=transport
            )
        },
    )
    assert runner.drain(max_jobs=5) == 1
    assert stac_calls["search"] == 1

    with session_factory() as db:
        finished = db.get(Job, job_id)
        assert finished is not None
        assert finished.status == JobStatus.SUCCEEDED
        assert finished.result is not None
        assert finished.result["pipeline_phase"] == "phase_10_satellite_discovery"
        assert finished.result["scenes_discovered"] == 2
        assert finished.result["scenes_ready"] == 1
        assert finished.result["scenes_unavailable_cloudy"] == 1
        assert finished.result["storage_quota_reached"] is False
        assert finished.result["bytes_uploaded"] > 0

        scenes = list(
            db.execute(
                select(SatelliteScene)
                .where(SatelliteScene.parcel_id == parcel_id)
                .order_by(SatelliteScene.acquired_at.desc())
            )
            .scalars()
            .all()
        )
        assert len(scenes) == 2
        assert scenes[0].status == SatelliteSceneStatus.READY
        assert scenes[0].valid_pixel_fraction == pytest.approx(1.0, abs=1e-4)
        assert scenes[1].status == SatelliteSceneStatus.UNAVAILABLE_CLOUDY
        assert scenes[1].valid_pixel_fraction < 0.50

        summaries = list(
            db.execute(select(IndexSummary).where(IndexSummary.scene_id == scenes[0].id))
            .scalars()
            .all()
        )
        assert len(summaries) == 4
        by_code = {s.index_code.value: s for s in summaries}
        assert by_code["ndvi"].mean_value == pytest.approx(0.6000, abs=1e-3)
        assert by_code["ndmi"].mean_value == pytest.approx(0.333333, abs=1e-3)
        assert by_code["ndmi"].native_resolution_m == 20
        assert by_code["ndre"].native_resolution_m == 20

        cloudy_summaries = list(
            db.execute(select(IndexSummary).where(IndexSummary.scene_id == scenes[1].id))
            .scalars()
            .all()
        )
        assert cloudy_summaries == []

        assets = list(
            db.execute(select(RasterAsset).where(RasterAsset.parcel_id == parcel_id))
            .scalars()
            .all()
        )
        assert len(assets) == 8
        assert len(storage.objects) == 8


def test_satellite_worker_halts_uploads_gracefully_on_storage_quota_limit(
    sat_worker_db: tuple[sessionmaker[Session], Settings],
    tmp_path: Path,
) -> None:
    session_factory, settings = sat_worker_db
    # 0 MB ceiling ensures any raster upload triggers quota stop cleanly
    farm_id, parcel_id, _ = _create_parcel_utm_aligned(session_factory, max_storage_mb=0)
    storage = InMemoryStorageAdapter()
    dispatcher = JobDispatcher()
    clear_hrefs = _write_scene_geotiffs(tmp_path / "clear_quota", cloudy=False)

    transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200,
            json={
                "type": "FeatureCollection",
                "features": [
                    _build_stac_item(
                        "S2A_MSIL2A_20261221T053211_N0511_R105_T42QWF_20261221T084112",
                        "2026-12-21T05:32:11Z",
                        clear_hrefs,
                        5.0,
                    )
                ],
            },
        )
    )

    with session_factory() as db:
        job = dispatcher.enqueue(
            db,
            job_type="enrichment.satellite_discovery",
            provider="planetary_computer",
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_id,
            payload={"parcel_id": str(parcel_id)},
        )
        db.commit()
        job_id = job.id

    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=storage),
        handlers={
            "enrichment.satellite_discovery": lambda j, c: handle_enrichment_satellite_discovery(
                j, c, stac_transport=transport
            )
        },
    )
    assert runner.drain(max_jobs=5) == 1

    with session_factory() as db:
        finished = db.get(Job, job_id)
        assert finished is not None
        assert finished.status == JobStatus.SUCCEEDED
        assert finished.result is not None
        assert finished.result["storage_quota_reached"] is True
        assert finished.result["scenes_ready"] == 0
        assert finished.result["bytes_uploaded"] == 0
        assert len(storage.objects) == 0


def test_satellite_worker_handles_503_and_open_circuit_gracefully(
    sat_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = sat_worker_db
    farm_id, parcel_id, _ = _create_parcel_utm_aligned(session_factory)
    storage = InMemoryStorageAdapter()
    dispatcher = JobDispatcher()
    now = datetime.now(UTC)

    with session_factory() as db:
        db.add(
            ProviderCircuit(
                provider="planetary_computer",
                state=CircuitState.OPEN,
                consecutive_failures=4,
                failure_threshold=4,
                opened_at=now,
                cooldown_until=now + timedelta(minutes=5),
                last_error_code="http_503",
                last_error_message="STAC maintenance",
            )
        )
        job = dispatcher.enqueue(
            db,
            job_type="enrichment.satellite_discovery",
            provider="planetary_computer",
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_id,
            max_attempts=1,
            payload={"parcel_id": str(parcel_id)},
        )
        db.commit()
        job_id = job.id

    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=storage),
        handlers={
            "enrichment.satellite_discovery": lambda j, c: handle_enrichment_satellite_discovery(
                j,
                c,
                stac_transport=httpx.MockTransport(
                    lambda _req: httpx.Response(503, json={"detail": "down"})
                ),
            )
        },
    )
    assert runner.drain(max_jobs=5) == 1

    with session_factory() as db:
        finished = db.get(Job, job_id)
        assert finished is not None
        assert finished.status == JobStatus.DEAD_LETTER
        assert finished.error_code == "provider_unavailable"
        # Parcel itself remains intact & active
        parcel = db.get(Parcel, parcel_id)
        assert parcel is not None and parcel.status == ParcelStatus.ACTIVE
        assert json.loads(json.dumps(finished.result)) is None
