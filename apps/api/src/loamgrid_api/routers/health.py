# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from loamgrid_api.deps import get_app_settings, get_db_session, get_storage
from loamgrid_api.schemas.health import DatabaseHealth, HealthResponse, WorkerQueueStats
from loamgrid_core.adapters.storage import StorageAdapter
from loamgrid_core.config import Settings
from loamgrid_core.models.infra import CircuitState, Job, JobStatus, ProviderCircuit
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["system"])


def _check_database(session: Session) -> tuple[DatabaseHealth, WorkerQueueStats, int]:
    postgis_version: str | None = None
    alembic_revision: str | None = None
    open_circuits_count = 0

    try:
        postgis_version = session.execute(text("SELECT PostGIS_Version()")).scalar_one_or_none()
        try:
            alembic_revision = session.execute(
                text("SELECT version_num FROM alembic_version LIMIT 1")
            ).scalar_one_or_none()
        except SQLAlchemyError:
            session.rollback()
            alembic_revision = None

        counts_stmt = (
            select(Job.status, func.count(Job.id))
            .where(Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.DEAD_LETTER]))
            .group_by(Job.status)
        )
        counts = {status: int(count) for status, count in session.execute(counts_stmt).all()}

        try:
            open_circuits_count = int(
                session.execute(
                    select(func.count(ProviderCircuit.provider)).where(
                        ProviderCircuit.state == CircuitState.OPEN
                    )
                ).scalar_one()
                or 0
            )
        except SQLAlchemyError:
            session.rollback()
            open_circuits_count = 0

        queue_stats = WorkerQueueStats(
            queued=counts.get(JobStatus.QUEUED, 0),
            running=counts.get(JobStatus.RUNNING, 0),
            dead_letter=counts.get(JobStatus.DEAD_LETTER, 0),
            detail="ok",
        )
        db_health = DatabaseHealth(
            healthy=True,
            postgis_version=str(postgis_version) if postgis_version is not None else None,
            alembic_revision=str(alembic_revision) if alembic_revision is not None else None,
            detail="connected",
        )
        return db_health, queue_stats, open_circuits_count
    except SQLAlchemyError as exc:
        session.rollback()
        return (
            DatabaseHealth(
                healthy=False,
                postgis_version=None,
                alembic_revision=None,
                detail=f"database_error:{type(exc).__name__}",
            ),
            WorkerQueueStats(
                queued=0,
                running=0,
                dead_letter=0,
                detail="unavailable",
            ),
            0,
        )


@router.get(
    "/health",
    response_model=HealthResponse,
    responses={
        200: {"model": HealthResponse},
        500: {"model": ErrorEnvelope},
        503: {"model": HealthResponse},
    },
    summary="Check PostGIS, Alembic, SeaweedFS object store, and worker queue health",
)
def get_health(
    request: Request,
    session: Session = Depends(get_db_session),
    storage: StorageAdapter = Depends(get_storage),
    settings: Settings = Depends(get_app_settings),
) -> HealthResponse | JSONResponse:
    db_health, queue_stats, open_circuits_count = _check_database(session)
    storage_health = storage.health_check()

    overall_healthy = db_health.healthy and storage_health.healthy
    payload = HealthResponse(
        status="healthy" if overall_healthy else "degraded",
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
        request_id=str(getattr(request.state, "request_id", "unknown")),
        timestamp_utc=datetime.now(UTC),
        database=db_health,
        storage=storage_health,
        worker_queue=queue_stats,
        adapters=settings.safe_adapter_summary(),
        provider_circuits_open_count=open_circuits_count,
    )

    if not overall_healthy:
        return JSONResponse(status_code=503, content=payload.model_dump(mode="json"))
    return payload
