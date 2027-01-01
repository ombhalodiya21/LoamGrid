# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ENUM, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from loamgrid_core.models.base import (
    Base,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class RollupCalibrationStatus(str, Enum):
    """Calibration evidence flag captured on a materialized season rollup."""

    CALIBRATED = "calibrated"
    DEFAULT_UNCALIBRATED = "default_uncalibrated"


class CropRotationFamily(str, Enum):
    """Agronomic crop family classification for multi-season rotation history."""

    CEREAL = "cereal"
    LEGUME = "legume"
    OILSEED = "oilseed"
    FIBER = "fiber"
    ROOT_TUBER = "root_tuber"
    VEGETABLE = "vegetable"
    FORAGE = "forage"
    OTHER = "other"


rollup_calibration_status_enum = ENUM(
    *[s.value for s in RollupCalibrationStatus],
    name="rollup_calibration_status",
    create_type=False,
)

crop_rotation_family_enum = ENUM(
    *[f.value for f in CropRotationFamily],
    name="crop_rotation_family",
    create_type=False,
)


class SeasonRollup(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Materialized per-parcel, per-season multi-year agronomic and economic summary."""

    __tablename__ = "season_rollups"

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
    season_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("seasons.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    season_year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    crop_name: Mapped[str] = mapped_column(String(100), nullable=False)
    crop_slug: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    crop_family: Mapped[CropRotationFamily] = mapped_column(
        ENUM(
            CropRotationFamily,
            name="crop_rotation_family",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=CropRotationFamily.OTHER,
        server_default=text("'other'"),
    )
    sowing_date: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    harvest_date: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    parcel_area_ha: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)

    # Harvest & Yield (MEASURED)
    harvest_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    harvested_area_ha: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 4), nullable=True, default=None
    )
    total_harvest_kg: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2), nullable=True, default=None
    )
    yield_t_ha: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 4), nullable=True, default=None
    )
    phi_warning_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )

    # Water Balance & Calibration (ESTIMATED + MEASURED irrigation)
    water_balance_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="insufficient_inputs",
        server_default=text("'insufficient_inputs'"),
    )
    water_balance_days_computed: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    total_precip_mm: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2), nullable=True, default=None
    )
    effective_precip_mm: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2), nullable=True, default=None
    )
    irrigation_mm: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2), nullable=True, default=None
    )
    total_et0_mm: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2), nullable=True, default=None
    )
    total_etc_mm: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2), nullable=True, default=None
    )
    peak_deficit_mm: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2), nullable=True, default=None
    )
    total_gdd: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2), nullable=True, default=None
    )
    water_use_efficiency_kg_m3: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 4), nullable=True, default=None
    )
    calibration_status: Mapped[RollupCalibrationStatus] = mapped_column(
        ENUM(
            RollupCalibrationStatus,
            name="rollup_calibration_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=RollupCalibrationStatus.DEFAULT_UNCALIBRATED,
        server_default=text("'default_uncalibrated'"),
    )
    calibration_source: Mapped[str | None] = mapped_column(
        String(32), nullable=True, default=None
    )
    taw_mm_used: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=100.0,
        server_default=text("100.0"),
    )
    active_calibration_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("parcel_calibrations.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    # Canopy Spectral (ESTIMATED)
    ready_scene_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    cloudy_scene_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    peak_ndvi: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    peak_ndvi_date: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    mean_ndvi: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    integrated_ndvi: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    peak_ndmi: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    mean_ndmi: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    spectral_20m_disclosed: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    # Operations & Nutrients (MEASURED)
    applied_n_kg_ha: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0"),
    )
    applied_p2o5_kg_ha: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0"),
    )
    applied_k2o_kg_ha: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0"),
    )
    application_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    scouting_event_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )

    # Multi-Currency Exact Decimal Economics (JSONB)
    economics_by_currency_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )

    # Metadata & Freshness
    is_stale: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        index=True,
    )
    method_version: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="multi-season-analytics-v1.0",
        server_default=text("'multi-season-analytics-v1.0'"),
    )
    assumptions_json: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("parcel_id", "season_id", name="uq_season_rollups_parcel_season"),
        Index(
            "ix_season_rollups_farm_year_crop",
            "farm_id",
            "season_year",
            "crop_slug",
        ),
        Index(
            "ix_season_rollups_farm_stale",
            "farm_id",
            "is_stale",
        ),
    )
