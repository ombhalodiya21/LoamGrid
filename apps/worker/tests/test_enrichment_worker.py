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
from sqlalchemy import create_engine, event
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
    CircuitState,
    Job,
    JobStatus,
    ProviderCache,
    ProviderCircuit,
    ProviderRateWindow,
)
from loamgrid_core.models.operations import ApplicationLog, InputCatalogItem, InventoryLot
from loamgrid_core.models.parcels import CropPreset, Parcel, ParcelStatus, Season
from loamgrid_core.models.satellite import IndexSummary, RasterAsset, SatelliteScene
from loamgrid_core.models.soil import SoilEstimate
from loamgrid_core.models.telemetry import Device, SensorReading
from loamgrid_core.models.weather import WaterBalance, WeatherRecord
from loamgrid_core.security import hash_password
from loamgrid_worker.handlers.advisories_eval import handle_advisories_evaluate_farm
from loamgrid_worker.handlers.satellite_discovery import (
    handle_enrichment_satellite_discovery,
)
from loamgrid_worker.handlers.soil_baseline import handle_enrichment_soil_baseline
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
        WeatherRecord.__table__,
        WaterBalance.__table__,
        SoilEstimate.__table__,
        SatelliteScene.__table__,
        RasterAsset.__table__,
        IndexSummary.__table__,
        Device.__table__,
        SensorReading.__table__,
        InputCatalogItem.__table__,
        InventoryLot.__table__,
        ApplicationLog.__table__,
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

    now_utc = datetime.now(UTC)
    today = now_utc.date()
    mock_transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200,
            json={
                "elevation": 280.0,
                "daily": {
                    "time": [(today + timedelta(days=i)).isoformat() for i in range(-1, 2)],
                    "temperature_2m_max": [24.0, 25.0, 26.0],
                    "temperature_2m_min": [12.0, 13.0, 14.0],
                    "temperature_2m_mean": [18.0, 19.0, 20.0],
                    "relative_humidity_2m_mean": [60.0, 62.0, 64.0],
                    "relative_humidity_2m_max": [80.0, 82.0, 84.0],
                    "relative_humidity_2m_min": [40.0, 42.0, 44.0],
                    "precipitation_sum": [0.0, 1.5, 0.0],
                    "precipitation_probability_max": [5.0, 30.0, 10.0],
                    "wind_speed_10m_max": [4.0, 4.5, 3.8],
                    "wind_speed_10m_mean": [2.5, 2.8, 2.2],
                    "shortwave_radiation_sum": [18.0, 17.5, 19.0],
                },
                "hourly": {
                    "time": [(now_utc + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00") for h in range(4)],
                    "temperature_2m": [20.0, 21.0, 22.0, 21.0],
                    "relative_humidity_2m": [60.0, 58.0, 56.0, 59.0],
                    "precipitation": [0.0, 0.0, 0.0, 0.0],
                    "precipitation_probability": [5.0, 5.0, 10.0, 10.0],
                    "wind_speed_10m": [2.5, 2.6, 2.4, 2.2],
                    "wind_gusts_10m": [4.0, 4.1, 3.8, 3.6],
                    "shortwave_radiation": [350.0, 420.0, 480.0, 400.0],
                },
            },
        )
    )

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

    soil_fixture = json.loads(
        (Path(__file__).resolve().parent / "fixtures" / "soilgrids_v2_sample.json").read_text(
            encoding="utf-8"
        )
    )
    soil_transport = httpx.MockTransport(lambda _req: httpx.Response(200, json=soil_fixture))
    stac_transport = httpx.MockTransport(
        lambda _req: httpx.Response(200, json={"type": "FeatureCollection", "features": []})
    )
    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=MagicMock()),
        handlers={
            "enrichment.weather_sync": lambda j, c: handle_enrichment_weather_sync(
                j, c, open_meteo_transport=mock_transport
            ),
            "enrichment.soil_baseline": lambda j, c: handle_enrichment_soil_baseline(
                j, c, soilgrids_transport=soil_transport
            ),
            "enrichment.satellite_discovery": lambda j, c: handle_enrichment_satellite_discovery(
                j, c, stac_transport=stac_transport
            ),
            "advisories.evaluate_farm": handle_advisories_evaluate_farm,
        },
    )
    processed = runner.drain(max_jobs=10)
    assert processed >= 4

    with session_factory() as db:
        jobs = list(db.query(Job).all())
        assert len(jobs) >= 4
        by_type = {j.job_type: j for j in jobs}
        assert "advisories.evaluate_farm" in by_type
        assert by_type["advisories.evaluate_farm"].status == JobStatus.SUCCEEDED
        assert by_type["enrichment.weather_sync"].status == JobStatus.SUCCEEDED
        assert by_type["enrichment.weather_sync"].progress_pct == 100
        assert by_type["enrichment.weather_sync"].stage_label == "ready"
        assert by_type["enrichment.weather_sync"].result is not None
        assert (
            by_type["enrichment.weather_sync"].result["pipeline_phase"]
            == "phase_08_weather_sync"
        )
        assert by_type["enrichment.soil_baseline"].result is not None
        assert (
            by_type["enrichment.soil_baseline"].result["pipeline_phase"]
            == "phase_09_soil_baseline"
        )
        assert by_type["enrichment.soil_baseline"].result["available_rows"] == 48
        assert by_type["enrichment.satellite_discovery"].result is not None
        assert (
            by_type["enrichment.satellite_discovery"].result["pipeline_phase"]
            == "phase_10_satellite_discovery"
        )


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

    mock_om_transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200,
            json={
                "elevation": 280.0,
                "daily": {"time": []},
                "hourly": {"time": []},
            },
        )
    )
    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=MagicMock()),
        handlers={
            "enrichment.weather_sync": lambda j, c: handle_enrichment_weather_sync(
                j, c, open_meteo_transport=mock_om_transport
            ),
            "enrichment.soil_baseline": handle_enrichment_soil_baseline,
            "advisories.evaluate_farm": handle_advisories_evaluate_farm,
        },
    )
    assert runner.drain(max_jobs=10) == 3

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

    mock_om_transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200,
            json={
                "elevation": 280.0,
                "daily": {"time": []},
                "hourly": {"time": []},
            },
        )
    )
    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=MagicMock()),
        handlers={
            "enrichment.weather_sync": lambda j, c: handle_enrichment_weather_sync(
                j, c, open_meteo_transport=mock_om_transport
            ),
            "enrichment.soil_baseline": handle_enrichment_soil_baseline,
        },
    )
    assert runner.drain(max_jobs=5) == 1

    with session_factory() as db:
        finished = db.get(Job, job_id)
        assert finished is not None
        assert finished.status == JobStatus.FAILED
        assert finished.attempts == 1
        assert finished.error_code == "resource_archived"


def test_invalid_job_payload_fails_permanently_without_retries(
    worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = worker_db
    farm_id, parcel_id = _seed_parcel(session_factory)
    dispatcher = JobDispatcher()

    with session_factory() as db:
        bad_missing = dispatcher.enqueue(
            db,
            job_type="enrichment.weather_sync",
            provider="open_meteo",
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_id,
            max_attempts=3,
            payload={},  # Missing required parcel_id
        )
        bad_extra = dispatcher.enqueue(
            db,
            job_type="enrichment.soil_baseline",
            provider="soilgrids",
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_id,
            max_attempts=3,
            payload={"parcel_id": str(parcel_id), "unexpected_key": "forbid_me"},
        )
        db.commit()
        missing_id = bad_missing.id
        extra_id = bad_extra.id

    mock_om_transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200,
            json={
                "elevation": 280.0,
                "daily": {"time": []},
                "hourly": {"time": []},
            },
        )
    )
    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=MagicMock()),
        handlers={
            "enrichment.weather_sync": lambda j, c: handle_enrichment_weather_sync(
                j, c, open_meteo_transport=mock_om_transport
            ),
            "enrichment.soil_baseline": handle_enrichment_soil_baseline,
            "advisories.evaluate_farm": handle_advisories_evaluate_farm,
        },
    )
    assert runner.drain(max_jobs=10) == 2

    with session_factory() as db:
        j1 = db.get(Job, missing_id)
        j2 = db.get(Job, extra_id)
        assert j1 is not None and j2 is not None
        assert j1.status == JobStatus.FAILED
        assert j1.attempts == 1
        assert j1.error_code == "invalid_job_payload"
        assert j2.status == JobStatus.FAILED
        assert j2.attempts == 1
        assert j2.error_code == "invalid_job_payload"


def test_worker_sanitizes_long_error_messages_and_enforces_runtime_cap(
    worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = worker_db
    dispatcher = JobDispatcher()

    with session_factory() as db:
        j1 = dispatcher.enqueue(
            db,
            job_type="system.noop_health",
            max_attempts=3,
            payload={"source": "test-1"},
        )
        j2 = dispatcher.enqueue(
            db,
            job_type="system.noop_health",
            max_attempts=3,
            payload={"source": "test-2"},
        )
        db.commit()
        j1_id = j1.id
        j2_id = j2.id

    def exploding_handler(_job: Job, _ctx: WorkerContext) -> dict[str, object]:
        raise RuntimeError(
            "<html>\n<p>Upstream https://api.test/v1?api_key=secret123 failed\n"
            + ("x" * 900)
            + "</p></html>"
        )

    clock_ticks = iter([0.0, 0.5, 250.0])
    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=settings, storage_adapter=MagicMock()),
        handlers={"system.noop_health": exploding_handler},
    )
    processed = runner.drain(
        max_jobs=10,
        max_runtime_seconds=240.0,
        monotonic_fn=lambda: next(clock_ticks),
    )
    # Stops cleanly after 1 job once simulated monotonic clock exceeds 240s
    assert processed == 1

    with session_factory() as db:
        job1 = db.get(Job, j1_id)
        job2 = db.get(Job, j2_id)
        assert job1 is not None and job2 is not None
        assert job1.status == JobStatus.QUEUED
        assert job1.error_message is not None
        assert len(job1.error_message) <= 240
        assert "secret123" not in job1.error_message
        assert "\n" not in job1.error_message
        available = (
            job1.available_at.replace(tzinfo=UTC)
            if job1.available_at.tzinfo is None
            else job1.available_at
        )
        started = (
            job1.started_at.replace(tzinfo=UTC)
            if job1.started_at and job1.started_at.tzinfo is None
            else job1.started_at
        )
        assert started is not None
        assert (available - started).total_seconds() >= 10.0
        assert job2.status == JobStatus.QUEUED


def test_post_sync_auto_evaluation_hooks_deduplicate_per_farm(
    worker_db: tuple[sessionmaker[Session], Settings],
) -> None:
    session_factory, settings = worker_db
    farm_id, parcel_id = _seed_parcel(session_factory)
    dispatcher = JobDispatcher()

    with session_factory() as db:
        w_job = dispatcher.enqueue(
            db,
            job_type="enrichment.weather_sync",
            provider="open_meteo",
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_id,
            payload={"parcel_id": str(parcel_id)},
        )
        s_job = dispatcher.enqueue(
            db,
            job_type="enrichment.satellite_discovery",
            provider="planetary_computer",
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_id,
            payload={"parcel_id": str(parcel_id)},
        )
        db.commit()

    om_transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200,
            json={"elevation": 280.0, "daily": {"time": []}, "hourly": {"time": []}},
        )
    )
    stac_transport = httpx.MockTransport(
        lambda _req: httpx.Response(200, json={"type": "FeatureCollection", "features": []})
    )
    ctx = WorkerContext(
        settings=settings,
        storage_adapter=MagicMock(),
        session_factory=session_factory,
    )

    handle_enrichment_weather_sync(w_job, ctx, open_meteo_transport=om_transport)
    handle_enrichment_satellite_discovery(s_job, ctx, stac_transport=stac_transport)

    with session_factory() as db:
        from sqlalchemy import select

        eval_jobs = list(
            db.execute(
                select(Job).where(
                    Job.farm_id == farm_id,
                    Job.job_type == "advisories.evaluate_farm",
                )
            )
            .scalars()
            .all()
        )
        assert len(eval_jobs) == 1
        assert eval_jobs[0].dedupe_key == f"advisories:{farm_id}:eval"
        assert eval_jobs[0].payload == {"farm_id": str(farm_id), "parcel_id": str(parcel_id)}
