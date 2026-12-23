# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from loamgrid_core.models.infra import JobStatus
from loamgrid_core.models.weather import WaterBalanceStatus, WeatherDataKind
from loamgrid_core.provenance import ProvenancedResponse


class WeatherDailyItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    local_date: date
    observed_at: datetime
    provider: str
    data_kind: WeatherDataKind
    temp_c: float | None = None
    tmin_c: float | None = None
    tmax_c: float | None = None
    rh_pct: float | None = None
    rh_min_pct: float | None = None
    rh_max_pct: float | None = None
    precip_mm: float | None = None
    precip_prob_pct: float | None = None
    wind_10m_ms: float | None = None
    wind_gust_10m_ms: float | None = None
    wind_2m_ms: float | None = None
    solar_rad_mj_m2: float | None = None
    elevation_m: float | None = None
    is_stale_cache: bool = False


class ParcelWeatherData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    timezone: str
    elevation_m: float | None = None
    is_stale_cache: bool = False
    latest_job_status: JobStatus | None = None
    latest_job_error_code: str | None = None
    forecast_days: list[WeatherDailyItem] = Field(default_factory=list)
    reanalysis_days: list[WeatherDailyItem] = Field(default_factory=list)
    observed_days: list[WeatherDailyItem] = Field(default_factory=list)


ParcelWeatherResponse = ProvenancedResponse[ParcelWeatherData]


class SprayWindowHourItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observed_at: datetime
    local_time_label: str
    status: Literal["go", "caution", "avoid", "unavailable"]
    temp_c: float | None = None
    rh_pct: float | None = None
    wet_bulb_c: float | None = None
    delta_t_c: float | None = None
    wind_10m_kmh: float | None = None
    wind_gust_10m_kmh: float | None = None
    precip_mm: float | None = None
    precip_prob_pct: float | None = None
    reasons: list[str] = Field(default_factory=list)


class SprayWindowsData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    timezone: str
    status: Literal["ready", "unavailable"]
    is_stale_cache: bool = False
    go_hours: int = 0
    caution_hours: int = 0
    avoid_hours: int = 0
    unavailable_hours: int = 0
    thresholds: dict[str, float] = Field(default_factory=dict)
    hours: list[SprayWindowHourItem] = Field(default_factory=list)


SprayWindowsResponse = ProvenancedResponse[SprayWindowsData]


class WaterBalanceDayItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    balance_date: date
    weather_data_kind: WeatherDataKind
    weather_provider: str
    et0_mm: float | None = None
    kc: float | None = None
    etc_mm: float | None = None
    crop_stage: str | None = None
    precip_mm: float | None = None
    effective_precip_mm: float | None = None
    irrigation_mm: float = 0.0
    daily_balance_mm: float | None = None
    cumulative_deficit_mm: float | None = None
    status: WaterBalanceStatus
    missing_inputs: list[str] = Field(default_factory=list)


class WaterBalanceData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    season_id: uuid.UUID | None = None
    season_year: int | None = None
    crop_name: str | None = None
    sowing_date: date | None = None
    status: Literal["computed", "insufficient_inputs", "unavailable", "pre_sowing"]
    is_stale_cache: bool = False
    total_et0_mm: float | None = None
    total_etc_mm: float | None = None
    total_precip_mm: float | None = None
    total_effective_precip_mm: float | None = None
    latest_cumulative_deficit_mm: float | None = None
    current_crop_stage: str | None = None
    missing_inputs: list[str] = Field(default_factory=list)
    days: list[WaterBalanceDayItem] = Field(default_factory=list)


WaterBalanceResponse = ProvenancedResponse[WaterBalanceData]


class GddDayItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    local_date: date
    tmin_c: float | None = None
    tmax_c: float | None = None
    gdd_daily: float | None = None
    gdd_cumulative: float | None = None
    is_missing: bool = False


class GddData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    season_id: uuid.UUID | None = None
    crop_name: str | None = None
    sowing_date: date | None = None
    status: Literal["computed", "insufficient_inputs", "unavailable", "pre_sowing"]
    is_stale_cache: bool = False
    total_gdd: float | None = None
    base_temp_c: float | None = None
    upper_temp_c: float | None = None
    current_crop_stage: str | None = None
    observed_days: int = 0
    missing_days: int = 0
    missing_inputs: list[str] = Field(default_factory=list)
    days: list[GddDayItem] = Field(default_factory=list)


GddResponse = ProvenancedResponse[GddData]


class DiseaseRuleItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_id: str
    label: str
    triggered: bool
    observed_value: float | None = None
    threshold_summary: str


class DiseaseScreeningData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    risk_level: Literal["low", "moderate", "elevated", "insufficient_inputs"]
    matched_hours: int = 0
    evaluated_hours: int = 0
    precip_48h_mm: float | None = None
    thresholds_used: dict[str, float] = Field(default_factory=dict)
    rules: list[DiseaseRuleItem] = Field(default_factory=list)
    disclaimer: str
    is_stale_cache: bool = False


DiseaseScreeningResponse = ProvenancedResponse[DiseaseScreeningData]
