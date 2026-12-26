# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from loamgrid_core.models.operations import (
    CostCategory,
    InputCategory,
    MeasurementUnit,
    OperationType,
)
from loamgrid_core.provenance import ProvenancedResponse


def _coerce_decimal(value: Any) -> Any:
    if isinstance(value, float):
        return Decimal(str(value))
    return value


SafeDecimal = Annotated[Decimal, BeforeValidator(_coerce_decimal)]


class ArchiveResourceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    archived: bool
    archived_at: datetime


# ---------------------------------------------------------------------------
# Input Catalog
# ---------------------------------------------------------------------------


class InputCatalogItemSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    name: str
    category: InputCategory
    brand: str | None = None
    active_ingredient: str | None = None
    unit: MeasurementUnit
    n_pct: Decimal | None = None
    p2o5_pct: Decimal | None = None
    k2o_pct: Decimal | None = None
    phi_days: int | None = None
    rei_hours: int | None = None
    notes: str | None = None
    created_by_user_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class InputCatalogListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    items: list[InputCatalogItemSchema] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class CreateInputCatalogRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=140)
    category: InputCategory
    brand: str | None = Field(default=None, max_length=100)
    active_ingredient: str | None = Field(default=None, max_length=160)
    unit: MeasurementUnit
    n_pct: SafeDecimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("100"))
    p2o5_pct: SafeDecimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("100"))
    k2o_pct: SafeDecimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("100"))
    phi_days: int | None = Field(default=None, ge=0, le=3650)
    rei_hours: int | None = Field(default=None, ge=0, le=8760)
    notes: str | None = Field(default=None, max_length=4000)


class UpdateInputCatalogRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=140)
    category: InputCategory | None = None
    brand: str | None = Field(default=None, max_length=100)
    active_ingredient: str | None = Field(default=None, max_length=160)
    unit: MeasurementUnit | None = None
    n_pct: SafeDecimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("100"))
    p2o5_pct: SafeDecimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("100"))
    k2o_pct: SafeDecimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("100"))
    phi_days: int | None = Field(default=None, ge=0, le=3650)
    rei_hours: int | None = Field(default=None, ge=0, le=8760)
    notes: str | None = Field(default=None, max_length=4000)


# ---------------------------------------------------------------------------
# Inventory Lots
# ---------------------------------------------------------------------------


class InventoryLotSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    input_item_id: uuid.UUID
    input_item_name: str
    input_item_category: InputCategory
    input_item_unit: MeasurementUnit
    batch_code: str
    supplier_name: str | None = None
    quantity_initial: Decimal
    quantity_remaining: Decimal
    unit_cost: Decimal | None = None
    currency_code: str
    purchased_at: date
    expires_at: date | None = None
    notes: str | None = None
    created_by_user_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class InventoryLotListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    items: list[InventoryLotSchema] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class CreateInventoryLotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_item_id: uuid.UUID
    batch_code: str = Field(min_length=1, max_length=64)
    supplier_name: str | None = Field(default=None, max_length=140)
    quantity_initial: SafeDecimal = Field(gt=Decimal("0"))
    unit_cost: SafeDecimal | None = Field(default=None, ge=Decimal("0"))
    currency_code: str = Field(default="USD", min_length=3, max_length=3)
    purchased_at: date
    expires_at: date | None = None
    notes: str | None = Field(default=None, max_length=4000)


class UpdateInventoryLotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_code: str | None = Field(default=None, min_length=1, max_length=64)
    supplier_name: str | None = Field(default=None, max_length=140)
    quantity_initial: SafeDecimal | None = Field(default=None, gt=Decimal("0"))
    quantity_remaining: SafeDecimal | None = Field(default=None, ge=Decimal("0"))
    unit_cost: SafeDecimal | None = Field(default=None, ge=Decimal("0"))
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    purchased_at: date | None = None
    expires_at: date | None = None
    notes: str | None = Field(default=None, max_length=4000)


# ---------------------------------------------------------------------------
# Application Logs & Applied NPK Bridge
# ---------------------------------------------------------------------------


class ApplicationLogSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    parcel_id: uuid.UUID
    parcel_name: str | None = None
    season_id: uuid.UUID | None = None
    operation_type: OperationType
    input_item_id: uuid.UUID | None = None
    input_item_name: str | None = None
    inventory_lot_id: uuid.UUID | None = None
    inventory_batch_code: str | None = None
    applied_at: datetime
    applied_local_date: date
    quantity_total: Decimal | None = None
    unit: MeasurementUnit | None = None
    area_treated_ha: Decimal
    rate_per_ha: Decimal | None = None
    irrigation_mm: Decimal | None = None
    earliest_safe_harvest_date: date | None = None
    earliest_reentry_at: datetime | None = None
    safety_interval_disclaimer: str | None = None
    lot_deducted_quantity: Decimal
    auto_cost_entry_id: uuid.UUID | None = None
    weather_snapshot_note: str | None = None
    notes: str | None = None
    created_by_user_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class ActivePhiAlertItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    application_id: uuid.UUID
    parcel_id: uuid.UUID
    parcel_name: str | None = None
    input_item_name: str | None = None
    earliest_safe_harvest_date: date
    days_remaining: int


class ActiveReiAlertItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    application_id: uuid.UUID
    parcel_id: uuid.UUID
    parcel_name: str | None = None
    input_item_name: str | None = None
    earliest_reentry_at: datetime


class LowStockLotAlertItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lot_id: uuid.UUID
    input_item_id: uuid.UUID
    input_item_name: str
    batch_code: str
    quantity_remaining: Decimal
    quantity_initial: Decimal
    unit: MeasurementUnit
    remaining_fraction: Decimal


class ExpiringLotAlertItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lot_id: uuid.UUID
    input_item_id: uuid.UUID
    input_item_name: str
    batch_code: str
    expires_at: date
    days_until_expiry: int
    quantity_remaining: Decimal
    unit: MeasurementUnit


class OperationsAlertsSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active_phi: list[ActivePhiAlertItem] = Field(default_factory=list)
    active_rei: list[ActiveReiAlertItem] = Field(default_factory=list)
    low_stock_lots: list[LowStockLotAlertItem] = Field(default_factory=list)
    expiring_lots: list[ExpiringLotAlertItem] = Field(default_factory=list)


class ApplicationLogListData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    parcel_id: uuid.UUID | None = None
    items: list[ApplicationLogSchema] = Field(default_factory=list)
    alerts: OperationsAlertsSummary | None = None
    total: int
    limit: int
    offset: int


ApplicationLogListResponse = ProvenancedResponse[ApplicationLogListData]
ApplicationLogResponse = ProvenancedResponse[ApplicationLogSchema]


class CreateApplicationLogRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    season_id: uuid.UUID | None = None
    operation_type: OperationType
    input_item_id: uuid.UUID | None = None
    inventory_lot_id: uuid.UUID | None = None
    applied_at: datetime
    quantity_total: SafeDecimal | None = Field(default=None, gt=Decimal("0"))
    unit: MeasurementUnit | None = None
    area_treated_ha: SafeDecimal | None = Field(default=None, gt=Decimal("0"))
    auto_record_cost: bool = True
    weather_snapshot_note: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)


class AppliedNutrientsData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    season_id: uuid.UUID | None = None
    scope_note: str | None = None
    applied_n_kg_ha: Decimal
    applied_p2o5_kg_ha: Decimal
    applied_k2o_kg_ha: Decimal
    fertilizer_application_count: int
    skipped_non_mass_entries: list[str] = Field(default_factory=list)


AppliedNutrientsResponse = ProvenancedResponse[AppliedNutrientsData]


# ---------------------------------------------------------------------------
# Cost Entries
# ---------------------------------------------------------------------------


class CostEntrySchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    parcel_id: uuid.UUID | None = None
    parcel_name: str | None = None
    season_id: uuid.UUID | None = None
    application_log_id: uuid.UUID | None = None
    category: CostCategory
    description: str
    incurred_on: date
    amount: Decimal
    currency_code: str
    auto_generated: bool
    notes: str | None = None
    created_by_user_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class CostEntryListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    items: list[CostEntrySchema] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class CreateCostEntryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID | None = None
    season_id: uuid.UUID | None = None
    category: CostCategory
    description: str = Field(min_length=1, max_length=200)
    incurred_on: date
    amount: SafeDecimal = Field(ge=Decimal("0"))
    currency_code: str = Field(default="USD", min_length=3, max_length=3)
    notes: str | None = Field(default=None, max_length=4000)


class UpdateCostEntryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID | None = None
    season_id: uuid.UUID | None = None
    category: CostCategory | None = None
    description: str | None = Field(default=None, min_length=1, max_length=200)
    incurred_on: date | None = None
    amount: SafeDecimal | None = Field(default=None, ge=Decimal("0"))
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    notes: str | None = Field(default=None, max_length=4000)


# ---------------------------------------------------------------------------
# Harvest Records
# ---------------------------------------------------------------------------


class HarvestRecordSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    parcel_id: uuid.UUID
    parcel_name: str | None = None
    season_id: uuid.UUID | None = None
    harvested_at: date
    crop_name: str
    harvested_area_ha: Decimal
    gross_quantity_kg: Decimal
    moisture_pct: Decimal | None = None
    standard_moisture_pct: Decimal | None = None
    dry_quantity_kg: Decimal | None = None
    yield_t_ha: Decimal
    sale_price_per_kg: Decimal | None = None
    gross_revenue: Decimal | None = None
    currency_code: str | None = None
    buyer_or_lot_note: str | None = None
    phi_warning_flag: bool
    phi_warning_message: str | None = None
    notes: str | None = None
    created_by_user_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class HarvestRecordListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    parcel_id: uuid.UUID | None = None
    items: list[HarvestRecordSchema] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class CreateHarvestRecordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    season_id: uuid.UUID | None = None
    harvested_at: date
    crop_name: str = Field(min_length=1, max_length=100)
    harvested_area_ha: SafeDecimal | None = Field(default=None, gt=Decimal("0"))
    gross_quantity_kg: SafeDecimal = Field(gt=Decimal("0"))
    moisture_pct: SafeDecimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("95"))
    standard_moisture_pct: SafeDecimal | None = Field(
        default=None, ge=Decimal("0"), le=Decimal("95")
    )
    sale_price_per_kg: SafeDecimal | None = Field(default=None, ge=Decimal("0"))
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    buyer_or_lot_note: str | None = Field(default=None, max_length=160)
    notes: str | None = Field(default=None, max_length=4000)


# ---------------------------------------------------------------------------
# Economics Summary
# ---------------------------------------------------------------------------


class CurrencyEconomicsItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency_code: str
    status: Literal["computed", "insufficient_inputs"]
    missing_inputs: list[str] = Field(default_factory=list)
    total_cost: Decimal
    direct_parcel_cost: Decimal = Decimal("0.00")
    farm_overhead_cost: Decimal = Decimal("0.00")
    cost_by_category: dict[str, Decimal] = Field(default_factory=dict)
    cost_per_ha: Decimal | None = None
    total_gross_revenue: Decimal | None = None
    net_margin: Decimal | None = None
    margin_per_ha: Decimal | None = None
    total_harvested_t: Decimal | None = None
    weighted_yield_t_ha: Decimal | None = None
    breakeven_yield_t_ha: Decimal | None = None


class FarmEconomicsData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    parcel_id: uuid.UUID | None = None
    season_id: uuid.UUID | None = None
    season_year: int | None = None
    total_area_ha: Decimal
    status: Literal["computed", "insufficient_inputs"]
    missing_inputs: list[str] = Field(default_factory=list)
    cost_entries_count: int
    harvest_records_count: int
    total_harvested_t: Decimal | None = None
    weighted_yield_t_ha: Decimal | None = None
    currencies: list[CurrencyEconomicsItem] = Field(default_factory=list)


FarmEconomicsResponse = ProvenancedResponse[FarmEconomicsData]
