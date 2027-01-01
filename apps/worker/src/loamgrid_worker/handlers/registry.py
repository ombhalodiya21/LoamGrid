# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class NoopHealthPayload(BaseModel):
    """Strict payload schema for system.noop_health probe jobs."""

    model_config = ConfigDict(extra="forbid")

    source: str | None = Field(default=None, max_length=128)
    ping: bool | None = None


class ParcelEnrichmentPayload(BaseModel):
    """Strict payload schema shared by parcel enrichment worker jobs."""

    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    farm_id: uuid.UUID | None = None
    trigger_reason: str | None = Field(default=None, max_length=64)
    force_refresh: bool = False


class WeatherSyncPayload(ParcelEnrichmentPayload):
    """Typed payload for enrichment.weather_sync."""

    lookback_days: int = Field(default=30, ge=1, le=180)
    include_nasa_fallback: bool = True


class SoilBaselinePayload(ParcelEnrichmentPayload):
    """Typed payload for enrichment.soil_baseline."""


class SatelliteDiscoveryPayload(ParcelEnrichmentPayload):
    """Typed payload for enrichment.satellite_discovery."""

    lookback_days: int = Field(default=45, ge=1, le=180)
    max_scenes: int = Field(default=6, ge=1, le=20)


class ExportResearchBundlePayload(BaseModel):
    """Strict payload schema for export.research_bundle."""

    model_config = ConfigDict(extra="forbid")

    export_id: uuid.UUID


class SanitizeAttachmentExifPayload(BaseModel):
    """Strict payload schema for attachment.sanitize_exif."""

    model_config = ConfigDict(extra="forbid")

    attachment_id: uuid.UUID


class EvaluateFarmAdvisoriesPayload(BaseModel):
    """Strict payload schema for advisories.evaluate_farm."""

    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    parcel_id: uuid.UUID | None = None


class SendFarmDigestPayload(BaseModel):
    """Strict payload schema for notifications.send_digest."""

    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID
    farm_id: uuid.UUID
    delivery_kind: Literal["scheduled", "test"] = "scheduled"


class GenerateZoneMapPayload(BaseModel):
    """Strict payload schema for zones.generate_map."""

    model_config = ConfigDict(extra="forbid")

    zone_map_id: uuid.UUID


class ExportVraPrescriptionPayload(BaseModel):
    """Strict payload schema for export.vra_prescription."""

    model_config = ConfigDict(extra="forbid")

    prescription_id: uuid.UUID


class RecomputeBenchmarksPayload(BaseModel):
    """Strict payload schema for benchmarks.recompute_cohorts."""

    model_config = ConfigDict(extra="forbid")

    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    crop_slug: str | None = Field(default=None, min_length=1, max_length=80)
    season_year: int | None = Field(default=None, ge=1990, le=2100)


class RefreshSeasonRollupsPayload(BaseModel):
    """Strict payload schema for analytics.refresh_season_rollups."""

    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    parcel_id: uuid.UUID | None = None
    stale_only: bool = True


JOB_PAYLOAD_REGISTRY: dict[str, type[BaseModel]] = {
    "system.noop_health": NoopHealthPayload,
    "enrichment.weather_sync": WeatherSyncPayload,
    "enrichment.soil_baseline": SoilBaselinePayload,
    "enrichment.satellite_discovery": SatelliteDiscoveryPayload,
    "export.research_bundle": ExportResearchBundlePayload,
    "attachment.sanitize_exif": SanitizeAttachmentExifPayload,
    "advisories.evaluate_farm": EvaluateFarmAdvisoriesPayload,
    "notifications.send_digest": SendFarmDigestPayload,
    "zones.generate_map": GenerateZoneMapPayload,
    "export.vra_prescription": ExportVraPrescriptionPayload,
    "benchmarks.recompute_cohorts": RecomputeBenchmarksPayload,
    "analytics.refresh_season_rollups": RefreshSeasonRollupsPayload,
}


def validate_job_payload(job_type: str, payload: Any) -> BaseModel | None:
    """Validate job.payload against the typed registry model when registered."""
    model_cls = JOB_PAYLOAD_REGISTRY.get(job_type)
    if model_cls is None:
        return None
    return model_cls.model_validate(payload)
