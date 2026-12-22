# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.farms import FarmPermission, authorize_farm_access
from loamgrid_api.errors import AppError
from loamgrid_api.schemas.jobs import (
    EnrichmentProvider,
    EnrichmentSummaryItem,
    JobBrief,
    JobListResponse,
    JobResponse,
    ParcelEnrichmentRefreshRequest,
    ParcelEnrichmentRefreshResponse,
    ParcelJobsResponse,
    ProviderCircuitStatusItem,
    ProviderStatusListResponse,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_api.services.quota_service import QuotaService
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.models.auth import User
from loamgrid_core.models.infra import CircuitState, Job, JobStatus, ProviderCircuit
from loamgrid_core.models.parcels import Parcel
from loamgrid_core.providers.policies import DEFAULT_PROVIDER_POLICIES, KNOWN_PROVIDERS

ENRICHMENT_PROVIDERS_DEFAULT: tuple[EnrichmentProvider, ...] = (
    "open_meteo",
    "soilgrids",
    "planetary_computer",
)

ENRICHMENT_SPEC_BY_PROVIDER: dict[str, tuple[str, str]] = {
    "open_meteo": ("enrichment.weather_sync", "weather_sync"),
    "soilgrids": ("enrichment.soil_baseline", "soil_baseline"),
    "planetary_computer": ("enrichment.satellite_discovery", "satellite_discovery"),
}


def job_to_response(job: Job) -> JobResponse:
    """Convert ORM Job row into sanitized API JobResponse."""
    return JobResponse(
        id=job.id,
        job_type=job.job_type,
        provider=job.provider,
        farm_id=job.farm_id,
        resource_type=job.resource_type,
        resource_id=job.resource_id,
        dedupe_key=job.dedupe_key,
        triggered_by_user_id=job.triggered_by_user_id,
        status=job.status,
        progress_pct=int(job.progress_pct),
        stage_label=job.stage_label,
        attempts=int(job.attempts),
        max_attempts=int(job.max_attempts),
        error_code=job.error_code,
        error_message=job.error_message,
        result=job.result,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        available_at=job.available_at,
    )


def enqueue_parcel_enrichment_jobs(
    db: Session,
    *,
    farm_id: uuid.UUID,
    parcel_id: uuid.UUID,
    triggered_by_user_id: uuid.UUID | None,
    trigger_reason: str,
    providers: Sequence[EnrichmentProvider] | None = None,
    force_refresh: bool = False,
    dispatcher: JobDispatcher | None = None,
    raise_on_stac_quota: bool = False,
) -> tuple[list[JobBrief], list[EnrichmentSummaryItem], list[Job]]:
    """Enqueue non-blocking enrichment jobs inside the caller's DB transaction."""
    resolved_dispatcher = dispatcher or JobDispatcher()
    requested = list(dict.fromkeys(providers or ENRICHMENT_PROVIDERS_DEFAULT))

    briefs: list[JobBrief] = []
    summary: list[EnrichmentSummaryItem] = []
    newly_queued: list[Job] = []

    for provider in requested:
        spec = ENRICHMENT_SPEC_BY_PROVIDER.get(provider)
        if spec is None:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message=f"Unsupported enrichment provider: {provider!r}.",
            )
        job_type, key_suffix = spec
        dedupe_key = f"parcel:{parcel_id}:{key_suffix}"

        if provider == "planetary_computer":
            active_existing = db.execute(
                select(Job)
                .where(
                    Job.dedupe_key == dedupe_key,
                    Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]),
                )
                .limit(1)
            ).scalar_one_or_none()
            if active_existing is None:
                try:
                    QuotaService.assert_stac_job_quota(db, farm_id)
                except AppError:
                    if raise_on_stac_quota:
                        raise
                    summary.append(
                        EnrichmentSummaryItem(
                            job_type=job_type,
                            provider=provider,
                            status="quota_exceeded",
                            job_id=None,
                        )
                    )
                    continue

        job, deduplicated = resolved_dispatcher.enqueue_unique(
            db,
            job_type=job_type,
            dedupe_key=dedupe_key,
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_id,
            provider=provider,
            triggered_by_user_id=triggered_by_user_id,
            stage_label="queued",
            progress_pct=0,
            payload={
                "parcel_id": str(parcel_id),
                "farm_id": str(farm_id),
                "trigger_reason": trigger_reason,
                "force_refresh": force_refresh,
            },
        )

        briefs.append(
            JobBrief(
                id=job.id,
                job_type=job.job_type,
                provider=job.provider,
                status=job.status,
                deduplicated=deduplicated,
            )
        )
        summary_status: Literal["queued", "running", "deduplicated", "quota_exceeded"]
        if deduplicated:
            summary_status = "running" if job.status == JobStatus.RUNNING else "deduplicated"
        else:
            summary_status = "queued"
            newly_queued.append(job)

        summary.append(
            EnrichmentSummaryItem(
                job_type=job.job_type,
                provider=provider,
                status=summary_status,
                job_id=job.id,
            )
        )

    return briefs, summary, newly_queued


def get_job_for_user(
    db: Session,
    *,
    job_id: uuid.UUID,
    user_id: uuid.UUID,
) -> JobResponse:
    """Fetch a single job after verifying farm membership BOLA permissions."""
    job = db.get(Job, job_id)
    if job is None:
        raise AppError(status_code=404, code="not_found", message="Job not found.")
    if job.farm_id is None:
        raise AppError(
            status_code=403,
            code="insufficient_scope",
            message="System jobs cannot be accessed via farm endpoints.",
        )
    authorize_farm_access(db, user_id, job.farm_id, FarmPermission.FARM_READ)
    return job_to_response(job)


def retry_job_for_user(
    db: Session,
    *,
    job_id: uuid.UUID,
    actor: User,
    request_id: str,
    ip_address: str,
    dispatcher: JobDispatcher,
) -> JobResponse:
    """Retry a failed or dead-letter job with BOLA, state, dedupe, and STAC quota checks."""
    job = db.execute(
        select(Job)
        .where(Job.id == job_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if job is None:
        raise AppError(status_code=404, code="not_found", message="Job not found.")
    if job.farm_id is None:
        raise AppError(
            status_code=403,
            code="insufficient_scope",
            message="System jobs cannot be retried via farm endpoints.",
        )

    authorize_farm_access(db, actor.id, job.farm_id, FarmPermission.ANALYSIS_TRIGGER)

    if job.resource_type == "parcel" and job.resource_id is not None:
        parcel = db.execute(
            select(Parcel)
            .where(Parcel.id == job.resource_id, Parcel.archived_at.is_(None))
            .limit(1)
        ).scalar_one_or_none()
        if parcel is None:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Parcel not found.",
            )

    if job.status not in (JobStatus.FAILED, JobStatus.DEAD_LETTER):
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message=(
                f"Only failed or dead_letter jobs can be retried "
                f"(current status: {job.status.value})."
            ),
            details={"status": job.status.value},
        )

    if job.dedupe_key is not None:
        active_conflict = db.execute(
            select(Job.id)
            .where(
                Job.dedupe_key == job.dedupe_key,
                Job.id != job.id,
                Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]),
            )
            .limit(1)
        ).scalar_one_or_none()
        if active_conflict is not None:
            raise AppError(
                status_code=409,
                code="duplicate_or_state_conflict",
                message="An active job with the same dedupe key is already queued or running.",
                details={"active_job_id": str(active_conflict)},
            )

    if QuotaService.is_stac_job_type(job.job_type):
        QuotaService.assert_stac_job_quota(db, job.farm_id)

    now = datetime.now(UTC)
    job.status = JobStatus.QUEUED
    job.attempts = 0
    job.progress_pct = 0
    job.stage_label = "queued"
    job.available_at = now
    job.started_at = None
    job.finished_at = None
    job.error_code = None
    job.error_message = None
    job.triggered_by_user_id = actor.id

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=job.farm_id,
        action="job.retry",
        resource_type="job",
        resource_id=str(job.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"job_type": job.job_type, "provider": job.provider},
    )
    db.commit()
    dispatcher.dispatch_after_commit(job)
    db.refresh(job)
    return job_to_response(job)


def list_farm_jobs(
    db: Session,
    *,
    farm_id: uuid.UUID,
    limit: int,
    offset: int,
    status_filter: JobStatus | None = None,
    job_type: str | None = None,
    provider: str | None = None,
) -> JobListResponse:
    """List paginated jobs belonging to a farm with optional status/type/provider filters."""
    filters: list[object] = [Job.farm_id == farm_id]
    if status_filter is not None:
        filters.append(Job.status == status_filter)
    if job_type is not None:
        filters.append(Job.job_type == job_type)
    if provider is not None:
        filters.append(Job.provider == provider)

    total = int(
        db.execute(select(func.count(Job.id)).where(*filters)).scalar_one() or 0  # type: ignore[arg-type]
    )
    rows = list(
        db.execute(
            select(Job)
            .where(*filters)  # type: ignore[arg-type]
            .order_by(Job.created_at.desc(), Job.id.asc())
            .limit(limit)
            .offset(offset)
        ).scalars().all()
    )
    return JobListResponse(
        items=[job_to_response(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def list_parcel_jobs(
    db: Session,
    *,
    parcel: Parcel,
    limit: int,
    offset: int,
) -> ParcelJobsResponse:
    """Return latest job per job_type plus paginated recent job history for a parcel."""
    base_filter = (
        Job.farm_id == parcel.farm_id,
        Job.resource_type == "parcel",
        Job.resource_id == parcel.id,
    )

    total = int(
        db.execute(select(func.count(Job.id)).where(*base_filter)).scalar_one() or 0
    )

    page_rows = list(
        db.execute(
            select(Job)
            .where(*base_filter)
            .order_by(Job.created_at.desc(), Job.id.asc())
            .limit(limit)
            .offset(offset)
        ).scalars().all()
    )

    all_recent_for_latest = list(
        db.execute(
            select(Job)
            .where(*base_filter)
            .order_by(Job.created_at.desc(), Job.id.asc())
        ).scalars().all()
    )
    latest_by_type: dict[str, JobResponse] = {}
    for row in all_recent_for_latest:
        if row.job_type not in latest_by_type:
            latest_by_type[row.job_type] = job_to_response(row)

    return ParcelJobsResponse(
        parcel_id=parcel.id,
        latest_by_type=latest_by_type,
        items=[job_to_response(row) for row in page_rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def refresh_parcel_enrichment(
    db: Session,
    *,
    parcel: Parcel,
    actor: User,
    payload: ParcelEnrichmentRefreshRequest,
    request_id: str,
    ip_address: str,
    dispatcher: JobDispatcher,
) -> ParcelEnrichmentRefreshResponse:
    """Manually trigger or deduplicate enrichment jobs for an active parcel."""
    briefs, summary, new_jobs = enqueue_parcel_enrichment_jobs(
        db,
        farm_id=parcel.farm_id,
        parcel_id=parcel.id,
        triggered_by_user_id=actor.id,
        trigger_reason="manual_refresh",
        providers=payload.providers,
        force_refresh=payload.force_refresh,
        dispatcher=dispatcher,
        raise_on_stac_quota=True,
    )

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=parcel.farm_id,
        action="parcel.enrichment_refresh",
        resource_type="parcel",
        resource_id=str(parcel.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "providers": [item.provider for item in summary],
            "force_refresh": payload.force_refresh,
            "queued_count": len(new_jobs),
        },
    )
    db.commit()
    dispatcher.dispatch_pending(new_jobs)

    return ParcelEnrichmentRefreshResponse(
        parcel_id=parcel.id,
        jobs=briefs,
        enrichment_summary=summary,
    )


def list_provider_statuses(db: Session) -> ProviderStatusListResponse:
    """Return sanitized external provider circuit states without secret URLs or traces."""
    rows = list(db.execute(select(ProviderCircuit)).scalars().all())
    by_provider = {row.provider: row for row in rows}

    ordered_names = list(KNOWN_PROVIDERS) + sorted(
        p for p in by_provider if p not in KNOWN_PROVIDERS
    )
    items: list[ProviderCircuitStatusItem] = []
    open_count = 0

    for name in ordered_names:
        row = by_provider.get(name)
        if row is not None:
            if row.state == CircuitState.OPEN:
                open_count += 1
            items.append(
                ProviderCircuitStatusItem(
                    provider=row.provider,
                    state=row.state,
                    consecutive_failures=int(row.consecutive_failures),
                    failure_threshold=int(row.failure_threshold),
                    cooldown_until=row.cooldown_until,
                    last_success_at=row.last_success_at,
                    last_failure_at=row.last_failure_at,
                    last_error_code=row.last_error_code,
                )
            )
        else:
            policy = DEFAULT_PROVIDER_POLICIES.get(name)
            items.append(
                ProviderCircuitStatusItem(
                    provider=name,
                    state=CircuitState.CLOSED,
                    consecutive_failures=0,
                    failure_threshold=policy.failure_threshold if policy else 4,
                    cooldown_until=None,
                    last_success_at=None,
                    last_failure_at=None,
                    last_error_code=None,
                )
            )

    return ProviderStatusListResponse(
        items=items,
        open_count=open_count,
        checked_at_utc=datetime.now(UTC),
    )
