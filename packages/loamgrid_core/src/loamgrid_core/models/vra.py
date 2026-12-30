# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import Enum

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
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


class VraOperationType(str, Enum):
    """Variable-rate agronomic operation classification."""

    FERTILIZATION = "fertilization"
    SPRAYING = "spraying"
    SEEDING = "seeding"
    AMENDMENT = "amendment"


class VraRateUnit(str, Enum):
    """Supported per-hectare variable-rate application units."""

    KG_HA = "kg_ha"
    G_HA = "g_ha"
    L_HA = "l_ha"
    ML_HA = "ml_ha"
    SEEDS_HA = "seeds_ha"
    UNITS_HA = "units_ha"


class VraExportFormat(str, Enum):
    """Supported controller prescription export formats."""

    SHAPEFILE_ZIP = "shapefile_zip"
    ISOXML_ZIP = "isoxml_zip"
    BOTH = "both"


class VraPrescriptionStatus(str, Enum):
    """Lifecycle status for a human-in-the-loop VRA prescription."""

    DRAFT = "draft"
    APPROVED = "approved"
    EXPORTING = "exporting"
    READY = "ready"
    FAILED = "failed"
    EXPIRED = "expired"


vra_operation_type_enum = ENUM(
    *[v.value for v in VraOperationType],
    name="vra_operation_type",
    create_type=False,
)

vra_rate_unit_enum = ENUM(
    *[v.value for v in VraRateUnit],
    name="vra_rate_unit",
    create_type=False,
)

vra_export_format_enum = ENUM(
    *[v.value for v in VraExportFormat],
    name="vra_export_format",
    create_type=False,
)

vra_prescription_status_enum = ENUM(
    *[v.value for v in VraPrescriptionStatus],
    name="vra_prescription_status",
    create_type=False,
)


class VraPrescription(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Human-authored variable-rate application prescription scoped to a parcel and zone map."""

    __tablename__ = "vra_prescriptions"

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
    zone_map_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("zone_maps.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    season_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("seasons.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    input_item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("input_catalog.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    product_name: Mapped[str] = mapped_column(String(140), nullable=False)
    operation_type: Mapped[VraOperationType] = mapped_column(
        ENUM(
            VraOperationType,
            name="vra_operation_type",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    rate_unit: Mapped[VraRateUnit] = mapped_column(
        ENUM(
            VraRateUnit,
            name="vra_rate_unit",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    default_out_of_zone_rate: Mapped[Decimal] = mapped_column(
        Numeric(14, 4),
        nullable=False,
        default=Decimal("0.0000"),
        server_default=text("0"),
    )
    max_allowed_rate: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 4),
        nullable=True,
        default=None,
    )
    total_area_ha: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    total_product_quantity: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 4),
        nullable=True,
        default=None,
    )
    total_product_unit: Mapped[str] = mapped_column(String(16), nullable=False)
    weighted_avg_rate: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 4),
        nullable=True,
        default=None,
    )
    effective_native_resolution_m: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=10,
        server_default=text("10"),
    )
    source_scene_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    status: Mapped[VraPrescriptionStatus] = mapped_column(
        ENUM(
            VraPrescriptionStatus,
            name="vra_prescription_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=VraPrescriptionStatus.DRAFT,
        server_default=text("'draft'"),
    )
    export_format: Mapped[VraExportFormat] = mapped_column(
        ENUM(
            VraExportFormat,
            name="vra_export_format",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=VraExportFormat.BOTH,
        server_default=text("'both'"),
    )
    label_safety_acknowledged: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    shapefile_object_key: Mapped[str | None] = mapped_column(
        String(320),
        nullable=True,
        unique=True,
        default=None,
    )
    shapefile_filename: Mapped[str | None] = mapped_column(
        String(180),
        nullable=True,
        default=None,
    )
    shapefile_byte_size: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    shapefile_sha256: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        default=None,
    )
    isoxml_object_key: Mapped[str | None] = mapped_column(
        String(320),
        nullable=True,
        unique=True,
        default=None,
    )
    isoxml_filename: Mapped[str | None] = mapped_column(
        String(180),
        nullable=True,
        default=None,
    )
    isoxml_byte_size: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    isoxml_sha256: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        default=None,
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    error_message: Mapped[str | None] = mapped_column(String(240), nullable=True, default=None)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        CheckConstraint("default_out_of_zone_rate >= 0", name="default_rate_nonneg"),
        CheckConstraint(
            "max_allowed_rate IS NULL OR max_allowed_rate >= 0",
            name="max_allowed_rate_nonneg",
        ),
        Index(
            "ix_vra_prescriptions_parcel_created_archived",
            "parcel_id",
            desc("created_at"),
            "archived_at",
        ),
        Index(
            "ix_vra_prescriptions_farm_status_expires",
            "farm_id",
            "status",
            "expires_at",
        ),
    )


class VraZoneRate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable zone geometry snapshot and human-entered target rate for a VRA prescription."""

    __tablename__ = "vra_zone_rates"

    prescription_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("vra_prescriptions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    management_zone_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("management_zones.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    zone_rank: Mapped[int] = mapped_column(Integer, nullable=False)
    zone_code: Mapped[str] = mapped_column(String(16), nullable=False)
    zone_label: Mapped[str] = mapped_column(String(80), nullable=False)
    color_hex: Mapped[str] = mapped_column(String(7), nullable=False)
    geometry: Mapped[WKBElement] = mapped_column(
        Geometry("MULTIPOLYGON", srid=4326, spatial_index=True),
        nullable=False,
    )
    area_ha: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    target_rate_per_ha: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 4),
        nullable=True,
        default=None,
    )
    zone_total_quantity: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 4),
        nullable=True,
        default=None,
    )
    rationale: Mapped[str | None] = mapped_column(String(240), nullable=True, default=None)

    __table_args__ = (
        CheckConstraint(
            "target_rate_per_ha IS NULL OR target_rate_per_ha >= 0",
            name="target_rate_nonneg",
        ),
        UniqueConstraint("prescription_id", "zone_rank", name="uq_vra_zone_rates_rx_rank"),
    )
