# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    String,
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


class ExportFormat(str, Enum):
    """Supported provenance-complete research export formats."""

    GEOJSON = "geojson"
    CSV = "csv"
    JSON = "json"


class ExportStatus(str, Enum):
    """Lifecycle states for asynchronous research export artifacts."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    EXPIRED = "expired"


export_format_enum = ENUM(
    *[f.value for f in ExportFormat],
    name="export_format",
    create_type=False,
)

export_status_enum = ENUM(
    *[s.value for s in ExportStatus],
    name="export_status",
    create_type=False,
)


class ResearchExport(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Async provenance-complete research export bundle persisted in object storage."""

    __tablename__ = "research_exports"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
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
    format: Mapped[ExportFormat] = mapped_column(
        ENUM(
            ExportFormat,
            name="export_format",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    status: Mapped[ExportStatus] = mapped_column(
        ENUM(
            ExportStatus,
            name="export_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=ExportStatus.QUEUED,
        server_default=text("'queued'"),
    )
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    domains_json: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
    )
    filters_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    object_key: Mapped[str | None] = mapped_column(
        String(320),
        nullable=True,
        unique=True,
        default=None,
    )
    filename: Mapped[str | None] = mapped_column(String(180), nullable=True, default=None)
    mime_type: Mapped[str | None] = mapped_column(String(80), nullable=True, default=None)
    byte_size: Mapped[int | None] = mapped_column(BigInteger, nullable=True, default=None)
    sha256_checksum: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    row_counts_json: Mapped[dict[str, int]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    provenance_summary_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    error_message: Mapped[str | None] = mapped_column(String(240), nullable=True, default=None)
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

    __table_args__ = (
        Index(
            "ix_research_exports_farm_created_desc",
            "farm_id",
            desc("created_at"),
        ),
        Index(
            "ix_research_exports_status_expires",
            "status",
            "expires_at",
        ),
    )
