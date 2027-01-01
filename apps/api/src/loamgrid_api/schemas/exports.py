# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from loamgrid_core.exports import ALL_EXPORT_DOMAINS, DEFAULT_EXPORT_DOMAINS
from loamgrid_core.models.exports import ExportFormat, ExportStatus
from loamgrid_core.models.infra import JobStatus

ExportDomainCode = Literal[
    "parcels",
    "seasons",
    "weather_daily",
    "water_balance",
    "soil_estimates",
    "soil_lab",
    "satellite_indices",
    "telemetry_observed",
    "telemetry_simulated",
    "field_events",
    "application_logs",
    "cost_entries",
    "harvest_records",
    "advisories",
    "parcel_calibrations",
    "season_rollups",
]


class CreateResearchExportRequest(BaseModel):
    """Request payload for queuing an async provenance-complete research export."""

    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    format: ExportFormat
    title: str | None = Field(default=None, max_length=140)
    domains: list[ExportDomainCode] = Field(
        default_factory=lambda: list(DEFAULT_EXPORT_DOMAINS),  # type: ignore[arg-type]
        min_length=1,
    )
    parcel_ids: list[uuid.UUID] | None = None
    start_date: date | None = None
    end_date: date | None = None
    include_farm_features: bool = True
    include_simulated_telemetry: bool = False

    @field_validator("domains")
    @classmethod
    def _validate_domains(cls, value: list[ExportDomainCode]) -> list[ExportDomainCode]:
        deduped = list(dict.fromkeys(value))
        for item in deduped:
            if item not in ALL_EXPORT_DOMAINS:
                raise ValueError(f"Unsupported export domain: {item!r}.")
        return deduped

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None

    @model_validator(mode="after")
    def _validate_dates_and_synthetic_consent(self) -> CreateResearchExportRequest:
        if (
            self.start_date is not None
            and self.end_date is not None
            and self.end_date < self.start_date
        ):
            raise ValueError("end_date must be on or after start_date.")
        if "telemetry_simulated" in self.domains and not self.include_simulated_telemetry:
            raise ValueError(
                "telemetry_simulated requires explicit opt-in via include_simulated_telemetry=true."
            )
        return self


class ResearchExportFilters(BaseModel):
    """Normalized filter metadata persisted on a ResearchExport."""

    model_config = ConfigDict(extra="forbid")

    parcel_ids: list[uuid.UUID] = Field(default_factory=list)
    start_date: date | None = None
    end_date: date | None = None
    include_farm_features: bool = True
    include_simulated_telemetry: bool = False


class ResearchExportResponse(BaseModel):
    """Research export status, artifact metadata, row counts, and provenance summary."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    requested_by_user_id: uuid.UUID | None
    job_id: uuid.UUID | None
    job_status: JobStatus | None = None
    job_progress_pct: int | None = None
    job_stage_label: str | None = None
    format: ExportFormat
    status: ExportStatus
    title: str
    domains: list[str]
    filters: ResearchExportFilters
    filename: str | None = None
    mime_type: str | None = None
    byte_size: int | None = None
    sha256_checksum: str | None = None
    row_counts: dict[str, int] = Field(default_factory=dict)
    provenance_summary: dict[str, Any] = Field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None
    expires_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ResearchExportListResponse(BaseModel):
    """Paginated list of farm research exports."""

    model_config = ConfigDict(extra="forbid")

    items: list[ResearchExportResponse]
    total: int
    limit: int
    offset: int


class ResearchExportDownloadResponse(BaseModel):
    """Presigned direct-to-storage download response for a succeeded export."""

    model_config = ConfigDict(extra="forbid")

    export_id: uuid.UUID
    filename: str
    mime_type: str
    byte_size: int
    sha256_checksum: str
    download_url: str
    expires_in_seconds: int = 300


class DeleteResearchExportResponse(BaseModel):
    """Confirmation payload after deleting/archiving a research export."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    status: Literal["deleted"] = "deleted"
