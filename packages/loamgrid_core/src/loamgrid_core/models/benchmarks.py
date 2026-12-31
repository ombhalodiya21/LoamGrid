# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    desc,
    text,
)
from sqlalchemy.dialects.postgresql import ENUM, UUID
from sqlalchemy.orm import Mapped, mapped_column

from loamgrid_core.models.base import (
    Base,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class BenchmarkMetricCode(str, Enum):
    """Canonical physical and currency-isolated economic benchmark metrics."""

    YIELD_T_HA = "yield_t_ha"
    WATER_USE_EFFICIENCY_KG_M3 = "water_use_efficiency_kg_m3"
    IRRIGATION_MM_SEASON = "irrigation_mm_season"
    APPLIED_N_KG_HA = "applied_n_kg_ha"
    APPLIED_P2O5_KG_HA = "applied_p2o5_kg_ha"
    APPLIED_K2O_KG_HA = "applied_k2o_kg_ha"
    COST_PER_HA = "cost_per_ha"
    GROSS_REVENUE_PER_HA = "gross_revenue_per_ha"
    NET_MARGIN_PER_HA = "net_margin_per_ha"


benchmark_metric_code_enum = ENUM(
    *[m.value for m in BenchmarkMetricCode],
    name="benchmark_metric_code",
    create_type=False,
)


class BenchmarkOptIn(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Explicit per-farm cooperative benchmarking consent and granular sharing controls."""

    __tablename__ = "benchmark_opt_ins"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    is_opted_in: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    region_code: Mapped[str] = mapped_column(String(64), nullable=False)
    share_yield: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    share_water_efficiency: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    share_nutrients: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    share_economics: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    consent_version: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="benchmark-consent-v1.0",
        server_default=text("'benchmark-consent-v1.0'"),
    )
    opted_in_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    opted_in_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    revoked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )

    __table_args__ = (
        Index("ix_benchmark_opt_ins_opted_region", "is_opted_in", "region_code"),
    )


class CooperativeBenchmark(UUIDPrimaryKeyMixin, Base):
    """Materialized k >= 5 anonymous cohort quartile snapshot (zero min/max or farm IDs)."""

    __tablename__ = "cooperative_benchmarks"

    country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    region_code: Mapped[str] = mapped_column(String(64), nullable=False)
    crop_slug: Mapped[str] = mapped_column(String(80), nullable=False)
    season_year: Mapped[int] = mapped_column(Integer, nullable=False)
    metric_code: Mapped[BenchmarkMetricCode] = mapped_column(
        ENUM(
            BenchmarkMetricCode,
            name="benchmark_metric_code",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    currency_code: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="N/A",
        server_default=text("'N/A'"),
    )
    cohort_farm_count: Mapped[int] = mapped_column(Integer, nullable=False)
    cohort_parcel_count: Mapped[int] = mapped_column(Integer, nullable=False)
    calibrated_farm_fraction: Mapped[float | None] = mapped_column(
        Float, nullable=True, default=None
    )
    unit: Mapped[str] = mapped_column(String(24), nullable=False)
    p25_value: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    p50_value: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    p75_value: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    iqr_value: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    method_version: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="cooperative-benchmark-v1.0",
        server_default=text("'cooperative-benchmark-v1.0'"),
    )
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint("cohort_farm_count >= 5", name="ck_coop_benchmarks_min_k5"),
        CheckConstraint("cohort_parcel_count >= 5", name="ck_coop_benchmarks_min_parcels_5"),
        UniqueConstraint(
            "country_code",
            "region_code",
            "crop_slug",
            "season_year",
            "metric_code",
            "currency_code",
            name="uq_coop_benchmarks_cohort_metric",
        ),
        Index(
            "ix_coop_benchmarks_scope",
            "country_code",
            "region_code",
            "crop_slug",
            "season_year",
        ),
        Index("ix_coop_benchmarks_computed_desc", desc("computed_at")),
    )
