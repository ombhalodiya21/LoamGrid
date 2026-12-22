# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from loamgrid_api.schemas.farms import FarmLocationPoint
from loamgrid_api.schemas.jobs import EnrichmentSummaryItem, JobBrief
from loamgrid_core.models.parcels import (
    FarmFeatureCategory,
    FeatureGeometryType,
    IrrigationMethod,
    ParcelStatus,
    SeasonStatus,
)


def _clean_text(value: str, *, field_name: str, min_len: int = 1, max_len: int = 140) -> str:
    cleaned = " ".join(value.split())
    if len(cleaned) < min_len:
        raise ValueError(f"{field_name} must be at least {min_len} character(s).")
    if len(cleaned) > max_len:
        raise ValueError(f"{field_name} must be {max_len} characters or fewer.")
    return cleaned


class GeoJsonPoint(BaseModel):
    """GeoJSON Point geometry in WGS84."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["Point"]
    coordinates: list[float]


class GeoJsonLineString(BaseModel):
    """GeoJSON LineString geometry in WGS84."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["LineString"]
    coordinates: list[list[float]]


class GeoJsonPolygon(BaseModel):
    """GeoJSON Polygon geometry in WGS84."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["Polygon"]
    coordinates: list[list[list[float]]]


class CropPresetSummary(BaseModel):
    """Seeded FAO-56 baseline crop preset with citation and thermal/Kc curves."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    slug: str
    name: str
    color_key: str
    base_temp_c: float
    upper_temp_c: float
    kc_ini: float
    kc_mid: float
    kc_end: float
    stage_days_json: dict[str, int]
    source_citation: str
    version: str
    region: str


class CropPresetListResponse(BaseModel):
    """List of available FAO-56 crop presets."""

    model_config = ConfigDict(extra="forbid")

    items: list[CropPresetSummary]
    total: int


class SeasonBrief(BaseModel):
    """Compact season descriptor embedded on parcel list items for sidebar rotation display."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    season_year: int
    crop_name: str
    variety: str | None
    crop_preset_id: uuid.UUID | None
    color_key: str | None
    sowing_date: date | None
    expected_harvest_date: date | None
    irrigation_method: IrrigationMethod
    status: SeasonStatus


class SeasonSummary(BaseModel):
    """Full crop season record."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    parcel_id: uuid.UUID
    farm_id: uuid.UUID
    season_year: int
    crop_name: str
    variety: str | None
    crop_preset_id: uuid.UUID | None
    crop_preset_slug: str | None
    color_key: str | None
    sowing_date: date | None
    expected_harvest_date: date | None
    irrigation_method: IrrigationMethod
    status: SeasonStatus
    notes: str | None
    created_at: datetime
    updated_at: datetime


class SeasonListResponse(BaseModel):
    """Paginated list of crop seasons for a parcel."""

    model_config = ConfigDict(extra="forbid")

    items: list[SeasonSummary]
    total: int


class InlineInitialSeasonRequest(BaseModel):
    """Optional inline season created atomically when saving a new parcel."""

    model_config = ConfigDict(extra="forbid")

    season_year: int = Field(default=2026, ge=1900, le=2100)
    crop_name: str = Field(min_length=1, max_length=100)
    variety: str | None = Field(default=None, max_length=100)
    crop_preset_id: uuid.UUID | None = None
    sowing_date: date | None = None
    expected_harvest_date: date | None = None
    irrigation_method: IrrigationMethod = IrrigationMethod.RAINFED
    status: SeasonStatus = SeasonStatus.ACTIVE
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("crop_name")
    @classmethod
    def _clean_crop_name(cls, value: str) -> str:
        return _clean_text(value, field_name="crop_name", min_len=1, max_len=100)

    @field_validator("variety")
    @classmethod
    def _clean_variety(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None

    @model_validator(mode="after")
    def _validate_dates(self) -> InlineInitialSeasonRequest:
        if (
            self.sowing_date is not None
            and self.expected_harvest_date is not None
            and self.expected_harvest_date < self.sowing_date
        ):
            raise ValueError("expected_harvest_date must be on or after sowing_date.")
        return self


class CreateSeasonRequest(InlineInitialSeasonRequest):
    """Payload for adding a crop season to an existing parcel."""


class UpdateSeasonRequest(BaseModel):
    """Partial update payload for a crop season."""

    model_config = ConfigDict(extra="forbid")

    season_year: int | None = Field(default=None, ge=1900, le=2100)
    crop_name: str | None = Field(default=None, min_length=1, max_length=100)
    variety: str | None = Field(default=None, max_length=100)
    crop_preset_id: uuid.UUID | None = None
    sowing_date: date | None = None
    expected_harvest_date: date | None = None
    irrigation_method: IrrigationMethod | None = None
    status: SeasonStatus | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("crop_name")
    @classmethod
    def _clean_crop_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_text(value, field_name="crop_name", min_len=1, max_len=100)

    @field_validator("variety")
    @classmethod
    def _clean_variety(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None


class ArchiveSeasonResponse(BaseModel):
    """Confirmation payload after soft-archiving a crop season."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    parcel_id: uuid.UUID
    status: Literal["archived"] = "archived"
    archived_at: datetime


class GeometryProvenance(BaseModel):
    """Provenance metadata disclosing geodesic area and local UTM CRS projection."""

    model_config = ConfigDict(extra="forbid")

    area_method: str
    perimeter_crs: str
    centroid_srid: int = 4326


class CreateParcelRequest(BaseModel):
    """Payload for creating a parcel with PostGIS geometry validation and optional initial season."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=140)
    parcel_code: str | None = Field(default=None, min_length=1, max_length=32)
    boundary: dict[str, Any]
    status: ParcelStatus = ParcelStatus.ACTIVE
    notes: str | None = Field(default=None, max_length=2000)
    initial_season: InlineInitialSeasonRequest | None = None

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        return _clean_text(value, field_name="name", min_len=1, max_len=140)

    @field_validator("parcel_code")
    @classmethod
    def _clean_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        if not cleaned:
            return None
        if len(cleaned) > 32:
            raise ValueError("parcel_code must be 32 characters or fewer.")
        return cleaned


class UpdateParcelRequest(BaseModel):
    """Partial update payload for a parcel's metadata, status, or boundary."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=140)
    parcel_code: str | None = Field(default=None, min_length=1, max_length=32)
    boundary: dict[str, Any] | None = None
    status: ParcelStatus | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_text(value, field_name="name", min_len=1, max_len=140)

    @field_validator("parcel_code")
    @classmethod
    def _clean_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("parcel_code cannot be blank.")
        if len(cleaned) > 32:
            raise ValueError("parcel_code must be 32 characters or fewer.")
        return cleaned


class ParcelLabelPoint(BaseModel):
    """Interior label anchor guaranteed to lie strictly inside the parcel polygon."""

    model_config = ConfigDict(extra="forbid")

    longitude: float
    latitude: float


class ParcelSummary(BaseModel):
    """Parcel representation with WGS84 GeoJSON boundary, geodesic metrics, and rotation summaries."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    parcel_code: str
    name: str
    boundary: GeoJsonPolygon
    area_ha: float
    perimeter_m: float
    perimeter_crs_epsg: int
    centroid: FarmLocationPoint
    bbox: list[float] = Field(min_length=4, max_length=4)
    label_point: ParcelLabelPoint
    status: ParcelStatus
    notes: str | None
    active_season: SeasonBrief | None
    previous_season: SeasonBrief | None
    enrichment_jobs: list[JobBrief] = Field(default_factory=list)
    enrichment_summary: list[EnrichmentSummaryItem] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ParcelListResponse(BaseModel):
    """Paginated parcel directory for a farm and selected season year."""

    model_config = ConfigDict(extra="forbid")

    items: list[ParcelSummary]
    total: int
    limit: int
    offset: int
    season_year: int


class ParcelDetailResponse(BaseModel):
    """Full parcel detail including multi-year seasons and geometry provenance."""

    model_config = ConfigDict(extra="forbid")

    parcel: ParcelSummary
    seasons: list[SeasonSummary]
    geometry_provenance: GeometryProvenance


class ArchiveParcelResponse(BaseModel):
    """Confirmation payload after soft-archiving a parcel."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    status: Literal["archived"] = "archived"
    archived_at: datetime


class ImportParcelsRequest(BaseModel):
    """Validated GeoJSON Feature or FeatureCollection import request."""

    model_config = ConfigDict(extra="forbid")

    geojson: dict[str, Any]
    season_year: int | None = Field(default=None, ge=1900, le=2100)
    all_or_nothing: bool = True


class ImportFeatureError(BaseModel):
    """Actionable per-feature error returned during GeoJSON import validation."""

    model_config = ConfigDict(extra="forbid")

    feature_index: int
    feature_name: str | None
    code: str
    message: str


class ImportParcelsResponse(BaseModel):
    """Batch GeoJSON import result with created IDs and per-feature validation report."""

    model_config = ConfigDict(extra="forbid")

    created_parcel_ids: list[uuid.UUID]
    imported_count: int
    rejected_count: int
    errors: list[ImportFeatureError]
    enrichment_jobs: list[JobBrief] = Field(default_factory=list)
    enrichment_summary: list[EnrichmentSummaryItem] = Field(default_factory=list)


class CreateFarmFeatureRequest(BaseModel):
    """Payload for creating a permanent farm infrastructure feature."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=140)
    category: FarmFeatureCategory
    geometry: dict[str, Any]
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        return _clean_text(value, field_name="name", min_len=1, max_len=140)


class UpdateFarmFeatureRequest(BaseModel):
    """Partial update payload for a permanent farm feature."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=140)
    category: FarmFeatureCategory | None = None
    geometry: dict[str, Any] | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_text(value, field_name="name", min_len=1, max_len=140)


class FarmFeatureSummary(BaseModel):
    """Permanent farm feature summary with typed WGS84 GeoJSON geometry."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    name: str
    category: FarmFeatureCategory
    geometry_type: FeatureGeometryType
    geometry: GeoJsonPoint | GeoJsonLineString | GeoJsonPolygon
    notes: str | None
    created_at: datetime
    updated_at: datetime


class FarmFeatureListResponse(BaseModel):
    """Paginated list of permanent farm features."""

    model_config = ConfigDict(extra="forbid")

    items: list[FarmFeatureSummary]
    total: int
    limit: int
    offset: int


class ArchiveFarmFeatureResponse(BaseModel):
    """Confirmation payload after soft-archiving a farm feature."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    status: Literal["archived"] = "archived"
    archived_at: datetime
