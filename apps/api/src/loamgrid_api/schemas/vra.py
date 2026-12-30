# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from loamgrid_api.schemas.zones import GeoJsonMultiPolygon
from loamgrid_core.models.infra import JobStatus
from loamgrid_core.models.vra import (
    VraExportFormat,
    VraOperationType,
    VraPrescriptionStatus,
    VraRateUnit,
)
from loamgrid_core.provenance import ProvenancedResponse


class VraZoneRateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    management_zone_id: uuid.UUID
    target_rate_per_ha: Decimal | None = Field(default=None, ge=0)
    rationale: str | None = Field(default=None, max_length=240)

    @field_validator("rationale")
    @classmethod
    def _strip_rationale(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class VraZoneRateUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    zone_rate_id: uuid.UUID
    target_rate_per_ha: Decimal | None = Field(default=None, ge=0)
    rationale: str | None = Field(default=None, max_length=240)

    @field_validator("rationale")
    @classmethod
    def _strip_rationale(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class CreateVraPrescriptionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    zone_map_id: uuid.UUID
    title: str = Field(min_length=1, max_length=140)
    operation_type: VraOperationType
    rate_unit: VraRateUnit
    input_item_id: uuid.UUID | None = None
    product_name: str | None = Field(default=None, max_length=140)
    season_id: uuid.UUID | None = None
    default_out_of_zone_rate: Decimal = Field(default=Decimal("0"), ge=0)
    max_allowed_rate: Decimal | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=2000)
    zone_rates: list[VraZoneRateInput] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def _strip_title(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Prescription title cannot be blank.")
        return cleaned

    @field_validator("product_name", "notes")
    @classmethod
    def _strip_optional_text(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class UpdateVraPrescriptionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=140)
    input_item_id: uuid.UUID | None = None
    clear_input_item: bool = False
    product_name: str | None = Field(default=None, min_length=1, max_length=140)
    operation_type: VraOperationType | None = None
    rate_unit: VraRateUnit | None = None
    default_out_of_zone_rate: Decimal | None = Field(default=None, ge=0)
    max_allowed_rate: Decimal | None = Field(default=None, ge=0)
    clear_max_allowed_rate: bool = False
    notes: str | None = Field(default=None, max_length=2000)
    label_safety_acknowledged: bool | None = None
    reopen_as_draft: bool = False
    zone_rates: list[VraZoneRateUpdateInput] | None = None

    @field_validator("title", "product_name")
    @classmethod
    def _strip_nonblank(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Value cannot be blank.")
        return cleaned

    @field_validator("notes")
    @classmethod
    def _strip_notes(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class ExportVraPrescriptionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    export_format: VraExportFormat = VraExportFormat.BOTH
    label_safety_acknowledged: bool


class CloneVraPrescriptionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=140)

    @field_validator("title")
    @classmethod
    def _strip_title(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Prescription title cannot be blank.")
        return cleaned


class CurrencyEstimatedCostItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency_code: str
    estimated_cost: Decimal
    covered_quantity: Decimal
    unit: str


class VraInventorySanityItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal[
        "sufficient",
        "deficit",
        "no_stock_recorded",
        "unlinked_input",
        "unit_incompatible",
        "incomplete_rates",
    ]
    required_quantity: Decimal | None = None
    available_quantity: Decimal | None = None
    shortfall_quantity: Decimal | None = None
    unit: str
    catalog_item_unit: str | None = None
    active_lot_count: int
    expiring_soon_lot_count: int
    unpriced_lot_count: int = 0
    estimated_costs_by_currency: list[CurrencyEstimatedCostItem] = Field(default_factory=list)
    note: str


class VraZoneRateItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    prescription_id: uuid.UUID
    management_zone_id: uuid.UUID | None = None
    zone_rank: int
    zone_code: str
    zone_label: str
    color_hex: str
    area_ha: Decimal
    target_rate_per_ha: Decimal | None = None
    zone_total_quantity: Decimal | None = None
    rationale: str | None = None
    geometry: GeoJsonMultiPolygon
    created_at: datetime
    updated_at: datetime


class VraRateGeoJsonFeatureProperties(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    zone_rate_id: str
    prescription_id: str
    zone_rank: int
    zone_code: str
    label: str
    color_hex: str
    area_ha: float
    target_rate_per_ha: float | None = None
    rate_unit: str
    display_rate_label: str


class VraRateGeoJsonFeature(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["Feature"] = "Feature"
    id: str
    properties: VraRateGeoJsonFeatureProperties
    geometry: GeoJsonMultiPolygon


class VraRateGeoJsonFeatureCollection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[VraRateGeoJsonFeature]


class VraPrescriptionSummaryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    parcel_id: uuid.UUID
    zone_map_id: uuid.UUID
    season_id: uuid.UUID | None = None
    input_item_id: uuid.UUID | None = None
    title: str
    product_name: str
    operation_type: VraOperationType
    rate_unit: VraRateUnit
    rate_unit_label: str
    default_out_of_zone_rate: Decimal
    max_allowed_rate: Decimal | None = None
    total_area_ha: Decimal
    total_product_quantity: Decimal | None = None
    total_product_unit: str
    weighted_avg_rate: Decimal | None = None
    effective_native_resolution_m: int
    source_scene_count: int
    status: VraPrescriptionStatus
    export_format: VraExportFormat
    label_safety_acknowledged: bool
    approved_by_user_id: uuid.UUID | None = None
    approved_at: datetime | None = None
    job_id: uuid.UUID | None = None
    job_status: JobStatus | None = None
    shapefile_ready: bool
    shapefile_filename: str | None = None
    shapefile_byte_size: int
    shapefile_sha256: str | None = None
    isoxml_ready: bool
    isoxml_filename: str | None = None
    isoxml_byte_size: int
    isoxml_sha256: str | None = None
    expires_at: datetime | None = None
    completed_at: datetime | None = None
    error_code: str | None = None
    error_message: str | None = None
    notes: str | None = None
    assigned_zone_count: int
    total_zone_count: int
    created_at: datetime
    updated_at: datetime


class VraPrescriptionListData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    items: list[VraPrescriptionSummaryItem]
    total: int
    limit: int
    offset: int


class VraPrescriptionDetailData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prescription: VraPrescriptionSummaryItem
    zone_rates: list[VraZoneRateItem]
    feature_collection: VraRateGeoJsonFeatureCollection
    inventory_check: VraInventorySanityItem


class VraPrescriptionExportData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prescription: VraPrescriptionSummaryItem
    job_id: uuid.UUID | None = None
    deduplicated: bool


class VraPrescriptionDownloadResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prescription_id: uuid.UUID
    artifact: Literal["shapefile", "isoxml"]
    filename: str
    mime_type: str
    byte_size: int
    sha256_checksum: str
    download_url: str
    expires_in_seconds: int


class ArchiveVraPrescriptionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    archived: bool
    prescription_id: uuid.UUID


VraPrescriptionListResponse = ProvenancedResponse[VraPrescriptionListData]
VraPrescriptionDetailResponse = ProvenancedResponse[VraPrescriptionDetailData]
VraInventoryCheckResponse = ProvenancedResponse[VraInventorySanityItem]
VraPrescriptionExportResponse = ProvenancedResponse[VraPrescriptionExportData]
