# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.advisories import (
    AdvisoryListResponse,
    AdvisorySchema,
    ArchiveTaskResponse,
    ConvertAdvisoryToTaskRequest,
    CreateFieldTaskRequest,
    EvaluateAdvisoriesRequest,
    EvaluateAdvisoriesResponse,
    FieldTaskListResponse,
    FieldTaskSchema,
    NotificationPreferenceResponse,
    TestDigestResponse,
    UpdateAdvisoryRequest,
    UpdateFieldTaskRequest,
    UpdateNotificationPreferenceRequest,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_core.adapters.email import EmailAdapter
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.advisories.evaluator import evaluate_and_persist_farm_advisories
from loamgrid_core.models.advisories import (
    Advisory,
    AdvisorySeverity,
    AdvisoryStatus,
    DigestFrequency,
    FieldTask,
    NotificationPreference,
    TaskPriority,
    TaskStatus,
)
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm, FarmMembership, MembershipStatus
from loamgrid_core.models.parcels import Parcel, ParcelStatus
from loamgrid_core.notifications.digest_service import send_farm_digest_for_user


def _safe_zoneinfo(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _farm_today(farm: Farm, now_utc: datetime | None = None) -> date:
    resolved = _ensure_utc(now_utc or datetime.now(UTC))
    return resolved.astimezone(_safe_zoneinfo(farm.timezone)).date()


def _validate_farm_parcel(db: Session, *, farm_id: uuid.UUID, parcel_id: uuid.UUID) -> Parcel:
    parcel = db.get(Parcel, parcel_id)
    if (
        parcel is None
        or parcel.archived_at is not None
        or parcel.status == ParcelStatus.ARCHIVED
        or parcel.farm_id != farm_id
    ):
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Parcel does not exist or does not belong to this farm.",
        )
    return parcel


def _validate_farm_advisory(
    db: Session, *, farm_id: uuid.UUID, advisory_id: uuid.UUID
) -> Advisory:
    advisory = db.get(Advisory, advisory_id)
    if advisory is None or advisory.farm_id != farm_id:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="Advisory does not exist or does not belong to this farm.",
        )
    return advisory


def _validate_farm_assignee(
    db: Session, *, farm_id: uuid.UUID, assignee_user_id: uuid.UUID
) -> User:
    membership = db.execute(
        select(FarmMembership).where(
            FarmMembership.farm_id == farm_id,
            FarmMembership.user_id == assignee_user_id,
            FarmMembership.status == MembershipStatus.ACTIVE,
        )
    ).scalar_one_or_none()
    if membership is None:
        raise AppError(
            status_code=422,
            code="invalid_assignee",
            message="Assignee must hold an active membership on this farm.",
        )
    user = db.get(User, assignee_user_id)
    if user is None or user.archived_at is not None or not user.is_active:
        raise AppError(
            status_code=422,
            code="invalid_assignee",
            message="Assignee user account is not active.",
        )
    return user


def _to_advisory_schema(
    adv: Advisory,
    *,
    parcel_name: str | None,
    task_count: int,
) -> AdvisorySchema:
    return AdvisorySchema(
        id=adv.id,
        farm_id=adv.farm_id,
        parcel_id=adv.parcel_id,
        parcel_name=parcel_name,
        rule_code=adv.rule_code,
        fingerprint=adv.fingerprint,
        severity=adv.severity,
        status=adv.status,
        epistemic_badge=adv.epistemic_badge,
        data_kind=adv.data_kind,
        title=adv.title,
        summary=adv.summary,
        recommended_action=adv.recommended_action,
        method_version=adv.method_version,
        thresholds_json=adv.thresholds_json or {},
        evidence_json=adv.evidence_json or {},
        advisory_boundary_note=adv.advisory_boundary_note,
        first_detected_at=_ensure_utc(adv.first_detected_at),
        last_evaluated_at=_ensure_utc(adv.last_evaluated_at),
        snoozed_until=_ensure_utc(adv.snoozed_until) if adv.snoozed_until else None,
        acknowledged_by_user_id=adv.acknowledged_by_user_id,
        acknowledged_at=_ensure_utc(adv.acknowledged_at) if adv.acknowledged_at else None,
        resolved_at=_ensure_utc(adv.resolved_at) if adv.resolved_at else None,
        dismissed_reason=adv.dismissed_reason,
        task_count=task_count,
        created_at=_ensure_utc(adv.created_at),
        updated_at=_ensure_utc(adv.updated_at),
    )


def _to_task_schema(
    task: FieldTask,
    *,
    farm_today: date,
    parcel_name: str | None,
    assignee_display_name: str | None,
    advisory_title: str | None,
    advisory_rule_code: str | None,
) -> FieldTaskSchema:
    is_overdue = (
        task.due_date is not None
        and task.due_date < farm_today
        and task.status in (TaskStatus.TODO, TaskStatus.IN_PROGRESS)
    )
    return FieldTaskSchema(
        id=task.id,
        farm_id=task.farm_id,
        parcel_id=task.parcel_id,
        parcel_name=parcel_name,
        advisory_id=task.advisory_id,
        advisory_title=advisory_title,
        advisory_rule_code=advisory_rule_code,
        title=task.title,
        description=task.description,
        category=task.category,
        priority=task.priority,
        status=task.status,
        due_date=task.due_date,
        is_overdue=is_overdue,
        assigned_to_user_id=task.assigned_to_user_id,
        assignee_display_name=assignee_display_name,
        created_by_user_id=task.created_by_user_id,
        completed_by_user_id=task.completed_by_user_id,
        completed_at=_ensure_utc(task.completed_at) if task.completed_at else None,
        completion_notes=task.completion_notes,
        created_at=_ensure_utc(task.created_at),
        updated_at=_ensure_utc(task.updated_at),
    )


def _task_schema_for_row(db: Session, *, task: FieldTask, farm: Farm) -> FieldTaskSchema:
    parcel_name: str | None = None
    if task.parcel_id is not None:
        parcel = db.get(Parcel, task.parcel_id)
        if parcel is not None and parcel.archived_at is None:
            parcel_name = parcel.name

    assignee_name: str | None = None
    if task.assigned_to_user_id is not None:
        assignee = db.get(User, task.assigned_to_user_id)
        if assignee is not None:
            assignee_name = assignee.display_name

    adv_title: str | None = None
    adv_rule: str | None = None
    if task.advisory_id is not None:
        adv = db.get(Advisory, task.advisory_id)
        if adv is not None:
            adv_title = adv.title
            adv_rule = adv.rule_code

    return _to_task_schema(
        task,
        farm_today=_farm_today(farm),
        parcel_name=parcel_name,
        assignee_display_name=assignee_name,
        advisory_title=adv_title,
        advisory_rule_code=adv_rule,
    )


# ---------------------------------------------------------------------------
# Advisories
# ---------------------------------------------------------------------------


def list_farm_advisories(
    db: Session,
    *,
    farm_id: uuid.UUID,
    parcel_id: uuid.UUID | None = None,
    status: AdvisoryStatus | None = None,
    severity: AdvisorySeverity | None = None,
    include_snoozed: bool = False,
    limit: int = 25,
    offset: int = 0,
) -> AdvisoryListResponse:
    now_utc = datetime.now(UTC)
    where_clauses = [Advisory.farm_id == farm_id]
    if parcel_id is not None:
        where_clauses.append(Advisory.parcel_id == parcel_id)
    if status is not None:
        where_clauses.append(Advisory.status == status)
    if severity is not None:
        where_clauses.append(Advisory.severity == severity)
    if not include_snoozed:
        where_clauses.append(
            or_(Advisory.snoozed_until.is_(None), Advisory.snoozed_until <= now_utc)
        )

    total = int(
        db.execute(select(func.count()).select_from(Advisory).where(*where_clauses)).scalar_one()
    )

    severity_order = case(
        (Advisory.severity == AdvisorySeverity.HIGH, 0),
        (Advisory.severity == AdvisorySeverity.MODERATE, 1),
        else_=2,
    )
    rows = db.execute(
        select(Advisory, Parcel.name)
        .outerjoin(Parcel, Parcel.id == Advisory.parcel_id)
        .where(*where_clauses)
        .order_by(severity_order.asc(), Advisory.last_evaluated_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    adv_ids = [r[0].id for r in rows]
    task_counts: dict[uuid.UUID, int] = {}
    if adv_ids:
        count_rows = db.execute(
            select(FieldTask.advisory_id, func.count())
            .where(
                FieldTask.advisory_id.in_(adv_ids),
                FieldTask.archived_at.is_(None),
            )
            .group_by(FieldTask.advisory_id)
        ).all()
        for aid, cnt in count_rows:
            if aid is not None:
                task_counts[aid] = int(cnt)

    items = [
        _to_advisory_schema(
            adv,
            parcel_name=p_name,
            task_count=task_counts.get(adv.id, 0),
        )
        for adv, p_name in rows
    ]

    # Open summary counts across non-snoozed open advisories for the farm (or filtered parcel)
    summary_where = [
        Advisory.farm_id == farm_id,
        Advisory.status == AdvisoryStatus.OPEN,
    ]
    if parcel_id is not None:
        summary_where.append(Advisory.parcel_id == parcel_id)
    if not include_snoozed:
        summary_where.append(
            or_(Advisory.snoozed_until.is_(None), Advisory.snoozed_until <= now_utc)
        )

    open_counts_rows = db.execute(
        select(Advisory.severity, func.count())
        .where(*summary_where)
        .group_by(Advisory.severity)
    ).all()
    counts_by_sev = {sev: int(cnt) for sev, cnt in open_counts_rows}
    open_high = counts_by_sev.get(AdvisorySeverity.HIGH, 0)
    open_moderate = counts_by_sev.get(AdvisorySeverity.MODERATE, 0)
    open_info = counts_by_sev.get(AdvisorySeverity.INFO, 0)

    return AdvisoryListResponse(
        farm_id=farm_id,
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        open_high=open_high,
        open_moderate=open_moderate,
        open_info=open_info,
        open_total=open_high + open_moderate + open_info,
    )


def evaluate_farm_advisories(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    payload: EvaluateAdvisoriesRequest,
    dispatcher: JobDispatcher,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> EvaluateAdvisoriesResponse:
    if payload.parcel_id is not None:
        _validate_farm_parcel(db, farm_id=farm.id, parcel_id=payload.parcel_id)

    if payload.async_mode:
        dedupe_scope = str(payload.parcel_id) if payload.parcel_id else "farm"
        job, _existed = dispatcher.enqueue_unique(
            db,
            job_type="advisories.evaluate_farm",
            dedupe_key=f"advisories:eval:{farm.id}:{dedupe_scope}",
            payload={
                "farm_id": str(farm.id),
                "parcel_id": str(payload.parcel_id) if payload.parcel_id else None,
            },
            farm_id=farm.id,
            resource_type="parcel" if payload.parcel_id else "farm",
            resource_id=payload.parcel_id or farm.id,
            triggered_by_user_id=actor.id,
            stage_label="queued",
        )
        record_audit_event(
            db,
            action="advisories.evaluate",
            resource_type="farm",
            actor_user_id=actor.id,
            farm_id=farm.id,
            resource_id=str(farm.id),
            request_id=request_id,
            ip_address=ip_address,
            detail={
                "async_mode": True,
                "job_id": str(job.id),
                "parcel_id": str(payload.parcel_id) if payload.parcel_id else None,
            },
        )
        db.commit()
        dispatcher.dispatch_after_commit(job)

        open_total = int(
            db.execute(
                select(func.count())
                .select_from(Advisory)
                .where(
                    Advisory.farm_id == farm.id,
                    Advisory.status.in_([AdvisoryStatus.OPEN, AdvisoryStatus.ACKNOWLEDGED]),
                )
            ).scalar_one()
        )
        return EvaluateAdvisoriesResponse(
            farm_id=farm.id,
            parcel_id=payload.parcel_id,
            created=0,
            updated=0,
            resolved=0,
            open_total=open_total,
            async_job_id=job.id,
        )

    result = evaluate_and_persist_farm_advisories(
        db,
        farm_id=farm.id,
        parcel_id=payload.parcel_id,
    )
    record_audit_event(
        db,
        action="advisories.evaluate",
        resource_type="farm",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(farm.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "async_mode": False,
            "parcel_id": str(payload.parcel_id) if payload.parcel_id else None,
            "created": result.created,
            "updated": result.updated,
            "resolved": result.resolved,
        },
    )
    db.commit()

    return EvaluateAdvisoriesResponse(
        farm_id=farm.id,
        parcel_id=payload.parcel_id,
        created=result.created,
        updated=result.updated,
        resolved=result.resolved,
        open_total=result.open_total,
        async_job_id=None,
    )


def update_advisory(
    db: Session,
    *,
    advisory: Advisory,
    actor: User,
    payload: UpdateAdvisoryRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> AdvisorySchema:
    now_utc = datetime.now(UTC)

    if payload.action == "acknowledge":
        advisory.status = AdvisoryStatus.ACKNOWLEDGED
        advisory.acknowledged_by_user_id = actor.id
        advisory.acknowledged_at = now_utc
    elif payload.action == "snooze":
        days = payload.snooze_days or 7
        advisory.snoozed_until = now_utc + timedelta(days=days)
    elif payload.action == "dismiss":
        advisory.status = AdvisoryStatus.DISMISSED
        advisory.dismissed_reason = (
            payload.dismissed_reason.strip() if payload.dismissed_reason else None
        )
        advisory.updated_at = now_utc
    elif payload.action == "resolve":
        advisory.status = AdvisoryStatus.RESOLVED
        advisory.resolved_at = now_utc
    elif payload.action == "reopen":
        advisory.status = AdvisoryStatus.OPEN
        advisory.snoozed_until = None
        advisory.resolved_at = None
        advisory.dismissed_reason = None

    record_audit_event(
        db,
        action="advisory.update",
        resource_type="advisory",
        actor_user_id=actor.id,
        farm_id=advisory.farm_id,
        resource_id=str(advisory.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"action": payload.action, "status": advisory.status.value},
    )
    db.commit()
    db.refresh(advisory)

    parcel_name: str | None = None
    if advisory.parcel_id is not None:
        parcel = db.get(Parcel, advisory.parcel_id)
        if parcel is not None:
            parcel_name = parcel.name
    task_count = int(
        db.execute(
            select(func.count())
            .select_from(FieldTask)
            .where(
                FieldTask.advisory_id == advisory.id,
                FieldTask.archived_at.is_(None),
            )
        ).scalar_one()
    )
    return _to_advisory_schema(advisory, parcel_name=parcel_name, task_count=task_count)


def _default_task_category_for_rule(rule_code: str) -> str:
    if rule_code in ("water_deficit_inspect", "observed_moisture_low"):
        return "irrigation"
    if rule_code == "spray_window_constrained":
        return "spraying"
    if rule_code == "inventory_stock_alert":
        return "maintenance"
    return "inspection"


def _default_task_priority_for_severity(severity: AdvisorySeverity) -> TaskPriority:
    if severity == AdvisorySeverity.HIGH:
        return TaskPriority.HIGH
    if severity == AdvisorySeverity.MODERATE:
        return TaskPriority.MEDIUM
    return TaskPriority.LOW


def convert_advisory_to_task(
    db: Session,
    *,
    advisory: Advisory,
    farm: Farm,
    actor: User,
    payload: ConvertAdvisoryToTaskRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> FieldTaskSchema:
    if advisory.parcel_id is not None:
        _validate_farm_parcel(db, farm_id=farm.id, parcel_id=advisory.parcel_id)
    if payload.assigned_to_user_id is not None:
        _validate_farm_assignee(
            db, farm_id=farm.id, assignee_user_id=payload.assigned_to_user_id
        )

    now_utc = datetime.now(UTC)
    title = (payload.title.strip() if payload.title else advisory.title)[:160]
    default_desc = f"{advisory.summary}\n\nRecommended inspection: {advisory.recommended_action}"
    description = payload.description.strip() if payload.description else default_desc
    category = payload.category or _default_task_category_for_rule(advisory.rule_code)
    priority = payload.priority or _default_task_priority_for_severity(advisory.severity)

    task = FieldTask(
        farm_id=farm.id,
        parcel_id=advisory.parcel_id,
        advisory_id=advisory.id,
        title=title,
        description=description,
        category=category,
        priority=priority,
        status=TaskStatus.TODO,
        due_date=payload.due_date,
        assigned_to_user_id=payload.assigned_to_user_id,
        created_by_user_id=actor.id,
    )
    db.add(task)

    if advisory.status == AdvisoryStatus.OPEN:
        advisory.status = AdvisoryStatus.ACKNOWLEDGED
        advisory.acknowledged_by_user_id = actor.id
        advisory.acknowledged_at = now_utc

    db.flush()

    record_audit_event(
        db,
        action="field_task.create_from_advisory",
        resource_type="field_task",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(task.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "advisory_id": str(advisory.id),
            "rule_code": advisory.rule_code,
            "assigned_to_user_id": (
                str(payload.assigned_to_user_id) if payload.assigned_to_user_id else None
            ),
        },
    )
    db.commit()
    db.refresh(task)
    return _task_schema_for_row(db, task=task, farm=farm)


# ---------------------------------------------------------------------------
# Field Tasks
# ---------------------------------------------------------------------------


def list_farm_tasks(
    db: Session,
    *,
    farm: Farm,
    parcel_id: uuid.UUID | None = None,
    status: TaskStatus | None = None,
    assigned_to_user_id: uuid.UUID | None = None,
    overdue_only: bool = False,
    limit: int = 25,
    offset: int = 0,
) -> FieldTaskListResponse:
    farm_today = _farm_today(farm)
    base_where = [
        FieldTask.farm_id == farm.id,
        FieldTask.archived_at.is_(None),
    ]
    filter_where = list(base_where)
    if parcel_id is not None:
        filter_where.append(FieldTask.parcel_id == parcel_id)
    if status is not None:
        filter_where.append(FieldTask.status == status)
    if assigned_to_user_id is not None:
        filter_where.append(FieldTask.assigned_to_user_id == assigned_to_user_id)
    if overdue_only:
        filter_where.append(FieldTask.due_date.is_not(None))
        filter_where.append(FieldTask.due_date < farm_today)
        filter_where.append(FieldTask.status.in_([TaskStatus.TODO, TaskStatus.IN_PROGRESS]))

    total = int(
        db.execute(select(func.count()).select_from(FieldTask).where(*filter_where)).scalar_one()
    )

    status_rank = case(
        (FieldTask.status == TaskStatus.IN_PROGRESS, 0),
        (FieldTask.status == TaskStatus.TODO, 1),
        (FieldTask.status == TaskStatus.DONE, 2),
        else_=3,
    )
    rows = db.execute(
        select(FieldTask, Parcel.name, User.display_name, Advisory.title, Advisory.rule_code)
        .outerjoin(Parcel, Parcel.id == FieldTask.parcel_id)
        .outerjoin(User, User.id == FieldTask.assigned_to_user_id)
        .outerjoin(Advisory, Advisory.id == FieldTask.advisory_id)
        .where(*filter_where)
        .order_by(
            status_rank.asc(),
            FieldTask.due_date.asc().nulls_last(),
            FieldTask.created_at.desc(),
        )
        .limit(limit)
        .offset(offset)
    ).all()

    items = [
        _to_task_schema(
            task,
            farm_today=farm_today,
            parcel_name=p_name,
            assignee_display_name=u_name,
            advisory_title=adv_title,
            advisory_rule_code=adv_rule,
        )
        for task, p_name, u_name, adv_title, adv_rule in rows
    ]

    summary_where = list(base_where)
    if parcel_id is not None:
        summary_where.append(FieldTask.parcel_id == parcel_id)

    status_counts = dict(
        db.execute(
            select(FieldTask.status, func.count())
            .where(*summary_where)
            .group_by(FieldTask.status)
        ).all()
    )
    overdue_count = int(
        db.execute(
            select(func.count())
            .select_from(FieldTask)
            .where(
                *summary_where,
                FieldTask.due_date.is_not(None),
                FieldTask.due_date < farm_today,
                FieldTask.status.in_([TaskStatus.TODO, TaskStatus.IN_PROGRESS]),
            )
        ).scalar_one()
    )

    return FieldTaskListResponse(
        farm_id=farm.id,
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        todo_count=int(status_counts.get(TaskStatus.TODO, 0)),
        in_progress_count=int(status_counts.get(TaskStatus.IN_PROGRESS, 0)),
        overdue_count=overdue_count,
        done_count=int(status_counts.get(TaskStatus.DONE, 0)),
    )


def create_farm_task(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    payload: CreateFieldTaskRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> FieldTaskSchema:
    if payload.parcel_id is not None:
        _validate_farm_parcel(db, farm_id=farm.id, parcel_id=payload.parcel_id)
    if payload.advisory_id is not None:
        _validate_farm_advisory(db, farm_id=farm.id, advisory_id=payload.advisory_id)
    if payload.assigned_to_user_id is not None:
        _validate_farm_assignee(
            db, farm_id=farm.id, assignee_user_id=payload.assigned_to_user_id
        )

    task = FieldTask(
        farm_id=farm.id,
        parcel_id=payload.parcel_id,
        advisory_id=payload.advisory_id,
        title=payload.title.strip(),
        description=payload.description.strip() if payload.description else None,
        category=payload.category,
        priority=payload.priority,
        status=TaskStatus.TODO,
        due_date=payload.due_date,
        assigned_to_user_id=payload.assigned_to_user_id,
        created_by_user_id=actor.id,
    )
    db.add(task)
    db.flush()

    record_audit_event(
        db,
        action="field_task.create",
        resource_type="field_task",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(task.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "category": task.category,
            "priority": task.priority.value,
            "parcel_id": str(task.parcel_id) if task.parcel_id else None,
            "assigned_to_user_id": (
                str(task.assigned_to_user_id) if task.assigned_to_user_id else None
            ),
        },
    )
    db.commit()
    db.refresh(task)
    return _task_schema_for_row(db, task=task, farm=farm)


def update_farm_task(
    db: Session,
    *,
    task: FieldTask,
    farm: Farm,
    actor: User,
    payload: UpdateFieldTaskRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> FieldTaskSchema:
    if "parcel_id" in payload.model_fields_set:
        if payload.parcel_id is not None:
            _validate_farm_parcel(db, farm_id=farm.id, parcel_id=payload.parcel_id)
        task.parcel_id = payload.parcel_id

    if "assigned_to_user_id" in payload.model_fields_set:
        if payload.assigned_to_user_id is not None:
            _validate_farm_assignee(
                db, farm_id=farm.id, assignee_user_id=payload.assigned_to_user_id
            )
        task.assigned_to_user_id = payload.assigned_to_user_id

    if payload.title is not None:
        task.title = payload.title.strip()
    if "description" in payload.model_fields_set:
        task.description = payload.description.strip() if payload.description else None
    if payload.category is not None:
        task.category = payload.category
    if payload.priority is not None:
        task.priority = payload.priority
    if "due_date" in payload.model_fields_set:
        task.due_date = payload.due_date
    if "completion_notes" in payload.model_fields_set:
        task.completion_notes = (
            payload.completion_notes.strip() if payload.completion_notes else None
        )

    if payload.status is not None:
        task.status = payload.status
        if payload.status == TaskStatus.DONE:
            task.completed_at = datetime.now(UTC)
            task.completed_by_user_id = actor.id
        elif payload.status in (TaskStatus.TODO, TaskStatus.IN_PROGRESS):
            task.completed_at = None
            task.completed_by_user_id = None

    record_audit_event(
        db,
        action="field_task.update",
        resource_type="field_task",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(task.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "updated_fields": sorted(payload.model_fields_set),
            "status": task.status.value,
        },
    )
    db.commit()
    db.refresh(task)
    return _task_schema_for_row(db, task=task, farm=farm)


def archive_farm_task(
    db: Session,
    *,
    task: FieldTask,
    farm: Farm,
    actor: User,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> ArchiveTaskResponse:
    now_utc = datetime.now(UTC)
    task.archived_at = now_utc
    record_audit_event(
        db,
        action="field_task.archive",
        resource_type="field_task",
        actor_user_id=actor.id,
        farm_id=farm.id,
        resource_id=str(task.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"title": task.title},
    )
    db.commit()
    return ArchiveTaskResponse(id=task.id, archived=True, archived_at=now_utc)


# ---------------------------------------------------------------------------
# Notification Preferences & Test Digest
# ---------------------------------------------------------------------------


def _to_pref_response(
    *,
    user_id: uuid.UUID,
    farm: Farm,
    pref: NotificationPreference | None,
) -> NotificationPreferenceResponse:
    if pref is None:
        return NotificationPreferenceResponse(
            user_id=user_id,
            farm_id=farm.id,
            farm_timezone=farm.timezone,
            digest_frequency=DigestFrequency.OFF,
            digest_hour_local=7,
            digest_weekday=0,
            include_open_advisories=True,
            include_due_tasks=True,
            include_low_stock=True,
            send_when_empty=False,
            last_digest_sent_at=None,
        )
    return NotificationPreferenceResponse(
        user_id=pref.user_id,
        farm_id=pref.farm_id,
        farm_timezone=farm.timezone,
        digest_frequency=pref.digest_frequency,
        digest_hour_local=pref.digest_hour_local,
        digest_weekday=pref.digest_weekday,
        include_open_advisories=pref.include_open_advisories,
        include_due_tasks=pref.include_due_tasks,
        include_low_stock=pref.include_low_stock,
        send_when_empty=pref.send_when_empty,
        last_digest_sent_at=(
            _ensure_utc(pref.last_digest_sent_at) if pref.last_digest_sent_at else None
        ),
    )


def get_notification_preferences(
    db: Session,
    *,
    user: User,
    farm: Farm,
) -> NotificationPreferenceResponse:
    pref = db.execute(
        select(NotificationPreference).where(
            NotificationPreference.user_id == user.id,
            NotificationPreference.farm_id == farm.id,
        )
    ).scalar_one_or_none()
    return _to_pref_response(user_id=user.id, farm=farm, pref=pref)


def update_notification_preferences(
    db: Session,
    *,
    user: User,
    farm: Farm,
    payload: UpdateNotificationPreferenceRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> NotificationPreferenceResponse:
    pref = db.execute(
        select(NotificationPreference).where(
            NotificationPreference.user_id == user.id,
            NotificationPreference.farm_id == farm.id,
        )
    ).scalar_one_or_none()

    if pref is None:
        pref = NotificationPreference(
            user_id=user.id,
            farm_id=farm.id,
            digest_frequency=payload.digest_frequency or DigestFrequency.OFF,
            digest_hour_local=(
                payload.digest_hour_local if payload.digest_hour_local is not None else 7
            ),
            digest_weekday=payload.digest_weekday if payload.digest_weekday is not None else 0,
            include_open_advisories=(
                payload.include_open_advisories
                if payload.include_open_advisories is not None
                else True
            ),
            include_due_tasks=(
                payload.include_due_tasks if payload.include_due_tasks is not None else True
            ),
            include_low_stock=(
                payload.include_low_stock if payload.include_low_stock is not None else True
            ),
            send_when_empty=(
                payload.send_when_empty if payload.send_when_empty is not None else False
            ),
        )
        db.add(pref)
    else:
        if payload.digest_frequency is not None:
            pref.digest_frequency = payload.digest_frequency
        if payload.digest_hour_local is not None:
            pref.digest_hour_local = payload.digest_hour_local
        if payload.digest_weekday is not None:
            pref.digest_weekday = payload.digest_weekday
        if payload.include_open_advisories is not None:
            pref.include_open_advisories = payload.include_open_advisories
        if payload.include_due_tasks is not None:
            pref.include_due_tasks = payload.include_due_tasks
        if payload.include_low_stock is not None:
            pref.include_low_stock = payload.include_low_stock
        if payload.send_when_empty is not None:
            pref.send_when_empty = payload.send_when_empty

    db.flush()

    record_audit_event(
        db,
        action="notification_preferences.update",
        resource_type="notification_preference",
        actor_user_id=user.id,
        farm_id=farm.id,
        resource_id=str(pref.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "digest_frequency": pref.digest_frequency.value,
            "digest_hour_local": pref.digest_hour_local,
            "digest_weekday": pref.digest_weekday,
        },
    )
    db.commit()
    db.refresh(pref)
    return _to_pref_response(user_id=user.id, farm=farm, pref=pref)


def send_test_digest(
    db: Session,
    *,
    user: User,
    farm: Farm,
    email_adapter: EmailAdapter,
    web_base_url: str,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> TestDigestResponse:
    result = send_farm_digest_for_user(
        db,
        user_id=user.id,
        farm_id=farm.id,
        email_adapter=email_adapter,
        web_base_url=web_base_url,
        delivery_kind="test",
    )
    record_audit_event(
        db,
        action="notification_preferences.test_digest",
        resource_type="farm",
        actor_user_id=user.id,
        farm_id=farm.id,
        resource_id=str(farm.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "sent": result.sent,
            "advisory_count": result.advisory_count,
            "due_task_count": result.due_task_count,
        },
    )
    db.commit()
    return TestDigestResponse(
        sent=result.sent,
        recipient_email=user.email,
        advisory_count=result.advisory_count,
        due_task_count=result.due_task_count,
        low_stock_count=result.low_stock_count,
        message_id=result.message_id,
    )
