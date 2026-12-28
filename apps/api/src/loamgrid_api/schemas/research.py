# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from loamgrid_core.models.research import CalibrationSource
from loamgrid_core.provenance import ProvenancedResponse

ComparisonIndexCode = Literal["ndvi", "ndmi", "evi", "ndre"]
ExperimentMetricCode = Literal[
    "water_balance",
    "satellite_ndvi",
    "satellite_ndmi",
    "satellite_evi",
    "satellite_ndre",
    "soil",
    "operations_economics",
    "telemetry",
]


def _default_experiment_metrics() -> list[ExperimentMetricCode]:
    return [
        "water_balance",
        "satellite_ndvi",
        "soil",
        "operations_economics",
    ]


class CreateParcelCalibrationRequest(BaseModel):
    """Create or replace an active FAO-56 TAW / Kc calibration override for a parcel or season."""

    model_config = ConfigDict(extra="forbid")

    season_id: uuid.UUID | None = None
    calibration_source: CalibrationSource
    taw_mm: float | None = Field(default=None, ge=20.0, le=350.0)
    root_depth_m: float | None = Field(default=None, ge=0.1, le=3.0)
    kc_ini_override: float | None = Field(default=None, ge=0.15, le=1.60)
    kc_mid_override: float | None = Field(default=None, ge=0.15, le=1.60)
    kc_end_override: float | None = Field(default=None, ge=0.15, le=1.60)
    soil_sample_id: uuid.UUID | None = None
    rationale: str = Field(min_length=3, max_length=1000)

    @field_validator("rationale")
    @classmethod
    def _clean_rationale(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 3:
            raise ValueError("rationale must contain at least 3 non-whitespace characters.")
        return cleaned

    @model_validator(mode="after")
    def _require_at_least_one_parameter(self) -> CreateParcelCalibrationRequest:
        if (
            self.taw_mm is None
            and self.kc_ini_override is None
            and self.kc_mid_override is None
            and self.kc_end_override is None
        ):
            raise ValueError(
                "Provide at least one calibration parameter (taw_mm, kc_ini_override, "
                "kc_mid_override, or kc_end_override)."
            )
        return self


class ParcelCalibrationItem(BaseModel):
    """Persisted parcel or season calibration override record."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    parcel_id: uuid.UUID
    season_id: uuid.UUID | None = None
    calibration_source: CalibrationSource
    taw_mm: float | None = None
    root_depth_m: float | None = None
    kc_ini_override: float | None = None
    kc_mid_override: float | None = None
    kc_end_override: float | None = None
    soil_sample_id: uuid.UUID | None = None
    soil_sample_code: str | None = None
    rationale: str
    is_active: bool
    created_by_user_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class EffectiveCalibrationSummary(BaseModel):
    """Effective FAO-56 parameters currently applied to a parcel or active season."""

    model_config = ConfigDict(extra="forbid")

    is_calibrated: bool
    calibration_id: uuid.UUID | None = None
    calibration_source: str
    taw_mm: float
    root_depth_m: float | None = None
    kc_ini_override: float | None = None
    kc_mid_override: float | None = None
    kc_end_override: float | None = None
    soil_sample_id: uuid.UUID | None = None
    soil_sample_code: str | None = None
    rationale: str | None = None


class ParcelCalibrationsData(BaseModel):
    """Active calibration, effective FAO-56 defaults/overrides, and audit history."""

    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    effective: EffectiveCalibrationSummary
    active_calibration: ParcelCalibrationItem | None = None
    history: list[ParcelCalibrationItem] = Field(default_factory=list)


ParcelCalibrationsResponse = ProvenancedResponse[ParcelCalibrationsData]
ParcelCalibrationMutationResponse = ProvenancedResponse[ParcelCalibrationItem]


class ArchiveCalibrationResponse(BaseModel):
    """Confirmation payload after soft-archiving a parcel calibration override."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    parcel_id: uuid.UUID
    status: Literal["archived"] = "archived"
    recomputed_water_balance_days: int = 0


class ParcelComparisonRequest(BaseModel):
    """Side-by-side comparison query across 2 to 6 parcels within the same farm."""

    model_config = ConfigDict(extra="forbid")

    parcel_ids: list[uuid.UUID] = Field(min_length=2, max_length=6)
    start_date: date | None = None
    end_date: date | None = None
    index_code: ComparisonIndexCode = "ndvi"
    include_simulated_telemetry: bool = False

    @field_validator("parcel_ids")
    @classmethod
    def _validate_unique_parcels(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        deduped = list(dict.fromkeys(value))
        if len(deduped) != len(value):
            raise ValueError("parcel_ids must contain distinct parcel UUIDs.")
        if not (2 <= len(deduped) <= 6):
            raise ValueError("Select between 2 and 6 distinct parcels to compare.")
        return deduped

    @model_validator(mode="after")
    def _validate_dates(self) -> ParcelComparisonRequest:
        if self.start_date is not None and self.end_date is not None:
            if self.end_date < self.start_date:
                raise ValueError("end_date must be on or after start_date.")
            if (self.end_date - self.start_date).days > 730:
                raise ValueError("Comparison date window cannot exceed 730 days.")
        return self


class ComparisonCurrencyEconomicsItem(BaseModel):
    """Currency-isolated operational cost, revenue, and margin summary for one parcel."""

    model_config = ConfigDict(extra="forbid")

    currency_code: str
    total_cost: Decimal
    cost_per_ha: Decimal | None = None
    gross_revenue: Decimal | None = None
    net_margin_per_ha: Decimal | None = None


class ComparisonSatellitePoint(BaseModel):
    """Single acquisition point in a multi-parcel spectral comparison series."""

    model_config = ConfigDict(extra="forbid")

    acquired_date: date
    mean_value: float | None = None
    valid_pixel_fraction: float
    status: str


class ComparisonDeficitPoint(BaseModel):
    """Single daily FAO-56 water balance point in a multi-parcel comparison series."""

    model_config = ConfigDict(extra="forbid")

    balance_date: date
    cumulative_deficit_mm: float | None = None
    et0_mm: float | None = None
    etc_mm: float | None = None
    status: str


class ComparisonParcelSummary(BaseModel):
    """Strict epistemically separated metrics for one parcel in a comparison run."""

    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    parcel_code: str
    name: str
    area_ha: float
    active_crop_name: str | None = None
    taw_source: str
    taw_mm: float
    total_precip_mm: float | None = None
    total_irrigation_mm: float
    total_et0_mm: float | None = None
    total_etc_mm: float | None = None
    latest_deficit_mm: float | None = None
    total_gdd: float | None = None
    water_balance_status: str
    deficit_series: list[ComparisonDeficitPoint] = Field(default_factory=list)
    latest_satellite_mean: float | None = None
    latest_valid_pixel_fraction: float | None = None
    native_resolution_m: int
    ready_scene_count: int
    cloudy_scene_count: int
    satellite_series: list[ComparisonSatellitePoint] = Field(default_factory=list)
    soilgrids_topsoil_ph: float | None = None
    soilgrids_topsoil_soc_g_kg: float | None = None
    lab_sample_count: int
    lab_mean_ph: float | None = None
    lab_mean_oc_pct: float | None = None
    applied_n_kg_ha: float
    applied_p2o5_kg_ha: float
    applied_k2o_kg_ha: float
    scouting_event_count: int
    harvest_yield_t_ha: float | None = None
    economics_by_currency: list[ComparisonCurrencyEconomicsItem] = Field(default_factory=list)
    latest_observed_moisture_pct: float | None = None
    latest_simulated_moisture_pct: float | None = None


class MultiParcelComparisonData(BaseModel):
    """Side-by-side multi-parcel comparison dataset."""

    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    index_code: ComparisonIndexCode
    native_resolution_m: int
    start_date: date | None = None
    end_date: date | None = None
    include_simulated_telemetry: bool = False
    aligned_satellite_dates: list[date] = Field(default_factory=list)
    aligned_water_dates: list[date] = Field(default_factory=list)
    parcels: list[ComparisonParcelSummary] = Field(default_factory=list)


MultiParcelComparisonResponse = ProvenancedResponse[MultiParcelComparisonData]


class CreateResearchExperimentRequest(BaseModel):
    """Save a multi-parcel comparison configuration for repeatable research review."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=2, max_length=140)
    hypothesis_notes: str | None = Field(default=None, max_length=2000)
    parcel_ids: list[uuid.UUID] = Field(min_length=2, max_length=6)
    start_date: date | None = None
    end_date: date | None = None
    metrics: list[ExperimentMetricCode] = Field(
        default_factory=_default_experiment_metrics,
        min_length=1,
    )
    include_simulated_telemetry: bool = False

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("title must contain at least 2 characters.")
        return cleaned

    @field_validator("parcel_ids")
    @classmethod
    def _validate_unique_parcels(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        deduped = list(dict.fromkeys(value))
        if len(deduped) != len(value):
            raise ValueError("parcel_ids must contain distinct parcel UUIDs.")
        if not (2 <= len(deduped) <= 6):
            raise ValueError("Select between 2 and 6 distinct parcels.")
        return deduped

    @field_validator("metrics")
    @classmethod
    def _dedupe_metrics(cls, value: list[ExperimentMetricCode]) -> list[ExperimentMetricCode]:
        return list(dict.fromkeys(value))

    @model_validator(mode="after")
    def _validate_dates(self) -> CreateResearchExperimentRequest:
        if self.start_date is not None and self.end_date is not None:
            if self.end_date < self.start_date:
                raise ValueError("end_date must be on or after start_date.")
            if (self.end_date - self.start_date).days > 730:
                raise ValueError("Comparison date window cannot exceed 730 days.")
        return self


class ResearchExperimentItem(BaseModel):
    """Saved multi-parcel comparison experiment."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    title: str
    hypothesis_notes: str | None = None
    parcel_ids: list[uuid.UUID]
    active_parcel_ids: list[uuid.UUID] = Field(default_factory=list)
    archived_parcel_ids: list[uuid.UUID] = Field(default_factory=list)
    start_date: date | None = None
    end_date: date | None = None
    metrics: list[str]
    include_simulated_telemetry: bool = False
    created_by_user_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class ResearchExperimentListResponse(BaseModel):
    """List of saved comparison experiments for a farm."""

    model_config = ConfigDict(extra="forbid")

    items: list[ResearchExperimentItem]
    total: int


class DeleteResearchExperimentResponse(BaseModel):
    """Confirmation payload after soft-archiving a saved comparison experiment."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    status: Literal["deleted"] = "deleted"
