# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from loamgrid_core.config import JobDispatchMode, Settings
from loamgrid_core.models.infra import Job, JobStatus

logger = logging.getLogger(__name__)


class JobDispatcher:
    """Swappable job dispatcher persisting jobs to PostgreSQL with optional GitHub trigger."""

    def __init__(
        self,
        *,
        mode: JobDispatchMode = "postgres_poll",
        github_repo: str | None = None,
        github_token: str | None = None,
        dispatch_timeout_s: float = 5.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.mode = mode
        self.github_repo = github_repo
        self.github_token = github_token
        self.dispatch_timeout_s = dispatch_timeout_s
        self._http_client = http_client

    def enqueue(
        self,
        session: Session,
        *,
        job_type: str,
        payload: dict[str, Any] | None = None,
        farm_id: uuid.UUID | None = None,
        resource_type: str | None = None,
        resource_id: uuid.UUID | None = None,
        dedupe_key: str | None = None,
        provider: str | None = None,
        triggered_by_user_id: uuid.UUID | None = None,
        stage_label: str | None = None,
        progress_pct: int = 0,
        max_attempts: int = 3,
        available_at: datetime | None = None,
    ) -> Job:
        """Insert a queued job row inside the caller's database transaction."""
        job = Job(
            job_type=job_type,
            provider=provider,
            farm_id=farm_id,
            resource_type=resource_type,
            resource_id=resource_id,
            dedupe_key=dedupe_key,
            triggered_by_user_id=triggered_by_user_id,
            status=JobStatus.QUEUED,
            progress_pct=progress_pct,
            stage_label=stage_label,
            payload=payload or {},
            max_attempts=max_attempts,
            available_at=available_at or datetime.now(UTC),
        )
        session.add(job)
        session.flush()
        return job

    def enqueue_unique(
        self,
        session: Session,
        *,
        job_type: str,
        dedupe_key: str | None,
        payload: dict[str, Any] | None = None,
        farm_id: uuid.UUID | None = None,
        resource_type: str | None = None,
        resource_id: uuid.UUID | None = None,
        provider: str | None = None,
        triggered_by_user_id: uuid.UUID | None = None,
        stage_label: str | None = None,
        progress_pct: int = 0,
        max_attempts: int = 3,
        available_at: datetime | None = None,
    ) -> tuple[Job, bool]:
        """Enqueue a job or return an existing active (queued/running) job matching dedupe_key."""
        if dedupe_key is not None:
            existing = session.execute(
                select(Job)
                .where(
                    Job.dedupe_key == dedupe_key,
                    Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]),
                )
                .limit(1)
                .execution_options(populate_existing=True)
            ).scalar_one_or_none()
            if existing is not None:
                return existing, True

        try:
            with session.begin_nested():
                job = self.enqueue(
                    session,
                    job_type=job_type,
                    payload=payload,
                    farm_id=farm_id,
                    resource_type=resource_type,
                    resource_id=resource_id,
                    dedupe_key=dedupe_key,
                    provider=provider,
                    triggered_by_user_id=triggered_by_user_id,
                    stage_label=stage_label,
                    progress_pct=progress_pct,
                    max_attempts=max_attempts,
                    available_at=available_at,
                )
                return job, False
        except IntegrityError:
            if dedupe_key is None:
                raise
            existing = session.execute(
                select(Job)
                .where(
                    Job.dedupe_key == dedupe_key,
                    Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]),
                )
                .limit(1)
                .execution_options(populate_existing=True)
            ).scalar_one_or_none()
            if existing is not None:
                return existing, True
            raise

    def dispatch_after_commit(self, job: Job) -> bool:
        """Trigger GitHub repository_dispatch when configured; never raise on transient failures."""
        if self.mode != "github_dispatch":
            return False
        if not self.github_repo or not self.github_token:
            logger.warning("github_dispatch enabled without repo/token; relying on poll fallback")
            return False

        url = f"https://api.github.com/repos/{self.github_repo}/dispatches"
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self.github_token}",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        body = {
            "event_type": "loamgrid-job-queued",
            "client_payload": {
                "job_id": str(job.id),
                "job_type": job.job_type,
            },
        }

        try:
            if self._http_client is not None:
                response = self._http_client.post(
                    url,
                    headers=headers,
                    json=body,
                    timeout=self.dispatch_timeout_s,
                )
            else:
                with httpx.Client(timeout=self.dispatch_timeout_s) as client:
                    response = client.post(url, headers=headers, json=body)
            if response.status_code >= 400:
                logger.warning(
                    "github_dispatch returned HTTP %s for job %s; cron drain remains active",
                    response.status_code,
                    job.id,
                )
                return False
            return True
        except httpx.HTTPError as exc:
            logger.warning(
                "github_dispatch request failed (%s) for job %s; cron drain remains active",
                type(exc).__name__,
                job.id,
            )
            return False

    def dispatch_pending(self, jobs: Sequence[Job]) -> bool:
        """Trigger a single GitHub drain dispatch for a batch of newly queued jobs."""
        if not jobs:
            return False
        return self.dispatch_after_commit(jobs[0])


def create_job_dispatcher(settings: Settings) -> JobDispatcher:
    """Construct JobDispatcher from validated application settings."""
    return JobDispatcher(
        mode=settings.JOB_DISPATCH_MODE,
        github_repo=settings.GITHUB_DISPATCH_REPO,
        github_token=(
            settings.GITHUB_DISPATCH_TOKEN.get_secret_value()
            if settings.GITHUB_DISPATCH_TOKEN is not None
            else None
        ),
    )
