# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from loamgrid_core.provenance import ProvenancedResponse


class GeoPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lat: float
    lon: float


class SvgCoordinate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x: float
    y: float


class DemoParcelGeometry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["Polygon"] = "Polygon"
    coordinates: list[list[list[float]]]
    svg_preview_points: list[SvgCoordinate]


class DemoSatellitePassData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene_id: str
    index_code: Literal["NDVI", "NDMI"]
    formula: str
    status: Literal["ready", "unavailable"]
    mean: float | None = None
    p10: float | None = None
    p90: float | None = None
    cloud_cover_pct: float
    valid_pixel_fraction: float
    pixel_count_total: int
    pixel_count_valid: int
    scl_rule_version: str


class DemoWeatherDay(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str
    temp_min_c: float
    temp_max_c: float
    precip_mm: float
    wind_max_ms: float
    et0_mm: float
    spray_window: Literal["favorable", "marginal", "unsuitable"]


class DemoWeatherSummaryData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    window_label: str
    total_precip_mm: float
    mean_et0_mm_day: float
    spray_window_note: str
    days: list[DemoWeatherDay]


class DemoWaterBalanceDay(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str
    et0_mm: float
    etc_mm: float | None = None
    root_zone_depletion_mm: float | None = None
    gdd_cumulative: float | None = None


class DemoWaterBalanceData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ready", "insufficient_inputs"]
    crop_kc_mid: float | None = None
    soil_awc_mm_per_m: float | None = None
    latest_et0_mm: float
    latest_etc_mm: float | None = None
    latest_depletion_mm: float | None = None
    latest_gdd_cumulative: float | None = None
    daily_series: list[DemoWaterBalanceDay] = Field(default_factory=list)


class DemoSoilDepthHorizon(BaseModel):
    model_config = ConfigDict(extra="forbid")

    depth_interval_cm: Literal["0-5", "5-15", "15-30", "30-60", "60-100", "100-200"]
    soc_q05_g_kg: float
    soc_q50_g_kg: float
    soc_q95_g_kg: float
    ph_q50: float
    clay_pct_q50: float


class DemoSoilBaselineData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_scale_m: float
    horizons: list[DemoSoilDepthHorizon]


class DemoSoilLabAssayData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sample_code: str
    sampled_on: str
    depth_interval_cm: str
    lab_name: str
    analytical_method: str
    soc_g_kg: float
    ph_h2o: float
    available_p_mg_kg: float


class DemoComparisonSeries(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dates: list[str]
    modeled_vwc_pct: list[float | None]
    measured_vwc_pct: list[float | None]
    modeled_provenance: ProvenancedResponse[str]
    measured_provenance: ProvenancedResponse[str]


class DemoAdvisoryData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    advisory_id: str
    severity: Literal["inspect", "caution", "info"]
    title: str
    summary: str
    rule_code: str
    thresholds: list[str]
    linked_scene_id: str | None = None
    linked_metric_delta: str | None = None


class DemoScoutingLog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    log_id: str
    occurred_at: datetime
    event_type: Literal["scouting", "irrigation", "observation"]
    title: str
    notes: str
    observer_role: str


class DemoParcel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: str
    name: str
    code: str
    area_ha: float
    perimeter_m: float
    crop_name: str
    growth_stage: str
    previous_crop: str
    crop_color_hex: str
    status_tone: Literal["nominal", "inspect"]
    centroid: GeoPoint
    geometry: DemoParcelGeometry
    satellite_passes: list[ProvenancedResponse[DemoSatellitePassData]]
    weather_summary: ProvenancedResponse[DemoWeatherSummaryData]
    water_balance: ProvenancedResponse[DemoWaterBalanceData]
    soil_baseline: ProvenancedResponse[DemoSoilBaselineData]
    soil_lab_assay: ProvenancedResponse[DemoSoilLabAssayData]
    soil_moisture_comparison: DemoComparisonSeries
    advisories: list[ProvenancedResponse[DemoAdvisoryData]]
    scouting_logs: list[DemoScoutingLog]


class DemoWorkspaceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: str
    farm_name: str
    region_label: str
    is_read_only: Literal[True] = True
    seed_notice: str
    generated_at: datetime
    request_id: str
    parcels: list[DemoParcel]
