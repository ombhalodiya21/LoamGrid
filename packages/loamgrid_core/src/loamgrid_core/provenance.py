# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class DataKind(str, Enum):
    """Canonical 7-value data origin classification from PROVENANCE_CONTRACT.md."""

    OBSERVED = "observed"
    FORECAST = "forecast"
    REANALYSIS = "reanalysis"
    SATELLITE_DERIVED = "satellite_derived"
    GLOBAL_MODEL = "global_model"
    LAB_MEASURED = "lab_measured"
    SIMULATED = "simulated"


class EpistemicBadge(str, Enum):
    """Canonical 6-value UI epistemic badge states from PROVENANCE_CONTRACT.md."""

    ESTIMATED = "ESTIMATED"
    MEASURED = "MEASURED"
    SYNTHETIC = "SYNTHETIC"
    PROVISIONAL = "PROVISIONAL"
    INSUFFICIENT_INPUTS = "INSUFFICIENT_INPUTS"
    UNAVAILABLE = "UNAVAILABLE"


class ObservedTimeRange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: datetime
    end: datetime


class UncertaintyBounds(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lower: float
    upper: float


class UncertaintySpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric: str | None = None
    value: float | UncertaintyBounds | None = None
    unit: str | None = None
    valid_pixel_fraction: float | None = Field(default=None, ge=0.0, le=1.0)
    missing_days: int | None = Field(default=None, ge=0)
    notes: str | None = None


UncertaintyMetadata = UncertaintySpec


class ProvenanceEnvelope(BaseModel):
    """Mandatory scientific provenance envelope attached to every agronomic output."""

    model_config = ConfigDict(extra="forbid")

    data_kind: DataKind
    epistemic_badge: EpistemicBadge
    source_name: str
    source_identifier: str
    source_citation: str
    retrieved_at: datetime
    observed_at: datetime | ObservedTimeRange
    method_name: str
    method_version: str
    spatial_resolution_m: float | None = None
    resampling_method: str | None = None
    uncertainty: UncertaintySpec
    assumptions: list[str] = Field(default_factory=list)
    missing_inputs: list[str] = Field(default_factory=list)
    advisory_boundary_note: str


class ProvenancedResponse(BaseModel, Generic[T]):
    model_config = ConfigDict(extra="forbid")

    data: T
    provenance: ProvenanceEnvelope


class ErrorDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    request_id: str
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorEnvelope(BaseModel):
    """Canonical error response envelope matching docs/ARCHITECTURE.md."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorDetail
