# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import Enum

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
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


class SoilPropertyCode(str, Enum):
    """Canonical ISRIC SoilGrids v2.0 property identifiers."""

    PHH2O = "phh2o"
    SOC = "soc"
    NITROGEN = "nitrogen"
    CLAY = "clay"
    SAND = "sand"
    SILT = "silt"
    BDOD = "bdod"
    CEC = "cec"


class SoilDepthInterval(str, Enum):
    """Standard 6 ISRIC SoilGrids v2.0 depth intervals."""

    D0_5 = "0-5cm"
    D5_15 = "5-15cm"
    D15_30 = "15-30cm"
    D30_60 = "30-60cm"
    D60_100 = "60-100cm"
    D100_200 = "100-200cm"


class SoilEstimateStatus(str, Enum):
    """Availability status of a SoilGrids 250 m baseline estimate cell."""

    AVAILABLE = "available"
    UNAVAILABLE_MASKED = "unavailable_masked"


class SoilAnalyteCode(str, Enum):
    """Canonical verified laboratory soil assay analytes."""

    PH = "ph"
    ORGANIC_CARBON_PCT = "organic_carbon_pct"
    CLAY_PCT = "clay_pct"
    SAND_PCT = "sand_pct"
    SILT_PCT = "silt_pct"
    BULK_DENSITY_G_CM3 = "bulk_density_g_cm3"
    CEC_CMOL_KG = "cec_cmol_kg"
    NITROGEN_PPM = "nitrogen_ppm"
    PHOSPHORUS_PPM = "phosphorus_ppm"
    POTASSIUM_PPM = "potassium_ppm"
    EC_DS_M = "ec_ds_m"


soil_property_code_enum = ENUM(
    *[m.value for m in SoilPropertyCode],
    name="soil_property_code",
    create_type=False,
)

soil_depth_interval_enum = ENUM(
    *[m.value for m in SoilDepthInterval],
    name="soil_depth_interval",
    create_type=False,
)

soil_estimate_status_enum = ENUM(
    *[m.value for m in SoilEstimateStatus],
    name="soil_estimate_status",
    create_type=False,
)

soil_analyte_code_enum = ENUM(
    *[m.value for m in SoilAnalyteCode],
    name="soil_analyte_code",
    create_type=False,
)


class SoilEstimate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """ISRIC SoilGrids v2.0 250 m modeled baseline predictions (global_model / ESTIMATED)."""

    __tablename__ = "soil_estimates"

    parcel_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("parcels.id", ondelete="CASCADE"),
        nullable=False,
    )
    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="soilgrids",
        server_default=text("'soilgrids'"),
    )
    provider_version: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="v2.0",
        server_default=text("'v2.0'"),
    )
    spatial_cell_key: Mapped[str] = mapped_column(String(120), nullable=False)
    query_lon: Mapped[float] = mapped_column(Float, nullable=False)
    query_lat: Mapped[float] = mapped_column(Float, nullable=False)
    spatial_resolution_m: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=250,
        server_default=text("250"),
    )
    property_code: Mapped[SoilPropertyCode] = mapped_column(
        ENUM(
            SoilPropertyCode,
            name="soil_property_code",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    depth_label: Mapped[SoilDepthInterval] = mapped_column(
        ENUM(
            SoilDepthInterval,
            name="soil_depth_interval",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    depth_top_cm: Mapped[int] = mapped_column(Integer, nullable=False)
    depth_bottom_cm: Mapped[int] = mapped_column(Integer, nullable=False)
    mean_value: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    q05_value: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    q50_value: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    q95_value: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    uncertainty_value: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    unit: Mapped[str] = mapped_column(String(24), nullable=False)
    mapped_unit: Mapped[str] = mapped_column(String(24), nullable=False)
    conversion_factor: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[SoilEstimateStatus] = mapped_column(
        ENUM(
            SoilEstimateStatus,
            name="soil_estimate_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    source_identifier: Mapped[str] = mapped_column(String(160), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_stale_cache: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    __table_args__ = (
        UniqueConstraint(
            "parcel_id",
            "provider",
            "property_code",
            "depth_label",
            name="uq_soil_estimates_parcel_prop_depth",
        ),
        Index(
            "ix_soil_estimates_parcel_prop_depth_top",
            "parcel_id",
            "property_code",
            "depth_top_cm",
        ),
    )


class SoilSample(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Physical field soil sampling event & GPS point (lab_measured / MEASURED)."""

    __tablename__ = "soil_samples"

    parcel_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("parcels.id", ondelete="CASCADE"),
        nullable=False,
    )
    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
    )
    sample_code: Mapped[str] = mapped_column(String(64), nullable=False)
    location: Mapped[WKBElement] = mapped_column(
        Geometry("POINT", srid=4326, spatial_index=True),
        nullable=False,
    )
    sampled_at: Mapped[date] = mapped_column(Date, nullable=False)
    depth_top_cm: Mapped[int] = mapped_column(Integer, nullable=False)
    depth_bottom_cm: Mapped[int] = mapped_column(Integer, nullable=False)
    lab_name: Mapped[str | None] = mapped_column(String(140), nullable=True, default=None)
    lab_report_id: Mapped[str | None] = mapped_column(String(120), nullable=True, default=None)
    lab_method: Mapped[str | None] = mapped_column(String(140), nullable=True, default=None)
    within_parcel_boundary: Mapped[bool] = mapped_column(Boolean, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        Index(
            "uq_soil_samples_parcel_code_active",
            "parcel_id",
            "sample_code",
            unique=True,
            postgresql_where=text("archived_at IS NULL"),
            sqlite_where=text("archived_at IS NULL"),
        ),
        Index(
            "ix_soil_samples_parcel_sampled_archived",
            "parcel_id",
            desc("sampled_at"),
            "archived_at",
        ),
    )


class SoilLabResult(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Verified laboratory analyte measurements linked to a physical SoilSample."""

    __tablename__ = "soil_lab_results"

    sample_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("soil_samples.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    analyte_code: Mapped[SoilAnalyteCode] = mapped_column(
        ENUM(
            SoilAnalyteCode,
            name="soil_analyte_code",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    measured_value: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(24), nullable=False)
    analytical_method: Mapped[str | None] = mapped_column(
        String(120),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        UniqueConstraint(
            "sample_id",
            "analyte_code",
            name="uq_soil_lab_results_sample_analyte",
        ),
    )
