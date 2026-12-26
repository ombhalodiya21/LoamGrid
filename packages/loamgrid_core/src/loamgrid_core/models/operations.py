# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    desc,
    text,
)
from sqlalchemy.dialects.postgresql import ENUM, UUID
from sqlalchemy.orm import Mapped, mapped_column

from loamgrid_core.models.base import (
    Base,
    SoftDeleteMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class InputCategory(str, Enum):
    """Controlled farm input catalog categories."""

    SEED = "seed"
    FERTILIZER = "fertilizer"
    CROP_PROTECTION = "crop_protection"
    SOIL_AMENDMENT = "soil_amendment"
    IRRIGATION_WATER = "irrigation_water"
    FUEL_ENERGY = "fuel_energy"
    OTHER = "other"


class MeasurementUnit(str, Enum):
    """Canonical measurement units for farm inputs and applications."""

    KG = "kg"
    G = "g"
    L = "l"
    ML = "ml"
    M3 = "m3"
    MM = "mm"
    BAG = "bag"
    UNIT = "unit"


class OperationType(str, Enum):
    """Field application or agronomic operation type."""

    FERTILIZATION = "fertilization"
    SPRAYING = "spraying"
    IRRIGATION = "irrigation"
    SEEDING = "seeding"
    TILLAGE = "tillage"
    AMENDMENT = "amendment"
    OTHER = "other"


class CostCategory(str, Enum):
    """Farm operational cost ledger categories."""

    SEED = "seed"
    FERTILIZER = "fertilizer"
    CROP_PROTECTION = "crop_protection"
    IRRIGATION = "irrigation"
    LABOR = "labor"
    MACHINERY = "machinery"
    FUEL = "fuel"
    LAND_LEASE = "land_lease"
    HARVEST_TRANSPORT = "harvest_transport"
    OTHER = "other"


input_category_enum = ENUM(
    *[c.value for c in InputCategory],
    name="input_category",
    create_type=False,
)

measurement_unit_enum = ENUM(
    *[u.value for u in MeasurementUnit],
    name="measurement_unit",
    create_type=False,
)

operation_type_enum = ENUM(
    *[o.value for o in OperationType],
    name="operation_type",
    create_type=False,
)

cost_category_enum = ENUM(
    *[c.value for c in CostCategory],
    name="cost_category",
    create_type=False,
)


class InputCatalogItem(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Farm-scoped catalog of agricultural inputs with optional NPK and label safety intervals."""

    __tablename__ = "input_catalog"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    category: Mapped[InputCategory] = mapped_column(
        ENUM(
            InputCategory,
            name="input_category",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    brand: Mapped[str | None] = mapped_column(String(100), nullable=True, default=None)
    active_ingredient: Mapped[str | None] = mapped_column(String(160), nullable=True, default=None)
    unit: Mapped[MeasurementUnit] = mapped_column(
        ENUM(
            MeasurementUnit,
            name="measurement_unit",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    n_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True, default=None)
    p2o5_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True, default=None)
    k2o_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True, default=None)
    phi_days: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    rei_hours: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        CheckConstraint("n_pct IS NULL OR (n_pct >= 0 AND n_pct <= 100)", name="n_pct_range"),
        CheckConstraint(
            "p2o5_pct IS NULL OR (p2o5_pct >= 0 AND p2o5_pct <= 100)", name="p2o5_pct_range"
        ),
        CheckConstraint(
            "k2o_pct IS NULL OR (k2o_pct >= 0 AND k2o_pct <= 100)", name="k2o_pct_range"
        ),
        CheckConstraint("phi_days IS NULL OR phi_days >= 0", name="phi_days_nonneg"),
        CheckConstraint("rei_hours IS NULL OR rei_hours >= 0", name="rei_hours_nonneg"),
        Index(
            "uq_input_catalog_active_farm_name",
            "farm_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("archived_at IS NULL"),
            sqlite_where=text("archived_at IS NULL"),
        ),
    )


class InventoryLot(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Stock batch of a cataloged farm input with exact Decimal remaining balance and cost."""

    __tablename__ = "inventory_lots"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    input_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("input_catalog.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    batch_code: Mapped[str] = mapped_column(String(64), nullable=False)
    supplier_name: Mapped[str | None] = mapped_column(String(140), nullable=True, default=None)
    quantity_initial: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    quantity_remaining: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True, default=None)
    currency_code: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="USD",
        server_default=text("'USD'"),
    )
    purchased_at: Mapped[date] = mapped_column(Date, nullable=False)
    expires_at: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        CheckConstraint(
            "quantity_initial > 0 AND quantity_remaining >= 0 AND quantity_remaining <= quantity_initial",
            name="quantities_bounds",
        ),
        CheckConstraint("unit_cost IS NULL OR unit_cost >= 0", name="unit_cost_nonneg"),
        Index(
            "ix_inventory_lots_farm_item_archived",
            "farm_id",
            "input_item_id",
            "archived_at",
        ),
    )


class ApplicationLog(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Parcel-level input application, irrigation, or agronomic operation record."""

    __tablename__ = "application_logs"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parcel_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("parcels.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    season_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("seasons.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    operation_type: Mapped[OperationType] = mapped_column(
        ENUM(
            OperationType,
            name="operation_type",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    input_item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("input_catalog.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    inventory_lot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inventory_lots.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    applied_local_date: Mapped[date] = mapped_column(Date, nullable=False)
    quantity_total: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 4), nullable=True, default=None
    )
    unit: Mapped[MeasurementUnit | None] = mapped_column(
        ENUM(
            MeasurementUnit,
            name="measurement_unit",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=True,
        default=None,
    )
    area_treated_ha: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    rate_per_ha: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 4), nullable=True, default=None
    )
    irrigation_mm: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2), nullable=True, default=None
    )
    earliest_safe_harvest_date: Mapped[date | None] = mapped_column(
        Date, nullable=True, default=None
    )
    earliest_reentry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    lot_deducted_quantity: Mapped[Decimal] = mapped_column(
        Numeric(14, 4),
        nullable=False,
        default=Decimal("0"),
        server_default=text("0"),
    )
    weather_snapshot_note: Mapped[str | None] = mapped_column(
        String(200), nullable=True, default=None
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        CheckConstraint("area_treated_ha > 0", name="area_treated_pos"),
        CheckConstraint("quantity_total IS NULL OR quantity_total > 0", name="qty_total_pos"),
        CheckConstraint("lot_deducted_quantity >= 0", name="lot_deducted_nonneg"),
        Index(
            "ix_application_logs_parcel_date_archived",
            "parcel_id",
            desc("applied_local_date"),
            "archived_at",
        ),
        Index(
            "ix_application_logs_parcel_season_type_archived",
            "parcel_id",
            "season_id",
            "operation_type",
            "archived_at",
        ),
    )


class CostEntry(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Exact Decimal operational cost ledger entry (direct or auto-generated from lot drawdown)."""

    __tablename__ = "cost_entries"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parcel_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("parcels.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    season_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("seasons.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    application_log_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("application_logs.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    category: Mapped[CostCategory] = mapped_column(
        ENUM(
            CostCategory,
            name="cost_category",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    incurred_on: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency_code: Mapped[str] = mapped_column(String(3), nullable=False)
    auto_generated: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        CheckConstraint("amount >= 0", name="amount_nonneg"),
        Index(
            "ix_cost_entries_farm_incurred_archived",
            "farm_id",
            desc("incurred_on"),
            "archived_at",
        ),
    )


class HarvestRecord(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Parcel harvest mass, moisture adjustment, revenue, and PHI safety flag."""

    __tablename__ = "harvest_records"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parcel_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("parcels.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    season_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("seasons.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    harvested_at: Mapped[date] = mapped_column(Date, nullable=False)
    crop_name: Mapped[str] = mapped_column(String(100), nullable=False)
    harvested_area_ha: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    gross_quantity_kg: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    moisture_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True, default=None
    )
    standard_moisture_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True, default=None
    )
    dry_quantity_kg: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2), nullable=True, default=None
    )
    yield_t_ha: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    sale_price_per_kg: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 4), nullable=True, default=None
    )
    gross_revenue: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2), nullable=True, default=None
    )
    currency_code: Mapped[str | None] = mapped_column(String(3), nullable=True, default=None)
    buyer_or_lot_note: Mapped[str | None] = mapped_column(String(160), nullable=True, default=None)
    phi_warning_flag: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        CheckConstraint("harvested_area_ha > 0", name="area_pos"),
        CheckConstraint("gross_quantity_kg > 0", name="gross_kg_pos"),
        CheckConstraint(
            "moisture_pct IS NULL OR (moisture_pct >= 0 AND moisture_pct <= 95)",
            name="moisture_range",
        ),
        CheckConstraint(
            "standard_moisture_pct IS NULL OR (standard_moisture_pct >= 0 AND standard_moisture_pct <= 95)",
            name="std_moisture_range",
        ),
        CheckConstraint(
            "sale_price_per_kg IS NULL OR sale_price_per_kg >= 0",
            name="sale_price_nonneg",
        ),
        CheckConstraint(
            "gross_revenue IS NULL OR gross_revenue >= 0",
            name="gross_revenue_nonneg",
        ),
        Index(
            "ix_harvest_records_parcel_harvested_archived",
            "parcel_id",
            desc("harvested_at"),
            "archived_at",
        ),
    )
