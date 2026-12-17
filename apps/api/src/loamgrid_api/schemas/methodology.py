# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from loamgrid_core.provenance import DataKind


class MethodologyFormula(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    category: str
    formula: str
    method_version: str
    data_kind: DataKind
    native_resolution_m: float | None = None
    resampling_note: str | None = None
    assumptions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class DatasetAttribution(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str
    attribution: str
    license: str
    terms_note: str


class MethodologyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str
    request_id: str
    timestamp_utc: datetime
    formulas: list[MethodologyFormula]
    attributions: list[DatasetAttribution]
    advisory_boundary: str
