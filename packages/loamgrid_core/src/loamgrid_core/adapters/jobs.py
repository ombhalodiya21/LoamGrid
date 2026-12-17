# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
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
        max_attempts: int = 3,
        available_at: datetime | None = None,
    ) -> Job:
        """Insert a queued job row inside the caller's database transaction."""
        job = Job(
            job_type=job_type,
            farm_id=farm_id,
            resource_type=resource_type,
            resource_id=resource_id,
            dedupe_key=dedupe_key,
            status=JobStatus.QUEUED,
            payload=payload or {},
            max_attempts=max_attempts,
            available_at=available_at or datetime.now(UTC),
        )
        session.add(job)
        session.flush()
        return job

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
