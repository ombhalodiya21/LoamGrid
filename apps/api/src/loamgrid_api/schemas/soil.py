# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from loamgrid_core.models.infra import JobStatus
from loamgrid_core.models.soil import (
    SoilAnalyteCode,
    SoilDepthInterval,
    SoilEstimateStatus,
    SoilPropertyCode,
)
from loamgrid_core.provenance import ProvenancedResponse


class SoilEstimateDepthItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    depth_label: SoilDepthInterval
    depth_top_cm: int
    depth_bottom_cm: int
    mean_value: float | None = None
    q05_value: float | None = None
    q50_value: float | None = None
    q95_value: float | None = None
    uncertainty_value: float | None = None
    unit: str
    mapped_unit: str
    conversion_factor: float
    status: SoilEstimateStatus
    is_stale_cache: bool = False


class SoilEstimatePropertySeries(BaseModel):
    model_config = ConfigDict(extra="forbid")

    property_code: SoilPropertyCode
    label: str
    unit: str
    mapped_unit: str
    depths: list[SoilEstimateDepthItem] = Field(default_factory=list)


class SoilEstimatesData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    provider: str = "soilgrids"
    provider_version: str = "v2.0"
    spatial_cell_key: str | None = None
    query_lon: float | None = None
    query_lat: float | None = None
    spatial_resolution_m: int = 250
    status: Literal["ready", "unavailable", "not_synced"]
    inferred_topsoil_texture: str | None = None
    is_stale_cache: bool = False
    latest_job_status: JobStatus | None = None
    latest_job_error_code: str | None = None
    properties: list[SoilEstimatePropertySeries] = Field(default_factory=list)


SoilEstimatesResponse = ProvenancedResponse[SoilEstimatesData]


class SoilLabResultItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    analyte_code: SoilAnalyteCode
    measured_value: float
    unit: str
    analytical_method: str | None = None


class SoilLabResultInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    analyte_code: SoilAnalyteCode
    measured_value: float
    analytical_method: str | None = Field(default=None, max_length=120)


class SoilSampleItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    parcel_id: uuid.UUID
    farm_id: uuid.UUID
    sample_code: str
    longitude: float
    latitude: float
    sampled_at: date
    depth_top_cm: int
    depth_bottom_cm: int
    lab_name: str | None = None
    lab_report_id: str | None = None
    lab_method: str | None = None
    within_parcel_boundary: bool
    notes: str | None = None
    results: list[SoilLabResultItem] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class SoilSampleListData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    items: list[SoilSampleItem] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


SoilSampleListResponse = ProvenancedResponse[SoilSampleListData]
SoilSampleResponse = ProvenancedResponse[SoilSampleItem]


class CreateSoilSampleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sample_code: str = Field(min_length=1, max_length=64)
    longitude: float = Field(ge=-180.0, le=180.0)
    latitude: float = Field(ge=-90.0, le=90.0)
    sampled_at: date
    depth_top_cm: int = Field(ge=0, le=299)
    depth_bottom_cm: int = Field(ge=1, le=300)
    lab_name: str | None = Field(default=None, max_length=140)
    lab_report_id: str | None = Field(default=None, max_length=120)
    lab_method: str | None = Field(default=None, max_length=140)
    notes: str | None = Field(default=None, max_length=2000)
    results: list[SoilLabResultInput] = Field(min_length=1)


class UpdateSoilSampleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sample_code: str | None = Field(default=None, min_length=1, max_length=64)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    sampled_at: date | None = None
    depth_top_cm: int | None = Field(default=None, ge=0, le=299)
    depth_bottom_cm: int | None = Field(default=None, ge=1, le=300)
    lab_name: str | None = Field(default=None, max_length=140)
    lab_report_id: str | None = Field(default=None, max_length=120)
    lab_method: str | None = Field(default=None, max_length=140)
    notes: str | None = Field(default=None, max_length=2000)
    results: list[SoilLabResultInput] | None = Field(default=None, min_length=1)


class ArchiveSoilSampleResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    archived: bool
    archived_at: datetime


class ImportLabCsvRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    csv_text: str = Field(min_length=1, max_length=2_200_000)
    dry_run: bool = False
    all_or_nothing: bool = True


class CsvRowErrorItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    row_number: int
    column: str
    code: str
    message: str


class ImportLabCsvData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dry_run: bool
    all_or_nothing: bool
    total_rows: int
    valid_count: int
    imported_count: int
    skipped_count: int
    errors: list[CsvRowErrorItem] = Field(default_factory=list)
    imported_samples: list[SoilSampleItem] = Field(default_factory=list)


ImportLabCsvResponse = ProvenancedResponse[ImportLabCsvData]


class DepthAlignedDeltaItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    property_code: SoilPropertyCode
    analyte_code: SoilAnalyteCode
    property_label: str
    unit: str
    comparison_unit: str
    conversion_note: str
    sample_id: uuid.UUID
    sample_code: str
    sampled_at: date
    sample_depth_label: str
    matched_soilgrids_depth_label: SoilDepthInterval
    soilgrids_mean_value: float | None = None
    soilgrids_q05_value: float | None = None
    soilgrids_q95_value: float | None = None
    lab_measured_value: float
    delta_measured_minus_estimated: float | None = None


class SoilComparisonResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    modeled_baseline: SoilEstimatesResponse
    measured_lab_samples: SoilSampleListResponse
    depth_aligned_deltas: list[DepthAlignedDeltaItem] = Field(default_factory=list)


class NutrientBalanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    crop_slug: str | None = Field(default=None, max_length=64)
    target_yield_t_ha: float | None = Field(default=None, gt=0.0, le=200.0)
    applied_n_kg_ha: float | None = Field(default=None, ge=0.0, le=2000.0)
    applied_p2o5_kg_ha: float | None = Field(default=None, ge=0.0, le=2000.0)
    applied_k2o_kg_ha: float | None = Field(default=None, ge=0.0, le=2000.0)


class NutrientBalanceLineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nutrient: Literal["N", "P2O5", "K2O"]
    removal_coeff_kg_per_tonne: float
    crop_removal_kg_ha: float
    crop_removal_parcel_kg: float
    applied_kg_ha: float | None = None
    applied_parcel_kg: float | None = None
    net_balance_kg_ha: float | None = None
    net_balance_parcel_kg: float | None = None


class NutrientBalanceData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    status: Literal["computed", "insufficient_inputs"]
    crop_slug: str | None = None
    crop_name: str | None = None
    harvested_part: str | None = None
    nitrogen_fixing: bool = False
    target_yield_t_ha: float | None = None
    area_ha: float
    lines: list[NutrientBalanceLineItem] = Field(default_factory=list)
    missing_inputs: list[str] = Field(default_factory=list)


NutrientBalanceResponse = ProvenancedResponse[NutrientBalanceData]
