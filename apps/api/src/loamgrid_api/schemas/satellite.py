# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from loamgrid_core.models.infra import JobStatus
from loamgrid_core.models.satellite import SatelliteSceneStatus, SpectralIndexCode
from loamgrid_core.provenance import EpistemicBadge, ProvenancedResponse


class IndexSummaryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index_code: SpectralIndexCode
    native_resolution_m: int
    resampling_method: str
    method_version: str
    valid_pixel_count: int
    valid_pixel_fraction: float
    mean_value: float | None = None
    median_value: float | None = None
    std_value: float | None = None
    min_value: float | None = None
    max_value: float | None = None
    p10_value: float | None = None
    p25_value: float | None = None
    p75_value: float | None = None
    p90_value: float | None = None


class RasterDeliveryDescriptor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index_code: SpectralIndexCode
    mode: Literal["webp_overlay", "titiler"]
    overlay_url: str
    bounds_wgs84: list[float] = Field(min_length=4, max_length=4)
    image_coordinates: list[list[float]] = Field(min_length=4, max_length=4)
    mime_type: str
    native_resolution_m: int
    resampling_method: str
    cog_download_url: str | None = None
    cog_byte_size: int | None = None
    color_ramp_version: str | None = None


class SatelliteSceneItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    parcel_id: uuid.UUID
    farm_id: uuid.UUID
    provider: str
    collection: str
    stac_item_id: str
    acquired_at: datetime
    processing_baseline: str | None = None
    stac_cloud_cover_pct: float | None = None
    scl_mask_version: str
    scl_excluded_classes: list[int] = Field(default_factory=list)
    total_parcel_pixels: int
    valid_parcel_pixels: int
    valid_pixel_fraction: float
    cloud_shadow_fraction: float
    nodata_fraction: float
    min_valid_fraction_threshold: float
    status: SatelliteSceneStatus
    epistemic_badge: EpistemicBadge
    unavailable_reason: str | None = None
    retrieved_at: datetime
    is_stale_cache: bool = False
    summaries: list[IndexSummaryItem] = Field(default_factory=list)


class SatelliteSceneListData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    items: list[SatelliteSceneItem] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
    latest_job_status: JobStatus | None = None
    latest_job_error_code: str | None = None


SatelliteSceneListResponse = ProvenancedResponse[SatelliteSceneListData]


class SatelliteSceneDetailData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene: SatelliteSceneItem
    delivery: dict[str, RasterDeliveryDescriptor] = Field(default_factory=dict)


SatelliteSceneDetailResponse = ProvenancedResponse[SatelliteSceneDetailData]


class SpectralTimeseriesPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene_id: uuid.UUID
    stac_item_id: str
    acquired_at: datetime
    status: SatelliteSceneStatus
    epistemic_badge: EpistemicBadge
    valid_pixel_fraction: float
    cloud_shadow_fraction: float
    mean_value: float | None = None
    median_value: float | None = None
    p10_value: float | None = None
    p90_value: float | None = None
    unavailable_reason: str | None = None


class SpectralTimeseriesData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    index_code: SpectralIndexCode
    native_resolution_m: int
    resampling_method: str
    method_version: str
    points: list[SpectralTimeseriesPoint] = Field(default_factory=list)


SpectralTimeseriesResponse = ProvenancedResponse[SpectralTimeseriesData]


class SpectralAnomalyItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_code: Literal["ndmi_drop", "ndvi_drop", "ndre_drop"]
    index_code: Literal["ndmi", "ndvi", "ndre"]
    severity: Literal["inspect", "elevated"]
    title: str
    reason: str
    advisory_boundary_note: str
    current_scene_id: uuid.UUID
    previous_scene_id: uuid.UUID
    current_stac_item_id: str
    previous_stac_item_id: str
    current_acquired_at: datetime
    previous_acquired_at: datetime
    current_valid_pixel_fraction: float
    previous_valid_pixel_fraction: float
    previous_value: float
    current_value: float
    delta_value: float
    threshold_triggered: float
    native_resolution_m: int
    days_between_passes: float
    method_version: str


class SpectralAnomaliesData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    evaluated_ready_scenes: int
    alerts: list[SpectralAnomalyItem] = Field(default_factory=list)


SpectralAnomaliesResponse = ProvenancedResponse[SpectralAnomaliesData]
