# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from loamgrid_core.models.infra import CircuitState, JobStatus

EnrichmentProvider = Literal["open_meteo", "soilgrids", "planetary_computer"]


class JobResponse(BaseModel):
    """Sanitized async job status and result payload."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    job_type: str
    provider: str | None
    farm_id: uuid.UUID | None
    resource_type: str | None
    resource_id: uuid.UUID | None
    dedupe_key: str | None
    triggered_by_user_id: uuid.UUID | None
    status: JobStatus
    progress_pct: int
    stage_label: str | None
    attempts: int
    max_attempts: int
    error_code: str | None
    error_message: str | None
    result: dict[str, Any] | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    available_at: datetime


class JobBrief(BaseModel):
    """Compact summary of an enqueued or deduplicated job."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    job_type: str
    provider: str | None
    status: JobStatus
    deduplicated: bool = False


class EnrichmentSummaryItem(BaseModel):
    """Per-provider outcome summary when parcel enrichment is triggered."""

    model_config = ConfigDict(extra="forbid")

    job_type: str
    provider: str
    status: Literal["queued", "running", "deduplicated", "quota_exceeded"]
    job_id: uuid.UUID | None = None


class JobListResponse(BaseModel):
    """Paginated farm job history response."""

    model_config = ConfigDict(extra="forbid")

    items: list[JobResponse]
    total: int
    limit: int
    offset: int


class ParcelJobsResponse(BaseModel):
    """Latest enrichment state by job_type plus paginated parcel job history."""

    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    latest_by_type: dict[str, JobResponse]
    items: list[JobResponse]
    total: int
    limit: int
    offset: int


class ParcelEnrichmentRefreshRequest(BaseModel):
    """Request body for manually refreshing parcel enrichment jobs."""

    model_config = ConfigDict(extra="forbid")

    providers: list[EnrichmentProvider] | None = Field(default=None, min_length=1, max_length=3)
    force_refresh: bool = False


class ParcelEnrichmentRefreshResponse(BaseModel):
    """Response confirming manual parcel enrichment job queuing/deduplication."""

    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    jobs: list[JobBrief]
    enrichment_summary: list[EnrichmentSummaryItem]


class ProviderCircuitStatusItem(BaseModel):
    """Sanitized circuit-breaker state for an external scientific provider."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    state: CircuitState
    consecutive_failures: int
    failure_threshold: int
    cooldown_until: datetime | None
    last_success_at: datetime | None
    last_failure_at: datetime | None
    last_error_code: str | None


class ProviderStatusListResponse(BaseModel):
    """Snapshot of all external provider circuit-breaker states."""

    model_config = ConfigDict(extra="forbid")

    items: list[ProviderCircuitStatusItem]
    open_count: int
    checked_at_utc: datetime
