# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from loamgrid_core.models.analytics import CropRotationFamily, RollupCalibrationStatus
from loamgrid_core.provenance import ProvenancedResponse


class RollupCurrencyEconomicsItem(BaseModel):
    """Exact 2-decimal currency-isolated economic summary for one parcel season."""

    model_config = ConfigDict(extra="forbid")

    currency_code: str
    direct_cost: str | None = None
    cost_per_ha: str | None = None
    gross_revenue: str | None = None
    revenue_per_ha: str | None = None
    net_margin: str | None = None
    margin_per_ha: str | None = None
    breakeven_yield_t_ha: str | None = None
    economics_status: Literal[
        "computed", "cost_only_missing_revenue", "revenue_only_missing_cost"
    ]


class YoyDeltaItem(BaseModel):
    """Exact Decimal year-over-year absolute and percentage delta."""

    model_config = ConfigDict(extra="forbid")

    absolute_delta: str
    pct_delta: str | None = None


class YearlyCurrencySeriesItem(BaseModel):
    """Farm-level yearly financial metrics isolated to a single ISO-4217 currency."""

    model_config = ConfigDict(extra="forbid")

    currency_code: str
    direct_cost: str | None = None
    cost_per_ha: str | None = None
    gross_revenue: str | None = None
    revenue_per_ha: str | None = None
    net_margin: str | None = None
    margin_per_ha: str | None = None
    economics_status: Literal[
        "computed", "cost_only_missing_revenue", "revenue_only_missing_cost", "insufficient_inputs"
    ]
    yoy_margin_per_ha_delta: YoyDeltaItem | None = None


class ParcelSeasonRollupItem(BaseModel):
    """Materialized multi-season agronomic, spectral, calibration, and economic row."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    parcel_id: uuid.UUID
    parcel_code: str
    parcel_name: str
    season_id: uuid.UUID
    season_year: int
    crop_name: str
    crop_slug: str
    crop_family: CropRotationFamily
    sowing_date: date | None = None
    harvest_date: date | None = None
    parcel_area_ha: str
    harvest_count: int
    total_harvest_kg: str | None = None
    yield_t_ha: str | None = None
    phi_warning_count: int
    water_balance_status: str
    water_balance_days_computed: int
    total_precip_mm: str | None = None
    effective_precip_mm: str | None = None
    irrigation_mm: str | None = None
    total_et0_mm: str | None = None
    total_etc_mm: str | None = None
    peak_deficit_mm: str | None = None
    total_gdd: str | None = None
    water_use_efficiency_kg_m3: str | None = None
    calibration_status: RollupCalibrationStatus
    calibration_source: str | None = None
    taw_mm_used: float
    ready_scene_count: int
    cloudy_scene_count: int
    peak_ndvi: float | None = None
    peak_ndvi_date: date | None = None
    mean_ndvi: float | None = None
    integrated_ndvi: float | None = None
    peak_ndmi: float | None = None
    mean_ndmi: float | None = None
    spectral_20m_disclosed: bool
    applied_n_kg_ha: str
    applied_p2o5_kg_ha: str
    applied_k2o_kg_ha: str
    application_count: int
    scouting_event_count: int
    economics_by_currency: list[RollupCurrencyEconomicsItem] = Field(default_factory=list)
    is_stale: bool
    method_version: str
    computed_at: datetime


class YearlyFarmSeriesPoint(BaseModel):
    """Area-weighted yearly summary on a continuous year axis with explicit null gaps."""

    model_config = ConfigDict(extra="forbid")

    season_year: int
    has_seasons: bool
    season_count: int
    parcel_count: int
    total_area_ha: str | None = None
    weighted_yield_t_ha: str | None = None
    weighted_wue_kg_m3: str | None = None
    mean_irrigation_mm: str | None = None
    mean_effective_precip_mm: str | None = None
    mean_peak_ndvi: float | None = None
    mean_integrated_ndvi: float | None = None
    calibrated_parcel_count: int
    uncalibrated_parcel_count: int
    calibration_marker: Literal["calibrated", "mixed", "default_uncalibrated", "none"]
    yoy_yield_delta: YoyDeltaItem | None = None
    yoy_wue_delta: YoyDeltaItem | None = None
    economics_by_currency: list[YearlyCurrencySeriesItem] = Field(default_factory=list)


class CropOptionItem(BaseModel):
    """Distinct crop filter metadata derived from farm rollups."""

    model_config = ConfigDict(extra="forbid")

    crop_slug: str
    crop_name: str
    crop_family: CropRotationFamily


class RotationStreakItem(BaseModel):
    """Detected consecutive same-crop streak (>= 2 seasons)."""

    model_config = ConfigDict(extra="forbid")

    crop_slug: str
    crop_name: str
    start_year: int
    end_year: int
    season_count: int


class ParcelRotationSummarySchema(BaseModel):
    """Non-prescriptive rotation diversity and streak summary for a single parcel."""

    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    total_seasons: int
    distinct_crops: list[str]
    distinct_families: list[CropRotationFamily]
    consecutive_same_crop_count: int
    streaks: list[RotationStreakItem] = Field(default_factory=list)
    observations: list[str] = Field(default_factory=list)


class MultiSeasonAnalyticsData(BaseModel):
    """Multi-season yield, WUE, spectral, calibration, and currency-isolated margin payload."""

    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    parcel_id: uuid.UUID | None = None
    selected_currency_code: str | None = None
    available_years: list[int]
    available_crops: list[CropOptionItem]
    available_currencies: list[str]
    parcel_rollups: list[ParcelSeasonRollupItem]
    yearly_farm_series: list[YearlyFarmSeriesPoint]
    rotation_summary: ParcelRotationSummarySchema | None = None


MultiSeasonAnalyticsResponse = ProvenancedResponse[MultiSeasonAnalyticsData]


class RotationCellItem(BaseModel):
    """Single parcel-season cell inside the CropRotationMatrix."""

    model_config = ConfigDict(extra="forbid")

    season_id: uuid.UUID
    season_year: int
    crop_name: str
    crop_slug: str
    crop_family: CropRotationFamily
    yield_t_ha: str | None = None
    calibration_status: RollupCalibrationStatus
    taw_mm_used: float


class ParcelRotationRow(BaseModel):
    """Chronological crop sequence row for one parcel in CropRotationMatrix."""

    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    parcel_code: str
    parcel_name: str
    area_ha: str
    seasons: list[RotationCellItem]
    distinct_crop_count: int
    distinct_family_count: int
    consecutive_same_crop_count: int
    streaks: list[RotationStreakItem] = Field(default_factory=list)
    observations: list[str] = Field(default_factory=list)


class CropRotationMatrixData(BaseModel):
    """Farm-wide parcel x season-year crop rotation history matrix."""

    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    years: list[int]
    parcels: list[ParcelRotationRow]
    parcels_with_streak_count: int


CropRotationMatrixResponse = ProvenancedResponse[CropRotationMatrixData]


class RefreshAnalyticsRequest(BaseModel):
    """Optional request body for refreshing farm season rollups."""

    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID | None = None
    stale_only: bool = False
    async_mode: bool = False


class RefreshAnalyticsResponse(BaseModel):
    """Summary returned after synchronous or queued season rollup refresh."""

    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    async_mode: bool
    job_id: uuid.UUID | None = None
    seasons_computed: int
    stale_cleared: int
    orphans_deleted: int
    computed_at: datetime
