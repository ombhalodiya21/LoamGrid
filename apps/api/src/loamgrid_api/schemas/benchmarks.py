# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from loamgrid_core.benchmarks.quartiles import (
    QuartileBand,
    coarsen_fraction_to_tenth,
    normalize_region_code,
)
from loamgrid_core.models.benchmarks import BenchmarkMetricCode
from loamgrid_core.models.infra import JobStatus
from loamgrid_core.provenance import DataKind, EpistemicBadge, ProvenancedResponse


class BenchmarkOptInResponse(BaseModel):
    """Current farm cooperative benchmarking consent status and privacy guarantees."""

    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    country_code: str
    is_opted_in: bool
    region_code: str
    share_yield: bool
    share_water_efficiency: bool
    share_nutrients: bool
    share_economics: bool
    consent_version: str
    opted_in_by_user_id: uuid.UUID | None = None
    opted_in_at: datetime | None = None
    revoked_by_user_id: uuid.UUID | None = None
    revoked_at: datetime | None = None
    consent_terms: list[str] = Field(default_factory=list)


class UpdateBenchmarkOptInRequest(BaseModel):
    """Request payload to configure or update farm cooperative benchmarking consent."""

    model_config = ConfigDict(extra="forbid")

    is_opted_in: bool
    region_code: str = Field(min_length=2, max_length=64)
    share_yield: bool = True
    share_water_efficiency: bool = True
    share_nutrients: bool = True
    share_economics: bool = False

    @field_validator("region_code")
    @classmethod
    def _validate_region_code(cls, value: str) -> str:
        return normalize_region_code(value)


class BenchmarkOptInMutationResponse(BenchmarkOptInResponse):
    """Response after updating cooperative benchmarking consent."""

    cohorts_recomputed: int = 0
    cohorts_pruned_under_k5: int = 0
    recomputed_synchronously: bool = False


class RevokeBenchmarkOptInResponse(BaseModel):
    """Immediate revocation confirmation after stripping farm data from cohorts."""

    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    is_opted_in: bool
    share_economics: bool
    revoked_at: datetime
    revoked_by_user_id: uuid.UUID
    cohorts_recomputed: int
    cohorts_pruned_under_k5: int


class BenchmarkCohortOptionItem(BaseModel):
    """Selectable crop-season benchmark cohort option without exposing individual farms."""

    model_config = ConfigDict(extra="forbid")

    crop_slug: str
    crop_label: str
    season_year: int
    region_code: str
    regional_cohort_available: bool
    regional_cohort_size_band: str | None = None
    national_cohort_available: bool
    national_cohort_size_band: str | None = None
    currency_codes: list[str] = Field(default_factory=list)


class BenchmarkCohortsListResponse(BaseModel):
    """Available crop-season benchmark options for an authorized farm."""

    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    country_code: str
    default_region_code: str
    is_opted_in: bool
    share_economics: bool
    items: list[BenchmarkCohortOptionItem] = Field(default_factory=list)
    peer_cohorts: list[BenchmarkCohortOptionItem] = Field(default_factory=list)


class BenchmarkMetricComparisonItem(BaseModel):
    """Privacy-preserving quartile comparison for a single agronomic or economic metric."""

    model_config = ConfigDict(extra="forbid")

    metric_code: BenchmarkMetricCode
    metric_label: str
    category: Literal["yield", "water_efficiency", "nutrients", "economics"]
    is_monetary: bool
    status: Literal["ready", "insufficient_inputs", "economics_opt_in_required"]
    reason: Literal["cohort_too_small", "economics_opt_in_required"] | None = None
    epistemic_badge: EpistemicBadge
    data_kind: DataKind
    unit: str
    currency_code: str
    farm_value: Decimal | None = None
    p25: Decimal | None = None
    p50: Decimal | None = None
    p75: Decimal | None = None
    iqr: Decimal | None = None
    cohort_size_band: str | None = None
    farm_quartile_band: QuartileBand | None = None
    calibrated_farm_fraction: float | None = None
    national_fallback_available: bool = False
    computed_at: datetime | None = None

    @field_validator("calibrated_farm_fraction")
    @classmethod
    def _coarsen_calibrated_fraction(cls, value: float | None) -> float | None:
        if value is None:
            return None
        return coarsen_fraction_to_tenth(value)


class BenchmarkCompareData(BaseModel):
    """Cooperative quartile comparison payload gated by reciprocal opt-in."""

    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    status: Literal["ready", "opt_in_required"]
    country_code: str
    scope: Literal["regional", "national"]
    resolved_region_code: str
    crop_slug: str
    season_year: int
    selected_currency_code: str | None = None
    available_currency_codes: list[str] = Field(default_factory=list)
    is_opted_in: bool
    share_economics: bool
    metrics: list[BenchmarkMetricComparisonItem] = Field(default_factory=list)


BenchmarkCompareResponse = ProvenancedResponse[BenchmarkCompareData]


class RefreshBenchmarksResponse(BaseModel):
    """Response after enqueuing a deduplicated cohort recomputation worker job."""

    model_config = ConfigDict(extra="forbid")

    job_id: uuid.UUID
    job_type: str
    status: JobStatus
    deduplicated: bool
