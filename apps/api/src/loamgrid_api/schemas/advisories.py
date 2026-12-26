# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from loamgrid_core.models.advisories import (
    AdvisorySeverity,
    AdvisoryStatus,
    DigestFrequency,
    TaskPriority,
    TaskStatus,
)

TaskCategoryLiteral = Literal[
    "inspection",
    "irrigation",
    "spraying",
    "fertilization",
    "sampling",
    "maintenance",
    "harvest",
    "other",
]


class AdvisorySchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    parcel_id: uuid.UUID | None
    parcel_name: str | None
    rule_code: str
    fingerprint: str
    severity: AdvisorySeverity
    status: AdvisoryStatus
    epistemic_badge: str
    data_kind: str
    title: str
    summary: str
    recommended_action: str
    method_version: str
    thresholds_json: dict[str, Any]
    evidence_json: dict[str, Any]
    advisory_boundary_note: str
    first_detected_at: datetime
    last_evaluated_at: datetime
    snoozed_until: datetime | None
    acknowledged_by_user_id: uuid.UUID | None
    acknowledged_at: datetime | None
    resolved_at: datetime | None
    dismissed_reason: str | None
    task_count: int
    created_at: datetime
    updated_at: datetime


class AdvisoryListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    items: list[AdvisorySchema]
    total: int
    limit: int
    offset: int
    open_high: int
    open_moderate: int
    open_info: int
    open_total: int


class EvaluateAdvisoriesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID | None = None
    async_mode: bool = False


class EvaluateAdvisoriesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    parcel_id: uuid.UUID | None
    created: int
    updated: int
    resolved: int
    open_total: int
    async_job_id: uuid.UUID | None = None


class UpdateAdvisoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["acknowledge", "snooze", "dismiss", "resolve", "reopen"]
    snooze_days: int | None = Field(default=None, ge=1, le=30)
    dismissed_reason: str | None = Field(default=None, max_length=240)


class ConvertAdvisoryToTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    category: TaskCategoryLiteral | None = None
    priority: TaskPriority | None = None
    due_date: date | None = None
    assigned_to_user_id: uuid.UUID | None = None


class FieldTaskSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    parcel_id: uuid.UUID | None
    parcel_name: str | None
    advisory_id: uuid.UUID | None
    advisory_title: str | None
    advisory_rule_code: str | None
    title: str
    description: str | None
    category: str
    priority: TaskPriority
    status: TaskStatus
    due_date: date | None
    is_overdue: bool
    assigned_to_user_id: uuid.UUID | None
    assignee_display_name: str | None
    created_by_user_id: uuid.UUID | None
    completed_by_user_id: uuid.UUID | None
    completed_at: datetime | None
    completion_notes: str | None
    created_at: datetime
    updated_at: datetime


class FieldTaskListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    items: list[FieldTaskSchema]
    total: int
    limit: int
    offset: int
    todo_count: int
    in_progress_count: int
    overdue_count: int
    done_count: int


class CreateFieldTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    parcel_id: uuid.UUID | None = None
    advisory_id: uuid.UUID | None = None
    category: TaskCategoryLiteral = "inspection"
    priority: TaskPriority = TaskPriority.MEDIUM
    due_date: date | None = None
    assigned_to_user_id: uuid.UUID | None = None


class UpdateFieldTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    parcel_id: uuid.UUID | None = None
    category: TaskCategoryLiteral | None = None
    priority: TaskPriority | None = None
    status: TaskStatus | None = None
    due_date: date | None = None
    assigned_to_user_id: uuid.UUID | None = None
    completion_notes: str | None = Field(default=None, max_length=4000)


class ArchiveTaskResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    archived: bool
    archived_at: datetime


class NotificationPreferenceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID
    farm_id: uuid.UUID
    farm_timezone: str
    digest_frequency: DigestFrequency
    digest_hour_local: int
    digest_weekday: int
    include_open_advisories: bool
    include_due_tasks: bool
    include_low_stock: bool
    send_when_empty: bool
    last_digest_sent_at: datetime | None


class UpdateNotificationPreferenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    digest_frequency: DigestFrequency | None = None
    digest_hour_local: int | None = Field(default=None, ge=0, le=23)
    digest_weekday: int | None = Field(default=None, ge=0, le=6)
    include_open_advisories: bool | None = None
    include_due_tasks: bool | None = None
    include_low_stock: bool | None = None
    send_when_empty: bool | None = None


class TestDigestResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sent: bool
    recipient_email: str
    advisory_count: int
    due_task_count: int
    low_stock_count: int
    message_id: str | None = None
