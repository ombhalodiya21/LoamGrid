# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from loamgrid_core.models.infra import JobStatus
from loamgrid_core.models.satellite import SpectralIndexCode
from loamgrid_core.models.zones import ZoneClusteringMethod, ZoneMapStatus
from loamgrid_core.provenance import ProvenancedResponse
from loamgrid_core.zones.validation import canonical_index_codes, validate_hex_color


class GeoJsonMultiPolygon(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["MultiPolygon"] = "MultiPolygon"
    coordinates: list[list[list[list[float]]]]


class SourceSceneRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene_id: str
    stac_item_id: str
    acquired_at: str
    valid_pixel_fraction: float


class IndexStatSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mean: float
    std: float
    p10: float | None = None
    p90: float | None = None


class CreateZoneMapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=140)
    target_zone_count: int = Field(default=3, ge=3, le=5)
    index_codes: list[SpectralIndexCode] = Field(
        default_factory=lambda: [SpectralIndexCode.NDVI],
        min_length=1,
        max_length=2,
    )
    start_date: date | None = None
    end_date: date | None = None
    season_id: uuid.UUID | None = None
    min_valid_pixel_fraction: float = Field(default=0.50, ge=0.50, le=0.95)
    despeckle_passes: int = Field(default=2, ge=0, le=3)

    @field_validator("title")
    @classmethod
    def _strip_title(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Title cannot be blank.")
        return cleaned

    @field_validator("index_codes")
    @classmethod
    def _dedupe_codes(cls, v: list[SpectralIndexCode]) -> list[SpectralIndexCode]:
        normalized = canonical_index_codes([c.value for c in v])
        return [SpectralIndexCode(c) for c in normalized]


class UpdateZoneMapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=140)

    @field_validator("title")
    @classmethod
    def _strip_title(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Title cannot be blank.")
        return cleaned


class UpdateManagementZoneRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, min_length=1, max_length=80)
    color_hex: str | None = Field(default=None, min_length=7, max_length=7)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("label")
    @classmethod
    def _strip_label(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Zone label cannot be blank.")
        return cleaned

    @field_validator("color_hex")
    @classmethod
    def _check_color(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return validate_hex_color(v)


class MergeZonesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_zone_id: uuid.UUID
    target_zone_id: uuid.UUID
    merged_label: str | None = Field(default=None, min_length=1, max_length=80)
    merged_color_hex: str | None = Field(default=None, min_length=7, max_length=7)

    @field_validator("merged_label")
    @classmethod
    def _strip_merged_label(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Merged zone label cannot be blank.")
        return cleaned

    @field_validator("merged_color_hex")
    @classmethod
    def _check_merged_color(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return validate_hex_color(v)


class ManagementZoneItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    zone_map_id: uuid.UUID
    parcel_id: uuid.UUID
    farm_id: uuid.UUID
    zone_rank: int
    zone_code: str
    label: str
    color_hex: str
    area_ha: float
    area_pct: float
    pixel_count: int
    primary_index_mean: float | None = None
    primary_index_std: float | None = None
    primary_index_p10: float | None = None
    primary_index_p90: float | None = None
    index_stats: dict[str, IndexStatSummary] = Field(default_factory=dict)
    is_user_edited: bool
    merged_from_codes: list[str] = Field(default_factory=list)
    notes: str | None = None
    geometry: GeoJsonMultiPolygon
    created_at: datetime
    updated_at: datetime


class ZoneGeoJsonFeatureProperties(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    zone_id: str
    zone_map_id: str
    zone_rank: int
    zone_code: str
    label: str
    color_hex: str
    area_ha: float
    area_pct: float
    primary_index_mean: float | None = None
    is_user_edited: bool


class ZoneGeoJsonFeature(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["Feature"] = "Feature"
    id: str
    properties: ZoneGeoJsonFeatureProperties
    geometry: GeoJsonMultiPolygon


class ZoneGeoJsonFeatureCollection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[ZoneGeoJsonFeature]


class ZoneMapSummaryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    parcel_id: uuid.UUID
    season_id: uuid.UUID | None = None
    job_id: uuid.UUID | None = None
    title: str
    status: ZoneMapStatus
    clustering_method: ZoneClusteringMethod
    method_version: str
    target_zone_count: int
    actual_zone_count: int
    index_codes: list[str]
    start_date: date
    end_date: date
    min_scenes_required: int
    min_valid_pixel_fraction: float
    despeckle_passes: int
    min_zone_pixels: int
    source_scene_count: int
    source_scenes: list[SourceSceneRef] = Field(default_factory=list)
    effective_native_resolution_m: int
    output_resolution_m: int
    resampling_method: str
    valid_composite_pixel_fraction: float | None = None
    is_user_edited: bool
    status_reason: str | None = None
    assumptions: list[str] = Field(default_factory=list)
    job_status: JobStatus | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ZoneMapCreateData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    zone_map: ZoneMapSummaryItem
    job_id: uuid.UUID | None = None
    deduplicated: bool


class ZoneMapListData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    items: list[ZoneMapSummaryItem]
    total: int
    limit: int
    offset: int


class ZoneMapDetailData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    zone_map: ZoneMapSummaryItem
    zones: list[ManagementZoneItem]
    feature_collection: ZoneGeoJsonFeatureCollection


class ArchiveZoneMapResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    archived: bool
    zone_map_id: uuid.UUID


ZoneMapCreateResponse = ProvenancedResponse[ZoneMapCreateData]
ZoneMapListResponse = ProvenancedResponse[ZoneMapListData]
ZoneMapDetailResponse = ProvenancedResponse[ZoneMapDetailData]
