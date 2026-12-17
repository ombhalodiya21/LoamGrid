# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.adapters.storage import StorageAdapter
from loamgrid_core.config import Settings
from loamgrid_core.models.infra import Job, JobStatus
from loamgrid_worker.handlers.system import handle_noop_health

logger = logging.getLogger(__name__)

JobHandler = Callable[[Job, "WorkerContext"], dict[str, Any]]


class UnknownJobTypeError(RuntimeError):
    """Raised when no handler is registered for a queued job_type."""


@dataclass(slots=True)
class WorkerContext:
    """Shared dependencies passed to worker job handlers."""

    settings: Settings
    storage_adapter: StorageAdapter
    session_factory: sessionmaker[Session] | None = None


def compute_backoff_seconds(attempts: int) -> int:
    """Compute exponential retry delay: 2^attempts * 30s."""
    return int((2 ** max(1, attempts)) * 30)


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
                job.error_message = (
                    f"Job exceeded stale timeout ({timeout_s}s) while in running state."
                )
                if job.attempts >= job.max_attempts:
                    job.status = JobStatus.DEAD_LETTER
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

    def claim_next_job(self) -> Job | None:
        """Claim one eligible queued job in a short transaction and release lock immediately."""
        with self.session_factory() as session:
            stmt = (
                select(Job)
                .where(
                    Job.status == JobStatus.QUEUED,
                    Job.available_at <= func.now(),
                )
                .order_by(Job.available_at.asc())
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
            session.commit()
            session.refresh(job)
            return job

    def process_next(self) -> bool:
        """Claim a job, run its handler outside any DB transaction, then persist outcome."""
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
            result = handler(claimed, self.context)
        except Exception as exc:  # noqa: BLE001
            with self.session_factory() as session:
                failed_job = session.get(Job, job_id)
                if failed_job is not None:
                    now = datetime.now(UTC)
                    failed_job.error_code = type(exc).__name__
                    failed_job.error_message = str(exc)[:2000]
                    if failed_job.attempts >= failed_job.max_attempts:
                        failed_job.status = JobStatus.DEAD_LETTER
                        failed_job.finished_at = now
                        logger.error(
                            "Job %s (%s) moved to dead_letter after %s attempts: %s",
                            failed_job.id,
                            failed_job.job_type,
                            failed_job.attempts,
                            type(exc).__name__,
                        )
                    else:
                        backoff_s = compute_backoff_seconds(failed_job.attempts)
                        failed_job.status = JobStatus.QUEUED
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

    def drain(self, *, max_jobs: int = 50) -> int:
        """Reclaim stale jobs, then drain up to max_jobs queued jobs."""
        self.reclaim_stale_jobs()
        processed = 0
        while processed < max_jobs:
            if not self.process_next():
                break
            processed += 1
        return processed
