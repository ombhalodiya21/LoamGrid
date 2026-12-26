# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import Enum
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    asc,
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


class AdvisorySeverity(str, Enum):
    """Prioritized inspection severity for evidence-linked advisories."""

    INFO = "info"
    MODERATE = "moderate"
    HIGH = "high"


class AdvisoryStatus(str, Enum):
    """Lifecycle status for a persisted advisory."""

    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class TaskPriority(str, Enum):
    """Operational urgency for delegated field tasks."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class TaskStatus(str, Enum):
    """Workflow state for field tasks."""

    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    CANCELLED = "cancelled"


class DigestFrequency(str, Enum):
    """Opt-in email digest delivery cadence."""

    OFF = "off"
    DAILY = "daily"
    WEEKLY = "weekly"


advisory_severity_enum = ENUM(
    *[s.value for s in AdvisorySeverity],
    name="advisory_severity",
    create_type=False,
)

advisory_status_enum = ENUM(
    *[s.value for s in AdvisoryStatus],
    name="advisory_status",
    create_type=False,
)

task_priority_enum = ENUM(
    *[p.value for p in TaskPriority],
    name="task_priority",
    create_type=False,
)

task_status_enum = ENUM(
    *[s.value for s in TaskStatus],
    name="task_status",
    create_type=False,
)

digest_frequency_enum = ENUM(
    *[f.value for f in DigestFrequency],
    name="digest_frequency",
    create_type=False,
)


class Advisory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Deterministic, evidence-linked farm or parcel inspection advisory."""

    __tablename__ = "advisories"

    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parcel_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("parcels.id", ondelete="CASCADE"),
        nullable=True,
        default=None,
        index=True,
    )
    rule_code: Mapped[str] = mapped_column(String(64), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(160), nullable=False)
    severity: Mapped[AdvisorySeverity] = mapped_column(
        ENUM(
            AdvisorySeverity,
            name="advisory_severity",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
    )
    status: Mapped[AdvisoryStatus] = mapped_column(
        ENUM(
            AdvisoryStatus,
            name="advisory_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=AdvisoryStatus.OPEN,
        server_default=text("'open'"),
    )
    epistemic_badge: Mapped[str] = mapped_column(String(24), nullable=False)
    data_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    method_version: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="advisory-rules-v1.0",
        server_default=text("'advisory-rules-v1.0'"),
    )
    thresholds_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    evidence_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    advisory_boundary_note: Mapped[str] = mapped_column(String(320), nullable=False)
    first_detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    snoozed_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    acknowledged_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    dismissed_reason: Mapped[str | None] = mapped_column(
        String(240), nullable=True, default=None
    )

    __table_args__ = (
        Index(
            "uq_advisories_active_fingerprint",
            "farm_id",
            "fingerprint",
            unique=True,
            postgresql_where=text("status IN ('open', 'acknowledged')"),
            sqlite_where=text("status IN ('open', 'acknowledged')"),
        ),
        Index(
            "ix_advisories_farm_status_sev_eval_desc",
            "farm_id",
            "status",
            "severity",
            desc("last_evaluated_at"),
        ),
        Index(
            "ix_advisories_parcel_status",
            "parcel_id",
            "status",
        ),
    )


class FieldTask(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Actionable field task delegated within a farm and optionally linked to an advisory."""

    __tablename__ = "field_tasks"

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
    advisory_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("advisories.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    category: Mapped[str] = mapped_column(
        String(48),
        nullable=False,
        default="inspection",
        server_default=text("'inspection'"),
    )
    priority: Mapped[TaskPriority] = mapped_column(
        ENUM(
            TaskPriority,
            name="task_priority",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=TaskPriority.MEDIUM,
        server_default=text("'medium'"),
    )
    status: Mapped[TaskStatus] = mapped_column(
        ENUM(
            TaskStatus,
            name="task_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=TaskStatus.TODO,
        server_default=text("'todo'"),
    )
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True, default=None, index=True)
    assigned_to_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
        index=True,
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    completed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    completion_notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)

    __table_args__ = (
        Index(
            "ix_field_tasks_farm_status_due",
            "farm_id",
            "status",
            asc("due_date"),
        ),
        Index(
            "ix_field_tasks_assigned_status",
            "assigned_to_user_id",
            "status",
        ),
    )


class NotificationPreference(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-user, per-farm strictly opt-in email digest schedule and content filters."""

    __tablename__ = "notification_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
    )
    digest_frequency: Mapped[DigestFrequency] = mapped_column(
        ENUM(
            DigestFrequency,
            name="digest_frequency",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            create_type=False,
        ),
        nullable=False,
        default=DigestFrequency.OFF,
        server_default=text("'off'"),
    )
    digest_hour_local: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=7,
        server_default=text("7"),
    )
    digest_weekday: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    include_open_advisories: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    include_due_tasks: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    include_low_stock: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    send_when_empty: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    last_digest_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    __table_args__ = (
        CheckConstraint(
            "digest_hour_local >= 0 AND digest_hour_local <= 23",
            name="digest_hour_range",
        ),
        CheckConstraint(
            "digest_weekday >= 0 AND digest_weekday <= 6",
            name="digest_weekday_range",
        ),
        UniqueConstraint("user_id", "farm_id", name="uq_notification_prefs_user_farm"),
    )


class DigestDelivery(UUIDPrimaryKeyMixin, Base):
    """Idempotency ledger preventing duplicate scheduled digest emails per local date."""

    __tablename__ = "digest_deliveries"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id", ondelete="CASCADE"),
        nullable=False,
    )
    digest_local_date: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_kind: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="scheduled",
        server_default=text("'scheduled'"),
    )
    advisory_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    due_task_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="sent",
        server_default=text("'sent'"),
    )
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        Index(
            "uq_digest_deliveries_scheduled_once",
            "user_id",
            "farm_id",
            "digest_local_date",
            unique=True,
            postgresql_where=text("delivery_kind = 'scheduled'"),
            sqlite_where=text("delivery_kind = 'scheduled'"),
        ),
        Index(
            "ix_digest_deliveries_farm_date",
            "farm_id",
            desc("digest_local_date"),
        ),
    )
