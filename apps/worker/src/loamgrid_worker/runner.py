# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.adapters.email import EmailAdapter
from loamgrid_core.adapters.storage import StorageAdapter
from loamgrid_core.analytics.rollups import RollupRefreshResult, recompute_season_rollups
from loamgrid_core.benchmarks.aggregator import (
    RecomputeBenchmarksResult,
    recompute_cooperative_benchmarks,
)
from loamgrid_core.config import Settings
from loamgrid_core.models.analytics import SeasonRollup
from loamgrid_core.models.benchmarks import BenchmarkOptIn, CooperativeBenchmark
from loamgrid_core.models.infra import Job, JobStatus
from loamgrid_core.notifications.digest_service import enqueue_due_scheduled_digests
from loamgrid_core.providers.errors import (
    ProviderRateLimitError,
    ProviderUnavailableError,
    sanitize_provider_error,
)
from loamgrid_core.providers.maintenance import (
    AttachmentStagingSweepResult,
    OrphanSweepResult,
    ProviderMaintenanceResult,
    ResearchExportPruneResult,
    VraExportPruneResult,
    prune_expired_provider_records,
    prune_expired_research_exports,
    prune_expired_vra_exports,
    prune_old_mqtt_ingest_logs,
    prune_old_simulated_readings,
    sweep_abandoned_attachment_staging,
    sweep_orphaned_export_objects,
    sweep_orphaned_satellite_objects,
    sweep_orphaned_vra_objects,
)
from loamgrid_worker.handlers.advisories_eval import handle_advisories_evaluate_farm
from loamgrid_worker.handlers.attachment_exif import handle_attachment_sanitize_exif
from loamgrid_worker.handlers.benchmarks_rollup import handle_benchmarks_recompute_cohorts
from loamgrid_worker.handlers.digest_sender import handle_notifications_send_digest
from loamgrid_worker.handlers.registry import validate_job_payload
from loamgrid_worker.handlers.research_export import handle_export_research_bundle
from loamgrid_worker.handlers.satellite_discovery import (
    handle_enrichment_satellite_discovery,
)
from loamgrid_worker.handlers.season_rollups import handle_analytics_refresh_season_rollups
from loamgrid_worker.handlers.soil_baseline import handle_enrichment_soil_baseline
from loamgrid_worker.handlers.system import handle_noop_health
from loamgrid_worker.handlers.vra_export import handle_export_vra_prescription
from loamgrid_worker.handlers.weather_sync import handle_enrichment_weather_sync
from loamgrid_worker.handlers.zone_generation import handle_zones_generate_map

logger = logging.getLogger(__name__)

JobHandler = Callable[[Job, "WorkerContext"], dict[str, Any]]
MIN_RETRY_BACKOFF_SECONDS = 10


class UnknownJobTypeError(RuntimeError):
    """Raised when no handler is registered for a queued job_type."""


class PermanentJobError(RuntimeError):
    """Raised when a job cannot succeed on retry (e.g., archived resource or bad payload)."""

    def __init__(self, *, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message


@dataclass(slots=True)
class WorkerContext:
    """Shared dependencies passed to worker job handlers."""

    settings: Settings
    storage_adapter: StorageAdapter
    session_factory: sessionmaker[Session] | None = None
    email_adapter: EmailAdapter | None = None

    def update_progress(
        self,
        job_id: uuid.UUID,
        *,
        progress_pct: int,
        stage_label: str,
    ) -> None:
        """Persist intermediate job progress outside handler-held transactions."""
        if self.session_factory is None:
            return
        clamped = max(0, min(100, int(progress_pct)))
        with self.session_factory() as session:
            job = session.get(Job, job_id)
            if job is not None:
                job.progress_pct = clamped
                job.stage_label = stage_label[:80]
                session.commit()


def compute_backoff_seconds(attempts: int) -> int:
    """Compute exponential retry delay strictly in the future (>= 10s): 2^attempts * 30s."""
    return max(MIN_RETRY_BACKOFF_SECONDS, int((2 ** max(1, attempts)) * 30))


class JobRunner:
    """Claims queued PostgreSQL jobs atomically and executes handlers outside DB locks."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        context: WorkerContext,
        handlers: dict[str, JobHandler] | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.context = context
        if self.context.session_factory is None:
            self.context.session_factory = session_factory
        self.handlers: dict[str, JobHandler] = handlers or {
            "system.noop_health": handle_noop_health,
            "enrichment.weather_sync": handle_enrichment_weather_sync,
            "enrichment.soil_baseline": handle_enrichment_soil_baseline,
            "enrichment.satellite_discovery": handle_enrichment_satellite_discovery,
            "export.research_bundle": handle_export_research_bundle,
            "attachment.sanitize_exif": handle_attachment_sanitize_exif,
            "advisories.evaluate_farm": handle_advisories_evaluate_farm,
            "notifications.send_digest": handle_notifications_send_digest,
            "zones.generate_map": handle_zones_generate_map,
            "export.vra_prescription": handle_export_vra_prescription,
            "benchmarks.recompute_cohorts": handle_benchmarks_recompute_cohorts,
            "analytics.refresh_season_rollups": handle_analytics_refresh_season_rollups,
        }

    def reclaim_stale_jobs(self, *, now: datetime | None = None) -> int:
        """Requeue or dead-letter jobs stuck in 'running' past JOB_STALE_TIMEOUT_SECONDS."""
        resolved_now = now or datetime.now(UTC)
        timeout_s = self.context.settings.JOB_STALE_TIMEOUT_SECONDS
        cutoff = resolved_now - timedelta(seconds=timeout_s)

        with self.session_factory() as session:
            stmt = (
                select(Job)
                .where(
                    Job.status == JobStatus.RUNNING,
                    Job.started_at.is_not(None),
                    Job.started_at <= cutoff,
                )
                .with_for_update(skip_locked=True)
            )
            stale_jobs = list(session.execute(stmt).scalars().all())
            for job in stale_jobs:
                job.error_code = "worker_timeout_reclaimed"
                job.error_message = sanitize_provider_error(
                    f"Job exceeded stale timeout ({timeout_s}s) while in running state.",
                    max_len=240,
                )
                if job.attempts >= job.max_attempts:
                    job.status = JobStatus.DEAD_LETTER
                    job.stage_label = "dead_letter"
                    job.finished_at = resolved_now
                    logger.error(
                        "Reclaimed stale job %s (%s) -> dead_letter after %s/%s attempts",
                        job.id,
                        job.job_type,
                        job.attempts,
                        job.max_attempts,
                    )
                else:
                    job.status = JobStatus.QUEUED
                    job.stage_label = "reclaimed_queued"
                    job.available_at = resolved_now
                    logger.warning(
                        "Reclaimed stale job %s (%s) -> queued (attempt %s/%s)",
                        job.id,
                        job.job_type,
                        job.attempts,
                        job.max_attempts,
                    )
            session.commit()
            return len(stale_jobs)

    def claim_next_job(self, *, now: datetime | None = None) -> Job | None:
        """Claim one eligible queued job in a short transaction and release lock immediately."""
        resolved_now = now or datetime.now(UTC)
        with self.session_factory() as session:
            stmt = (
                select(Job)
                .where(
                    Job.status == JobStatus.QUEUED,
                    Job.available_at <= resolved_now,
                )
                .order_by(
                    case((Job.job_type == "attachment.sanitize_exif", 0), else_=1),
                    Job.available_at.asc(),
                )
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            job = session.execute(stmt).scalar_one_or_none()
            if job is None:
                session.commit()
                return None

            job.status = JobStatus.RUNNING
            job.started_at = datetime.now(UTC)
            job.attempts += 1
            job.progress_pct = 5
            job.stage_label = "running"
            session.commit()
            session.refresh(job)
            return job

    def process_next(self) -> bool:
        """Claim a job, validate payload, run handler outside DB locks, and persist outcome."""
        claimed = self.claim_next_job()
        if claimed is None:
            return False

        job_id = claimed.id
        handler = self.handlers.get(claimed.job_type)

        try:
            if handler is None:
                raise UnknownJobTypeError(
                    f"No handler registered for job_type={claimed.job_type!r}"
                )
            try:
                validate_job_payload(claimed.job_type, claimed.payload)
            except ValidationError as exc:
                raise PermanentJobError(
                    error_code="invalid_job_payload",
                    message=sanitize_provider_error(
                        f"Invalid payload for {claimed.job_type}: {exc}",
                        max_len=240,
                    ),
                ) from exc
            result = handler(claimed, self.context)
        except PermanentJobError as exc:
            with self.session_factory() as session:
                failed_job = session.get(Job, job_id)
                if failed_job is not None:
                    now = datetime.now(UTC)
                    failed_job.status = JobStatus.FAILED
                    failed_job.stage_label = "failed"
                    failed_job.finished_at = now
                    failed_job.error_code = exc.error_code[:128]
                    failed_job.error_message = sanitize_provider_error(exc.message, max_len=240)
                    logger.warning(
                        "Job %s (%s) permanently failed (%s)",
                        failed_job.id,
                        failed_job.job_type,
                        exc.error_code,
                    )
                    session.commit()
            return True
        except ProviderUnavailableError as exc:
            with self.session_factory() as session:
                failed_job = session.get(Job, job_id)
                if failed_job is not None:
                    now = datetime.now(UTC)
                    failed_job.error_code = (
                        "provider_rate_limited"
                        if isinstance(exc, ProviderRateLimitError)
                        else "provider_unavailable"
                    )
                    failed_job.error_message = sanitize_provider_error(exc.message, max_len=240)
                    if failed_job.attempts >= failed_job.max_attempts:
                        failed_job.status = JobStatus.DEAD_LETTER
                        failed_job.stage_label = "dead_letter"
                        failed_job.finished_at = now
                        logger.error(
                            "Job %s (%s) moved to dead_letter after %s attempts (%s)",
                            failed_job.id,
                            failed_job.job_type,
                            failed_job.attempts,
                            failed_job.error_code,
                        )
                    else:
                        backoff_s = max(
                            MIN_RETRY_BACKOFF_SECONDS,
                            compute_backoff_seconds(failed_job.attempts),
                            exc.retry_after_seconds or 0,
                        )
                        failed_job.status = JobStatus.QUEUED
                        failed_job.stage_label = "retry_scheduled"
                        failed_job.available_at = now + timedelta(seconds=backoff_s)
                        logger.warning(
                            "Job %s (%s) deferred in %ss due to %s",
                            failed_job.id,
                            failed_job.job_type,
                            backoff_s,
                            failed_job.error_code,
                        )
                    session.commit()
            return True
        except Exception as exc:  # noqa: BLE001
            with self.session_factory() as session:
                failed_job = session.get(Job, job_id)
                if failed_job is not None:
                    now = datetime.now(UTC)
                    failed_job.error_code = type(exc).__name__
                    failed_job.error_message = sanitize_provider_error(exc, max_len=240)
                    if failed_job.attempts >= failed_job.max_attempts:
                        failed_job.status = JobStatus.DEAD_LETTER
                        failed_job.stage_label = "dead_letter"
                        failed_job.finished_at = now
                        logger.error(
                            "Job %s (%s) moved to dead_letter after %s attempts: %s",
                            failed_job.id,
                            failed_job.job_type,
                            failed_job.attempts,
                            type(exc).__name__,
                        )
                    else:
                        backoff_s = max(
                            MIN_RETRY_BACKOFF_SECONDS,
                            compute_backoff_seconds(failed_job.attempts),
                        )
                        failed_job.status = JobStatus.QUEUED
                        failed_job.stage_label = "retry_scheduled"
                        failed_job.available_at = now + timedelta(seconds=backoff_s)
                        logger.warning(
                            "Job %s (%s) failed on attempt %s; retrying in %ss (%s)",
                            failed_job.id,
                            failed_job.job_type,
                            failed_job.attempts,
                            backoff_s,
                            type(exc).__name__,
                        )
                    session.commit()
            return True

        with self.session_factory() as session:
            finished_job = session.get(Job, job_id)
            if finished_job is not None:
                finished_job.status = JobStatus.SUCCEEDED
                finished_job.progress_pct = 100
                finished_job.stage_label = "ready"
                finished_job.result = result
                finished_job.finished_at = datetime.now(UTC)
                finished_job.error_code = None
                finished_job.error_message = None
                session.commit()
                logger.info(
                    "Job %s (%s) succeeded on attempt %s",
                    finished_job.id,
                    finished_job.job_type,
                    finished_job.attempts,
                )
        return True

    def prune_provider_records(
        self,
        *,
        stale_grace_days: int = 14,
        rate_window_retention_hours: int = 24,
    ) -> ProviderMaintenanceResult:
        """Prune expired provider_cache rows past grace window and old rate windows."""
        with self.session_factory() as session:
            return prune_expired_provider_records(
                session,
                stale_grace_days=stale_grace_days,
                rate_window_retention_hours=rate_window_retention_hours,
                commit=True,
            )

    def sweep_orphaned_rasters(
        self,
        *,
        prefix: str = "satellite/",
        min_age_hours: int = 24,
        dry_run: bool = False,
    ) -> OrphanSweepResult:
        """Delete unreferenced S3 satellite blobs older than min_age_hours."""
        with self.session_factory() as session:
            return sweep_orphaned_satellite_objects(
                session,
                self.context.storage_adapter,
                prefix=prefix,
                min_age_hours=min_age_hours,
                dry_run=dry_run,
            )

    def prune_simulated_readings(self, *, retention_days: int = 30) -> int:
        """Delete synthetic simulated sensor readings older than retention_days."""
        with self.session_factory() as session:
            return prune_old_simulated_readings(
                session,
                retention_days=retention_days,
                commit=True,
            )

    def prune_mqtt_ingest_logs(self, *, retention_days: int | None = None) -> int:
        """Delete bounded mqtt_ingest_logs rows older than MQTT_LOG_RETENTION_DAYS."""
        days = (
            retention_days
            if retention_days is not None
            else self.context.settings.MQTT_LOG_RETENTION_DAYS
        )
        with self.session_factory() as session:
            return prune_old_mqtt_ingest_logs(
                session,
                retention_days=days,
                commit=True,
            )

    def prune_expired_exports(self) -> ResearchExportPruneResult:
        """Expire past-TTL research exports and delete their S3 artifacts."""
        with self.session_factory() as session:
            return prune_expired_research_exports(
                session,
                self.context.storage_adapter,
                commit=True,
            )

    def sweep_orphaned_exports(
        self,
        *,
        prefix: str = "exports/",
        min_age_hours: int = 24,
        dry_run: bool = False,
    ) -> OrphanSweepResult:
        """Delete unreferenced S3 research export blobs older than min_age_hours."""
        with self.session_factory() as session:
            return sweep_orphaned_export_objects(
                session,
                self.context.storage_adapter,
                prefix=prefix,
                min_age_hours=min_age_hours,
                dry_run=dry_run,
            )

    def prune_expired_vra_exports(self) -> VraExportPruneResult:
        """Expire past-TTL VRA prescription exports and delete their S3 ZIP artifacts."""
        with self.session_factory() as session:
            return prune_expired_vra_exports(
                session,
                self.context.storage_adapter,
                commit=True,
            )

    def sweep_orphaned_vra_objects(
        self,
        *,
        prefix: str = "vra/",
        min_age_hours: int = 24,
        dry_run: bool = False,
    ) -> OrphanSweepResult:
        """Delete unreferenced S3 VRA prescription blobs older than min_age_hours."""
        with self.session_factory() as session:
            return sweep_orphaned_vra_objects(
                session,
                self.context.storage_adapter,
                prefix=prefix,
                min_age_hours=min_age_hours,
                dry_run=dry_run,
            )

    def sweep_abandoned_attachment_staging(
        self,
        *,
        max_age_hours: int | None = None,
        prefix: str = "staging/attachments/",
        dry_run: bool = False,
    ) -> AttachmentStagingSweepResult:
        """Delete abandoned staging attachment blobs and mark stale pending rows rejected."""
        ttl_hours = (
            max_age_hours
            if max_age_hours is not None
            else self.context.settings.ATTACHMENT_STAGING_TTL_HOURS
        )
        with self.session_factory() as session:
            return sweep_abandoned_attachment_staging(
                session,
                self.context.storage_adapter,
                max_age_hours=ttl_hours,
                prefix=prefix,
                dry_run=dry_run,
                commit=True,
            )

    def enqueue_due_digests(
        self,
        *,
        now: datetime | None = None,
        max_enqueued: int | None = None,
    ) -> int:
        """Enqueue scheduled operational email digests due at or past farm local hour."""
        cap = (
            max_enqueued
            if max_enqueued is not None
            else self.context.settings.DIGEST_MAX_PER_DRAIN
        )
        with self.session_factory() as session:
            count = enqueue_due_scheduled_digests(
                session,
                now_utc=now,
                max_enqueued=cap,
            )
            session.commit()
            return count

    def refresh_cooperative_benchmarks_if_stale(
        self,
        *,
        max_age_hours: int = 24,
        now: datetime | None = None,
    ) -> RecomputeBenchmarksResult | None:
        """Recompute cooperative benchmarks if opt-ins changed or cohorts are > max_age_hours old."""
        resolved_now = now or datetime.now(UTC)
        with self.session_factory() as session:
            latest_opt_in = session.execute(
                select(func.max(BenchmarkOptIn.updated_at))
            ).scalar_one_or_none()
            if latest_opt_in is None:
                return None

            latest_computed = session.execute(
                select(func.max(CooperativeBenchmark.computed_at))
            ).scalar_one_or_none()

            if latest_opt_in.tzinfo is None:
                latest_opt_in = latest_opt_in.replace(tzinfo=UTC)
            if latest_computed is not None and latest_computed.tzinfo is None:
                latest_computed = latest_computed.replace(tzinfo=UTC)

            stale_cutoff = resolved_now - timedelta(hours=max_age_hours)
            should_refresh = (
                latest_computed is None
                or latest_opt_in > latest_computed
                or latest_computed <= stale_cutoff
            )
            if not should_refresh:
                return None

            result = recompute_cooperative_benchmarks(session)
            session.commit()
            return result

    def refresh_stale_season_rollups(self, *, max_farms: int = 20) -> list[RollupRefreshResult]:
        """Recompute stale season_rollups for up to max_farms per maintenance sweep."""
        with self.session_factory() as session:
            stale_farm_ids = list(
                session.execute(
                    select(SeasonRollup.farm_id)
                    .where(SeasonRollup.is_stale.is_(True))
                    .distinct()
                    .limit(max_farms)
                )
                .scalars()
                .all()
            )
            if not stale_farm_ids:
                return []
            results: list[RollupRefreshResult] = []
            for fid in stale_farm_ids:
                results.append(recompute_season_rollups(session, fid, stale_only=True))
            session.commit()
            return results

    def drain(
        self,
        *,
        max_jobs: int = 50,
        max_runtime_seconds: float | None = 240.0,
        monotonic_fn: Callable[[], float] | None = None,
    ) -> int:
        """Reclaim stale jobs, then drain up to max_jobs within max_runtime_seconds."""
        clock = monotonic_fn or time.monotonic
        start_time = clock()
        deadline = (
            start_time + max_runtime_seconds
            if max_runtime_seconds is not None and max_runtime_seconds > 0
            else None
        )

        self.reclaim_stale_jobs()
        processed = 0
        while processed < max_jobs:
            if deadline is not None and clock() >= deadline:
                logger.warning(
                    "Worker drain reached max_runtime_seconds=%ss after %s job(s); exiting cleanly",
                    max_runtime_seconds,
                    processed,
                )
                break
            if not self.process_next():
                break
            processed += 1
        return processed
