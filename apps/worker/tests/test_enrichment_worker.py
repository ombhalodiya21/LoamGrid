# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest
from geoalchemy2 import Geometry
from sqlalchemy import create_engine, event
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
    CircuitState,
    Job,
    JobStatus,
    ProviderCache,
    ProviderCircuit,
    ProviderRateWindow,
)
from loamgrid_core.models.parcels import CropPreset, Parcel, ParcelStatus, Season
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
    return str(compiler.visit_textclause(element, **kw))  # type: ignore[attr-defined]


@pytest.fixture()
def worker_db() -> Generator[tuple[sessionmaker[Session], Settings], None, None]:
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


def _seed_parcel(session_factory: sessionmaker[Session]) -> tuple[uuid.UUID, uuid.UUID]:
    with session_factory() as db:
        user = User(
            email="worker-test@example.org",
            password_hash=hash_password("WorkerTest2026!"),
            display_name="Worker User",
            is_active=True,
            email_verified_at=datetime.now(UTC),
        )
        db.add(user)
        db.flush()

        farm = Farm(
            name="Worker Test Farm",
            country_code="US",
            timezone="UTC",
            owner_user_id=user.id,
        )
        db.add(farm)
        db.flush()

        parcel = Parcel(
            farm_id=farm.id,
            parcel_code="P-001",
            name="North Block",
            boundary="SRID=4326;POLYGON((-93.626 41.586,-93.624 41.586,-93.624 41.588,-93.626 41.588,-93.626 41.586))",
            area_ha=3.7,
            perimeter_m=780.0,
            perimeter_crs_epsg=32615,
            centroid="SRID=4326;POINT(-93.625 41.587)",
            status=ParcelStatus.ACTIVE,
            created_by_user_id=user.id,
        )
        db.add(parcel)
        db.commit()
        return farm.id, parcel.id


def test_worker_drains_all_three_enrichment_jobs_to_succeeded(
    worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = worker_db
    farm_id, parcel_id = _seed_parcel(session_factory)
    dispatcher = JobDispatcher()

    with session_factory() as db:
        for job_type, provider in (
            ("enrichment.weather_sync", "open_meteo"),
            ("enrichment.soil_baseline", "soilgrids"),
            ("enrichment.satellite_discovery", "planetary_computer"),
        ):
            dispatcher.enqueue(
                db,
                job_type=job_type,
                provider=provider,
                farm_id=farm_id,
                resource_type="parcel",
                resource_id=parcel_id,
                dedupe_key=f"parcel:{parcel_id}:{job_type}",
                payload={"parcel_id": str(parcel_id), "farm_id": str(farm_id)},
            )
        db.commit()

    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=MagicMock()),
    )
    processed = runner.drain(max_jobs=10)
    assert processed == 3

    with session_factory() as db:
        jobs = list(db.query(Job).all())
        assert len(jobs) == 3
        by_type = {j.job_type: j for j in jobs}
        assert by_type["enrichment.weather_sync"].status == JobStatus.SUCCEEDED
        assert by_type["enrichment.weather_sync"].progress_pct == 100
        assert by_type["enrichment.weather_sync"].stage_label == "ready"
        assert by_type["enrichment.weather_sync"].result is not None
        assert (
            by_type["enrichment.weather_sync"].result["pipeline_phase"]
            == "phase_07_orchestration_ready"
        )
        assert by_type["enrichment.weather_sync"].result["next_engine_phase"] == "phase_08"
        assert by_type["enrichment.soil_baseline"].result is not None
        assert by_type["enrichment.soil_baseline"].result["next_engine_phase"] == "phase_09"
        assert by_type["enrichment.satellite_discovery"].result is not None
        assert by_type["enrichment.satellite_discovery"].result["next_engine_phase"] == "phase_10"


def test_open_soilgrids_circuit_defers_soil_job_to_dead_letter_without_blocking_others(
    worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = worker_db
    farm_id, parcel_id = _seed_parcel(session_factory)
    dispatcher = JobDispatcher()
    now = datetime.now(UTC)

    with session_factory() as db:
        db.add(
            ProviderCircuit(
                provider="soilgrids",
                state=CircuitState.OPEN,
                consecutive_failures=4,
                failure_threshold=4,
                opened_at=now,
                cooldown_until=now + timedelta(minutes=5),
                last_error_code="http_503",
                last_error_message="SoilGrids maintenance",
            )
        )
        soil_job = dispatcher.enqueue(
            db,
            job_type="enrichment.soil_baseline",
            provider="soilgrids",
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_id,
            max_attempts=2,
            payload={"parcel_id": str(parcel_id)},
        )
        weather_job = dispatcher.enqueue(
            db,
            job_type="enrichment.weather_sync",
            provider="open_meteo",
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_id,
            payload={"parcel_id": str(parcel_id)},
        )
        db.commit()
        soil_id = soil_job.id
        weather_id = weather_job.id

    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=MagicMock()),
    )
    assert runner.drain(max_jobs=10) == 2

    with session_factory() as db:
        s_job = db.get(Job, soil_id)
        w_job = db.get(Job, weather_id)
        assert s_job is not None and w_job is not None
        assert w_job.status == JobStatus.SUCCEEDED
        assert s_job.status == JobStatus.QUEUED
        assert s_job.error_code == "provider_unavailable"
        assert s_job.attempts == 1

        # Simulate retry timing reaching available_at; second failure hits max_attempts -> dead_letter
        s_job.available_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()

    assert runner.drain(max_jobs=10) == 1
    with session_factory() as db:
        s_job = db.get(Job, soil_id)
        assert s_job is not None
        assert s_job.status == JobStatus.DEAD_LETTER
        assert s_job.error_code == "provider_unavailable"


def test_archived_parcel_marks_job_failed_without_retries(
    worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = worker_db
    farm_id, parcel_id = _seed_parcel(session_factory)
    dispatcher = JobDispatcher()

    with session_factory() as db:
        job = dispatcher.enqueue(
            db,
            job_type="enrichment.weather_sync",
            provider="open_meteo",
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_id,
            max_attempts=3,
            payload={"parcel_id": str(parcel_id)},
        )
        parcel = db.get(Parcel, parcel_id)
        assert parcel is not None
        parcel.archived_at = datetime.now(UTC)
        parcel.status = ParcelStatus.ARCHIVED
        db.commit()
        job_id = job.id

    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=MagicMock()),
    )
    assert runner.drain(max_jobs=5) == 1

    with session_factory() as db:
        finished = db.get(Job, job_id)
        assert finished is not None
        assert finished.status == JobStatus.FAILED
        assert finished.attempts == 1
        assert finished.error_code == "resource_archived"
