# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from loamgrid_api.deps import get_db_session, get_storage
from loamgrid_api.errors import AppError
from loamgrid_api.main import create_app
from loamgrid_core.adapters.storage import StorageHealth
from loamgrid_core.config import Settings
from loamgrid_core.models.infra import Job, JobStatus
from loamgrid_worker.runner import JobRunner, WorkerContext, compute_backoff_seconds


def _test_settings(app_env: str = "local") -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        APP_ENV=app_env,
        DATABASE_URL="postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
        S3_INTERNAL_ENDPOINT_URL="http://localhost:8333",
        S3_PUBLIC_ENDPOINT_URL="http://localhost:8333",
        S3_ACCESS_KEY_ID="loamgrid_local_key",
        S3_SECRET_ACCESS_KEY="loamgrid_local_secret",
        JWT_SECRET_KEY=(
            "test-prod-jwt-secret-key-at-least-thirty-two-chars"
            if app_env != "local"
            else None
        ),
    )


def test_methodology_endpoint_and_production_docs_toggle() -> None:
    prod_app = create_app(settings=_test_settings("production"), skip_infra_init=True)
    assert prod_app.docs_url is None
    assert prod_app.redoc_url is None

    local_app = create_app(settings=_test_settings("local"), skip_infra_init=True)
    assert local_app.docs_url == "/docs"

    with TestClient(local_app) as client:
        resp = client.get("/api/v1/methodology", headers={"X-Request-ID": "req-meth-1"})
        assert resp.status_code == 200
        assert resp.headers["X-Request-ID"] == "req-meth-1"
        body = resp.json()
        ids = {item["id"]: item for item in body["formulas"]}
        assert "ndmi" in ids and "ndwi" in ids
        assert ids["ndmi"]["formula"] == "(B08 - B11) / (B08 + B11)"
        assert ids["ndwi"]["formula"] == "(B03 - B08) / (B03 + B08)"
        assert ids["ndre"]["native_resolution_m"] == 20.0
        assert len(body["attributions"]) >= 5


def test_health_endpoint_degraded_returns_503_with_request_id() -> None:
    app = create_app(settings=_test_settings("local"), skip_infra_init=True)

    fake_session = MagicMock()
    fake_session.execute.side_effect = [
        MagicMock(scalar_one_or_none=lambda: "3.7.0"),
        MagicMock(scalar_one_or_none=lambda: "0001_bootstrap_infra"),
        MagicMock(all=lambda: [(JobStatus.QUEUED, 2)]),
        MagicMock(scalar_one=lambda: 0),
    ]
    fake_storage = MagicMock()
    fake_storage.health_check.return_value = StorageHealth(
        healthy=False,
        bucket="loamgrid-local",
        internal_endpoint="http://seaweedfs:8333",
        public_endpoint="http://localhost:8333",
        detail="storage_error:EndpointConnectionError",
    )

    app.dependency_overrides[get_db_session] = lambda: fake_session
    app.dependency_overrides[get_storage] = lambda: fake_storage

    with TestClient(app) as client:
        resp = client.get("/api/v1/health")
        assert resp.status_code == 503
        assert "X-Request-ID" in resp.headers
        data = resp.json()
        assert data["status"] == "degraded"
        assert data["storage"]["healthy"] is False


def test_global_error_envelope_hides_stack_traces() -> None:
    app = create_app(settings=_test_settings("local"), skip_infra_init=True)

    @app.get("/api/v1/_test-error")
    def _raise_app_error() -> None:
        raise AppError(status_code=400, code="invalid_geometry", message="Self-intersecting ring.")

    @app.get("/api/v1/_test-crash")
    def _raise_unhandled() -> None:
        raise RuntimeError("sensitive internal trace")

    with TestClient(app, raise_server_exceptions=False) as client:
        r1 = client.get("/api/v1/_test-error")
        assert r1.status_code == 400
        assert r1.json()["error"]["code"] == "invalid_geometry"

        r2 = client.get("/api/v1/_test-crash")
        assert r2.status_code == 500
        assert r2.json()["error"]["code"] == "internal_error"
        assert "sensitive internal trace" not in r2.text


def test_worker_backoff_and_dead_letter_transition() -> None:
    assert compute_backoff_seconds(1) == 60
    assert compute_backoff_seconds(2) == 120
    assert compute_backoff_seconds(3) == 240

    job_id = uuid.uuid4()
    job = Job(
        id=job_id,
        job_type="system.always_fail",
        status=JobStatus.QUEUED,
        payload={},
        attempts=0,
        max_attempts=2,
        available_at=datetime.now(UTC) - timedelta(seconds=1),
    )

    session_claim = MagicMock()
    session_claim.execute.return_value.scalar_one_or_none.return_value = job

    session_exec = MagicMock()
    session_exec.get.return_value = job

    factory = MagicMock(
        side_effect=[
            MagicMock(__enter__=lambda s: session_claim, __exit__=lambda *a: False),
            MagicMock(__enter__=lambda s: session_exec, __exit__=lambda *a: False),
            MagicMock(__enter__=lambda s: session_claim, __exit__=lambda *a: False),
            MagicMock(__enter__=lambda s: session_exec, __exit__=lambda *a: False),
        ]
    )

    def failing_handler(_job: Job, _ctx: WorkerContext) -> dict[str, object]:
        raise ValueError("Simulated upstream failure")

    runner = JobRunner(
        session_factory=factory,
        context=WorkerContext(settings=_test_settings(), storage_adapter=MagicMock()),
        handlers={"system.always_fail": failing_handler},
    )

    assert runner.process_next() is True
    assert job.attempts == 1
    assert job.status == JobStatus.QUEUED

    assert runner.process_next() is True
    assert job.attempts == 2
    assert job.status == JobStatus.DEAD_LETTER
    assert job.error_code == "ValueError"


def test_worker_stale_job_reclaimer_requeues_and_dead_letters() -> None:
    now = datetime(2026, 12, 17, 10, 0, 0, tzinfo=UTC)
    requeue_job = Job(
        id=uuid.uuid4(),
        job_type="system.noop_health",
        status=JobStatus.RUNNING,
        payload={},
        attempts=1,
        max_attempts=3,
        started_at=now - timedelta(seconds=700),
    )
    dead_job = Job(
        id=uuid.uuid4(),
        job_type="system.noop_health",
        status=JobStatus.RUNNING,
        payload={},
        attempts=3,
        max_attempts=3,
        started_at=now - timedelta(seconds=700),
    )

    reclaim_session = MagicMock()
    reclaim_session.execute.return_value.scalars.return_value.all.return_value = [
        requeue_job,
        dead_job,
    ]
    factory = MagicMock(
        return_value=MagicMock(__enter__=lambda s: reclaim_session, __exit__=lambda *a: False)
    )

    runner = JobRunner(
        session_factory=factory,
        context=WorkerContext(settings=_test_settings(), storage_adapter=MagicMock()),
    )
    reclaimed = runner.reclaim_stale_jobs(now=now)
    assert reclaimed == 2
    assert requeue_job.status == JobStatus.QUEUED
    assert requeue_job.error_code == "worker_timeout_reclaimed"
    assert requeue_job.available_at == now
    assert dead_job.status == JobStatus.DEAD_LETTER
    assert dead_job.error_code == "worker_timeout_reclaimed"
    assert dead_job.finished_at == now
    reclaim_session.commit.assert_called_once()


def test_worker_commits_claim_before_running_handler() -> None:
    job = Job(
        id=uuid.uuid4(),
        job_type="system.noop_health",
        status=JobStatus.QUEUED,
        payload={},
        attempts=0,
        max_attempts=3,
        available_at=datetime.now(UTC) - timedelta(seconds=1),
    )
    events: list[str] = []

    claim_session = MagicMock()
    claim_session.execute.return_value.scalar_one_or_none.return_value = job
    claim_session.commit.side_effect = lambda: events.append("claim_committed")

    finish_session = MagicMock()
    finish_session.get.return_value = job
    finish_session.commit.side_effect = lambda: events.append("finish_committed")

    factory = MagicMock(
        side_effect=[
            MagicMock(__enter__=lambda s: claim_session, __exit__=lambda *a: False),
            MagicMock(__enter__=lambda s: finish_session, __exit__=lambda *a: False),
        ]
    )

    def probe_handler(_job: Job, _ctx: WorkerContext) -> dict[str, object]:
        events.append("handler_executed")
        return {"ok": True}

    runner = JobRunner(
        session_factory=factory,
        context=WorkerContext(settings=_test_settings(), storage_adapter=MagicMock()),
        handlers={"system.noop_health": probe_handler},
    )
    assert runner.process_next() is True
    assert events == ["claim_committed", "handler_executed", "finish_committed"]
    assert job.status == JobStatus.SUCCEEDED
