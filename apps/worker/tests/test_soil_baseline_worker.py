# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import json
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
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
from loamgrid_core.models.auth import AuditEvent, AuthSession, EmailToken, User
from loamgrid_core.models.farms import Farm, FarmMembership, FarmQuota
from loamgrid_core.models.infra import (
    Job,
    JobStatus,
    ProviderCache,
    ProviderCircuit,
    ProviderRateWindow,
)
from loamgrid_core.models.parcels import CropPreset, Parcel, ParcelStatus, Season
from loamgrid_core.models.soil import SoilEstimate, SoilEstimateStatus
from loamgrid_core.models.weather import WaterBalance, WeatherRecord
from loamgrid_core.security import hash_password
from loamgrid_worker.handlers.soil_baseline import handle_enrichment_soil_baseline
from loamgrid_worker.runner import JobRunner, WorkerContext

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "soilgrids_v2_sample.json"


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
def soil_worker_db() -> Generator[tuple[sessionmaker[Session], Settings], None, None]:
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


def _create_parcel(
    session_factory: sessionmaker[Session],
    *,
    farm_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    code: str = "P-001",
    lon: float = 70.8050,
    lat: float = 22.3050,
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    with session_factory() as db:
        if user_id is None:
            user = User(
                email=f"soil-worker-{uuid.uuid4().hex[:6]}@example.org",
                password_hash=hash_password("SoilWorker2026!"),
                display_name="Soil Worker",
                is_active=True,
                email_verified_at=datetime.now(UTC),
            )
            db.add(user)
            db.flush()
            user_id = user.id

        if farm_id is None:
            farm = Farm(
                name="Soil Worker Farm",
                country_code="IN",
                timezone="Asia/Kolkata",
                owner_user_id=user_id,
            )
            db.add(farm)
            db.flush()
            farm_id = farm.id

        parcel = Parcel(
            farm_id=farm_id,
            parcel_code=code,
            name=f"Block {code}",
            boundary=(
                f"SRID=4326;POLYGON(({lon - 0.001} {lat - 0.001},"
                f"{lon + 0.001} {lat - 0.001},{lon + 0.001} {lat + 0.001},"
                f"{lon - 0.001} {lat + 0.001},{lon - 0.001} {lat - 0.001}))"
            ),
            area_ha=3.5,
            perimeter_m=740.0,
            perimeter_crs_epsg=32642,
            centroid=f"SRID=4326;POINT({lon} {lat})",
            status=ParcelStatus.ACTIVE,
            created_by_user_id=user_id,
        )
        db.add(parcel)
        db.commit()
        return user_id, farm_id, parcel.id


def test_soil_baseline_worker_upserts_48_rows_and_deduplicates_spatial_cell(
    soil_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = soil_worker_db
    user_id, farm_id, parcel1_id = _create_parcel(
        session_factory, code="P-001", lon=70.8050, lat=22.3050
    )
    # Parcel 2 sits ~50m away inside the exact same 0.0025 deg (~250m) SoilGrids cell
    _, _, parcel2_id = _create_parcel(
        session_factory,
        farm_id=farm_id,
        user_id=user_id,
        code="P-002",
        lon=70.8054,
        lat=22.3053,
    )

    call_count = 0
    fixture_payload = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

    def _handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        assert "rest.isric.org/soilgrids/v2.0/properties/query" in str(request.url)
        # Single HTTP GET must bundle all 8 properties and all 6 depths
        assert set(request.url.params.get_list("property")) == {
            "phh2o",
            "soc",
            "nitrogen",
            "clay",
            "sand",
            "silt",
            "bdod",
            "cec",
        }
        assert set(request.url.params.get_list("depth")) == {
            "0-5cm",
            "5-15cm",
            "15-30cm",
            "30-60cm",
            "60-100cm",
            "100-200cm",
        }
        assert set(request.url.params.get_list("value")) == {
            "mean",
            "Q0.05",
            "Q0.5",
            "Q0.95",
            "uncertainty",
        }
        return httpx.Response(200, json=fixture_payload)

    transport = httpx.MockTransport(_handler)
    dispatcher = JobDispatcher()
    with session_factory() as db:
        dispatcher.enqueue(
            db,
            job_type="enrichment.soil_baseline",
            provider="soilgrids",
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel1_id,
            payload={"parcel_id": str(parcel1_id), "farm_id": str(farm_id)},
        )
        dispatcher.enqueue(
            db,
            job_type="enrichment.soil_baseline",
            provider="soilgrids",
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel2_id,
            payload={"parcel_id": str(parcel2_id), "farm_id": str(farm_id)},
        )
        db.commit()

    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=MagicMock()),
        handlers={
            "enrichment.soil_baseline": lambda j, c: handle_enrichment_soil_baseline(
                j, c, soilgrids_transport=transport
            )
        },
    )
    processed = runner.drain(max_jobs=5)
    assert processed == 2
    assert call_count == 1  # Strict spatial cell cache deduplication!

    with session_factory() as db:
        p1_rows = list(
            db.execute(select(SoilEstimate).where(SoilEstimate.parcel_id == parcel1_id)).scalars()
        )
        p2_rows = list(
            db.execute(select(SoilEstimate).where(SoilEstimate.parcel_id == parcel2_id)).scalars()
        )
        assert len(p1_rows) == 48
        assert len(p2_rows) == 48
        assert p1_rows[0].spatial_cell_key == p2_rows[0].spatial_cell_key
        assert all(r.status == SoilEstimateStatus.AVAILABLE for r in p1_rows)

        jobs = list(db.execute(select(Job).order_by(Job.created_at.asc())).scalars())
        assert all(j.status == JobStatus.SUCCEEDED for j in jobs)
        assert jobs[0].result is not None and jobs[0].result["from_cache"] is False
        assert jobs[1].result is not None and jobs[1].result["from_cache"] is True


def test_soil_baseline_stale_cache_fallback_and_rate_limit(
    soil_worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = soil_worker_db
    user_id, farm_id, parcel_id = _create_parcel(
        session_factory, code="P-010", lon=70.8100, lat=22.3100
    )

    fixed_t0 = datetime(2026, 6, 1, 10, 0, 0, tzinfo=UTC)
    fixture_payload = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

    # 1. Seed initial cache at t0
    transport_ok = httpx.MockTransport(lambda _req: httpx.Response(200, json=fixture_payload))
    dispatcher = JobDispatcher()
    with session_factory() as db:
        dispatcher.enqueue(
            db,
            job_type="enrichment.soil_baseline",
            provider="soilgrids",
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_id,
            payload={"parcel_id": str(parcel_id)},
        )
        db.commit()

    runner_ok = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=MagicMock()),
        handlers={
            "enrichment.soil_baseline": lambda j, c: handle_enrichment_soil_baseline(
                j, c, soilgrids_transport=transport_ok, now_fn=lambda: fixed_t0
            )
        },
    )
    assert runner_ok.drain(max_jobs=2) == 1

    # 2. Simulate 95 days later (expired TTL) + 503 outage -> must fall back to stale cache!
    t_stale = fixed_t0 + timedelta(days=95)
    transport_503 = httpx.MockTransport(lambda _req: httpx.Response(503, text="Upstream down"))
    with session_factory() as db:
        dispatcher.enqueue(
            db,
            job_type="enrichment.soil_baseline",
            provider="soilgrids",
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_id,
            payload={"parcel_id": str(parcel_id), "force_refresh": True},
        )
        db.commit()

    runner_stale = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=MagicMock()),
        handlers={
            "enrichment.soil_baseline": lambda j, c: handle_enrichment_soil_baseline(
                j, c, soilgrids_transport=transport_503, now_fn=lambda: t_stale
            )
        },
    )
    assert runner_stale.drain(max_jobs=2) == 1

    with session_factory() as db:
        rows = list(
            db.execute(select(SoilEstimate).where(SoilEstimate.parcel_id == parcel_id)).scalars()
        )
        assert len(rows) == 48
        assert all(r.is_stale_cache is True for r in rows)

    # 3. Verify <= 5 calls/min fair-use rate limiter blocks 6th distinct cell in same minute
    t_rate = fixed_t0 + timedelta(days=100)
    ok_calls = 0

    def _counting_ok(_req: httpx.Request) -> httpx.Response:
        nonlocal ok_calls
        ok_calls += 1
        return httpx.Response(200, json=fixture_payload)

    transport_count = httpx.MockTransport(_counting_ok)
    parcel_ids: list[uuid.UUID] = []
    with session_factory() as db:
        pass
    for idx in range(6):
        _, _, pid = _create_parcel(
            session_factory,
            farm_id=farm_id,
            user_id=user_id,
            code=f"RL-{idx}",
            lon=71.0 + idx * 0.05,
            lat=23.0,
        )
        parcel_ids.append(pid)
        with session_factory() as db:
            dispatcher.enqueue(
                db,
                job_type="enrichment.soil_baseline",
                provider="soilgrids",
                farm_id=farm_id,
                resource_type="parcel",
                resource_id=pid,
                max_attempts=1,
                payload={"parcel_id": str(pid)},
            )
            db.commit()

    runner_rate = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=MagicMock()),
        handlers={
            "enrichment.soil_baseline": lambda j, c: handle_enrichment_soil_baseline(
                j, c, soilgrids_transport=transport_count, now_fn=lambda: t_rate
            )
        },
    )
    assert runner_rate.drain(max_jobs=10) == 6
    assert ok_calls == 5

    with session_factory() as db:
        sixth_job = db.execute(
            select(Job).where(Job.resource_id == parcel_ids[5])
        ).scalar_one()
        assert sixth_job.status == JobStatus.DEAD_LETTER
        assert sixth_job.error_code == "provider_rate_limited"
