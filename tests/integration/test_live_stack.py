# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import os
from collections.abc import Generator

import httpx
import pytest
from fastapi.testclient import TestClient

from loamgrid_api.main import create_app
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.adapters.storage import create_storage_adapter
from loamgrid_core.config import Settings
from loamgrid_core.db import create_db_engine, create_session_factory
from loamgrid_core.models.infra import Job, JobStatus
from loamgrid_worker.runner import JobRunner, WorkerContext


def _integration_settings() -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_ENV="local",
        DATABASE_URL=os.environ.get(
            "DATABASE_URL",
            "postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
        ),
        S3_INTERNAL_ENDPOINT_URL=os.environ.get(
            "S3_INTERNAL_ENDPOINT_URL", "http://localhost:8333"
        ),
        S3_PUBLIC_ENDPOINT_URL=os.environ.get("S3_PUBLIC_ENDPOINT_URL", "http://localhost:8333"),
        S3_ACCESS_KEY_ID=os.environ.get("S3_ACCESS_KEY_ID", "loamgrid_local_key"),
        S3_SECRET_ACCESS_KEY=os.environ.get("S3_SECRET_ACCESS_KEY", "loamgrid_local_secret"),
    )


@pytest.fixture(scope="module")
def live_settings() -> Generator[Settings, None, None]:
    if os.environ.get("LOAMGRID_RUN_INTEGRATION") != "1":
        pytest.skip(
            "Set LOAMGRID_RUN_INTEGRATION=1 with live PostGIS + SeaweedFS to run integration tests."
        )
    yield _integration_settings()


def test_live_health_methodology_s3_presign_and_worker_drain(live_settings: Settings) -> None:
    app = create_app(settings=live_settings)
    with TestClient(app) as client:
        health_resp = client.get("/api/v1/health")
        assert health_resp.status_code == 200
        health = health_resp.json()
        assert health["status"] == "healthy"
        assert health["database"]["healthy"] is True
        assert health["database"]["postgis_version"] is not None
        assert health["database"]["alembic_revision"] == "0001_bootstrap_infra"
        assert health["storage"]["healthy"] is True

        meth_resp = client.get("/api/v1/methodology")
        assert meth_resp.status_code == 200
        assert len(meth_resp.json()["formulas"]) >= 8

    # SeaweedFS SigV4 presigned PUT + GET round-trip via S3_PUBLIC_ENDPOINT_URL
    storage = create_storage_adapter(live_settings)
    storage.ensure_bucket()
    key = "integration/presign-roundtrip.txt"
    payload = b"loamgrid-seaweedfs-sigv4-roundtrip"
    put_url = storage.presign_put(key, content_type="text/plain")
    put_res = httpx.put(
        put_url, content=payload, headers={"Content-Type": "text/plain"}, timeout=10.0
    )
    assert put_res.status_code in (200, 201)

    get_url = storage.presign_get(key)
    get_res = httpx.get(get_url, timeout=10.0)
    assert get_res.status_code == 200
    assert get_res.content == payload
    storage.delete_object(key)

    # Enqueue system.noop_health and drain via JobRunner
    engine = create_db_engine(live_settings.DATABASE_URL)
    session_factory = create_session_factory(engine)
    dispatcher = JobDispatcher()
    with session_factory() as session:
        job = dispatcher.enqueue(
            session, job_type="system.noop_health", payload={"source": "pytest"}
        )
        job_id = job.id
        session.commit()

    runner = JobRunner(
        session_factory=session_factory,
        context=WorkerContext(settings=live_settings, storage_adapter=storage),
    )
    processed = runner.drain(max_jobs=10)
    assert processed >= 1

    with session_factory() as session:
        finished = session.get(Job, job_id)
        assert finished is not None
        assert finished.status == JobStatus.SUCCEEDED
        assert finished.result is not None
        assert finished.result["ok"] is True
    engine.dispose()
