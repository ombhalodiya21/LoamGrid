# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date
from enum import Enum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    desc,
    text,
)
from sqlalchemy.dialects.postgresql import ENUM, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from loamgrid_core.models.base import (
    Base,
    SoftDeleteMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class CalibrationSource(str, Enum):
    """Evidence origin for a local parcel FAO-56 calibration override."""

    LAB_CALIBRATED = "lab_calibrated"
    SENSOR_CALIBRATED = "sensor_calibrated"
    FIELD_TRIAL = "field_trial"
    AGRONOMIST_OVERRIDE = "agronomist_override"


calibration_source_enum = ENUM(
    *[s.value for s in CalibrationSource],
    name="calibration_source",
    create_type=False,
)


class ParcelCalibration(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Local parcel or season FAO-56 TAW / Kc calibration override with audit rationale."""

    __tablename__ = "parcel_calibrations"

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
    calibration_source: Mapped[CalibrationSource] = mapped_column(
        ENUM(
            CalibrationSource,
            name="calibration_source",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    taw_mm: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    root_depth_m: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    kc_ini_override: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    kc_mid_override: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    kc_end_override: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    soil_sample_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("soil_samples.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        CheckConstraint(
            "taw_mm IS NULL OR (taw_mm >= 20.0 AND taw_mm <= 350.0)",
            name="taw_mm_range",
        ),
        CheckConstraint(
            "root_depth_m IS NULL OR (root_depth_m >= 0.1 AND root_depth_m <= 3.0)",
            name="root_depth_m_range",
        ),
        CheckConstraint(
            "kc_ini_override IS NULL OR (kc_ini_override >= 0.15 AND kc_ini_override <= 1.60)",
            name="kc_ini_override_range",
        ),
        CheckConstraint(
            "kc_mid_override IS NULL OR (kc_mid_override >= 0.15 AND kc_mid_override <= 1.60)",
            name="kc_mid_override_range",
        ),
        CheckConstraint(
            "kc_end_override IS NULL OR (kc_end_override >= 0.15 AND kc_end_override <= 1.60)",
            name="kc_end_override_range",
        ),
        Index(
            "uq_parcel_calibrations_active_season",
            "parcel_id",
            "season_id",
            unique=True,
            postgresql_where=text(
                "is_active IS TRUE AND archived_at IS NULL AND season_id IS NOT NULL"
            ),
            sqlite_where=text(
                "is_active = 1 AND archived_at IS NULL AND season_id IS NOT NULL"
            ),
        ),
        Index(
            "uq_parcel_calibrations_active_parcel",
            "parcel_id",
            unique=True,
            postgresql_where=text(
                "is_active IS TRUE AND archived_at IS NULL AND season_id IS NULL"
            ),
            sqlite_where=text(
                "is_active = 1 AND archived_at IS NULL AND season_id IS NULL"
            ),
        ),
        Index(
            "ix_parcel_calibrations_parcel_active_archived",
            "parcel_id",
            "is_active",
            "archived_at",
        ),
    )


class ResearchExperiment(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Saved multi-parcel side-by-side comparison experiment configuration."""

    __tablename__ = "research_experiments"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    hypothesis_notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    parcel_ids_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    metrics_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    include_simulated_telemetry: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        Index(
            "ix_research_experiments_farm_created_archived",
            "farm_id",
            desc("created_at"),
            "archived_at",
        ),
    )
