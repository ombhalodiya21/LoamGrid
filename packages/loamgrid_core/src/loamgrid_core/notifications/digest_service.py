# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from loamgrid_core.adapters.email import EmailAdapter
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.models.advisories import (
    Advisory,
    AdvisorySeverity,
    AdvisoryStatus,
    DigestDelivery,
    DigestFrequency,
    FieldTask,
    NotificationPreference,
    TaskStatus,
)
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm, FarmMembership, MembershipStatus
from loamgrid_core.models.operations import InputCatalogItem, InventoryLot
from loamgrid_core.models.parcels import Parcel
from loamgrid_core.notifications.digest_email import (
    DigestAdvisorySummary,
    DigestEmailContext,
    DigestLowStockSummary,
    DigestTaskSummary,
    render_farm_digest_email,
)


@dataclass(frozen=True, slots=True)
class DigestSendResult:
    """Outcome from executing a scheduled or test digest send."""

    sent: bool
    advisory_count: int
    due_task_count: int
    low_stock_count: int
    skipped_reason: str | None = None
    message_id: str | None = None


def _safe_zoneinfo(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _format_evidence_citation(adv: Advisory) -> str:
    ev = adv.evidence_json or {}
    parts: list[str] = [f"rule={adv.rule_code}"]
    if "current_stac_item_id" in ev:
        parts.append(f"scene={ev['current_stac_item_id']}")
    if "cumulative_deficit_mm" in ev:
        parts.append(f"deficit={ev['cumulative_deficit_mm']}mm")
    if "earliest_safe_harvest_date" in ev:
        parts.append(f"phi_until={ev['earliest_safe_harvest_date']}")
    if "soil_moisture_pct" in ev:
        parts.append(f"moisture={ev['soil_moisture_pct']}%")
    if "batch_code" in ev:
        parts.append(f"batch={ev['batch_code']}")
    if "go_hours" in ev:
        parts.append(f"go_hours={ev['go_hours']}")
    if "matched_hours" in ev:
        parts.append(f"rh_hours={ev['matched_hours']}")
    return ", ".join(parts)


def send_farm_digest_for_user(
    db: Session,
    *,
    user_id: uuid.UUID,
    farm_id: uuid.UUID,
    email_adapter: EmailAdapter,
    web_base_url: str,
    delivery_kind: Literal["scheduled", "test"] = "scheduled",
    now_utc: datetime | None = None,
) -> DigestSendResult:
    """Gather farm digest context and send an idempotent daylight digest email."""
    resolved_now = _ensure_utc(now_utc or datetime.now(UTC))

    user = db.get(User, user_id)
    if (
        user is None
        or user.archived_at is not None
        or not user.is_active
        or user.email_verified_at is None
    ):
        return DigestSendResult(
            sent=False,
            advisory_count=0,
            due_task_count=0,
            low_stock_count=0,
            skipped_reason="user_ineligible",
        )

    farm = db.get(Farm, farm_id)
    if farm is None or farm.archived_at is not None:
        return DigestSendResult(
            sent=False,
            advisory_count=0,
            due_task_count=0,
            low_stock_count=0,
            skipped_reason="farm_archived",
        )

    membership = db.execute(
        select(FarmMembership).where(
            FarmMembership.farm_id == farm.id,
            FarmMembership.user_id == user.id,
            FarmMembership.status == MembershipStatus.ACTIVE,
        )
    ).scalar_one_or_none()
    if membership is None:
        return DigestSendResult(
            sent=False,
            advisory_count=0,
            due_task_count=0,
            low_stock_count=0,
            skipped_reason="membership_inactive",
        )

    pref_stmt = select(NotificationPreference).where(
        NotificationPreference.user_id == user.id,
        NotificationPreference.farm_id == farm.id,
    )
    if delivery_kind == "scheduled":
        pref_stmt = pref_stmt.with_for_update()
    pref = db.execute(pref_stmt).scalar_one_or_none()

    if delivery_kind == "scheduled" and (
        pref is None or pref.digest_frequency == DigestFrequency.OFF
    ):
        return DigestSendResult(
            sent=False,
            advisory_count=0,
            due_task_count=0,
            low_stock_count=0,
            skipped_reason="digest_off",
        )

    include_advisories = pref.include_open_advisories if pref is not None else True
    include_tasks = pref.include_due_tasks if pref is not None else True
    include_low_stock = pref.include_low_stock if pref is not None else True
    send_when_empty = pref.send_when_empty if pref is not None else False

    farm_tz = _safe_zoneinfo(farm.timezone)
    local_date = resolved_now.astimezone(farm_tz).date()

    # Load parcel lookup map
    parcel_names = dict(
        db.execute(
            select(Parcel.id, Parcel.name).where(
                Parcel.farm_id == farm.id,
                Parcel.archived_at.is_(None),
            )
        ).all()
    )

    advisory_items: list[DigestAdvisorySummary] = []
    if include_advisories:
        sev_rank = {
            AdvisorySeverity.HIGH: 0,
            AdvisorySeverity.MODERATE: 1,
            AdvisorySeverity.INFO: 2,
        }
        adv_rows = list(
            db.execute(
                select(Advisory).where(
                    Advisory.farm_id == farm.id,
                    Advisory.status == AdvisoryStatus.OPEN,
                    or_(
                        Advisory.snoozed_until.is_(None),
                        Advisory.snoozed_until <= resolved_now,
                    ),
                )
            )
            .scalars()
            .all()
        )
        adv_rows.sort(
            key=lambda a: (sev_rank.get(a.severity, 9), -_ensure_utc(a.last_evaluated_at).timestamp())
        )
        for adv in adv_rows[:12]:
            advisory_items.append(
                DigestAdvisorySummary(
                    title=adv.title,
                    severity=adv.severity.value,
                    epistemic_badge=adv.epistemic_badge,
                    parcel_name=parcel_names.get(adv.parcel_id) if adv.parcel_id else None,
                    summary=adv.summary,
                    evidence_citation=_format_evidence_citation(adv),
                )
            )

    task_items: list[DigestTaskSummary] = []
    if include_tasks:
        task_cutoff = local_date + timedelta(days=7)
        task_rows = list(
            db.execute(
                select(FieldTask)
                .where(
                    FieldTask.farm_id == farm.id,
                    FieldTask.archived_at.is_(None),
                    FieldTask.status.in_([TaskStatus.TODO, TaskStatus.IN_PROGRESS]),
                    FieldTask.due_date.is_not(None),
                    FieldTask.due_date <= task_cutoff,
                )
                .order_by(FieldTask.due_date.asc())
                .limit(15)
            )
            .scalars()
            .all()
        )
        for task in task_rows:
            is_overdue = task.due_date is not None and task.due_date < local_date
            task_items.append(
                DigestTaskSummary(
                    title=task.title,
                    priority=task.priority.value,
                    status=task.status.value,
                    due_date=task.due_date,
                    parcel_name=parcel_names.get(task.parcel_id) if task.parcel_id else None,
                    is_overdue=is_overdue,
                )
            )

    low_stock_items: list[DigestLowStockSummary] = []
    if include_low_stock:
        expiry_cutoff = local_date + timedelta(days=14)
        lot_rows = db.execute(
            select(InventoryLot, InputCatalogItem)
            .join(InputCatalogItem, InputCatalogItem.id == InventoryLot.input_item_id)
            .where(
                InventoryLot.farm_id == farm.id,
                InventoryLot.archived_at.is_(None),
                InputCatalogItem.archived_at.is_(None),
                InventoryLot.quantity_remaining > Decimal("0"),
            )
            .order_by(InventoryLot.expires_at.asc().nulls_last())
        ).all()
        for lot, item in lot_rows:
            ratio = (
                lot.quantity_remaining / lot.quantity_initial
                if lot.quantity_initial > Decimal("0")
                else Decimal("1")
            )
            is_low = ratio <= Decimal("0.15")
            is_expiring = lot.expires_at is not None and lot.expires_at <= expiry_cutoff
            if is_low or is_expiring:
                low_stock_items.append(
                    DigestLowStockSummary(
                        input_item_name=item.name,
                        batch_code=lot.batch_code,
                        quantity_remaining=str(lot.quantity_remaining.normalize()),
                        quantity_initial=str(lot.quantity_initial.normalize()),
                        unit=item.unit.value,
                        expires_at=lot.expires_at,
                    )
                )

    is_empty = not advisory_items and not task_items and not low_stock_items
    if delivery_kind == "scheduled" and is_empty and not send_when_empty:
        return DigestSendResult(
            sent=False,
            advisory_count=0,
            due_task_count=0,
            low_stock_count=0,
            skipped_reason="empty_digest_skipped",
        )

    if delivery_kind == "scheduled":
        existing_delivery = db.execute(
            select(DigestDelivery).where(
                DigestDelivery.user_id == user.id,
                DigestDelivery.farm_id == farm.id,
                DigestDelivery.digest_local_date == local_date,
                DigestDelivery.delivery_kind == "scheduled",
                DigestDelivery.status == "sent",
            )
        ).scalar_one_or_none()
        if existing_delivery is not None:
            return DigestSendResult(
                sent=False,
                advisory_count=len(advisory_items),
                due_task_count=len(task_items),
                low_stock_count=len(low_stock_items),
                skipped_reason="already_delivered",
            )

    email_msg = render_farm_digest_email(
        DigestEmailContext(
            to_email=user.email,
            display_name=user.display_name,
            farm_name=farm.name,
            farm_timezone=farm.timezone,
            digest_local_date=local_date,
            delivery_kind=delivery_kind,
            web_base_url=web_base_url,
            advisories=advisory_items,
            tasks=task_items,
            low_stock_lots=low_stock_items,
        )
    )
    # Send before recording 'sent' so transient transport failures never block retries.
    msg_id = email_adapter.send(email_msg)

    delivery = DigestDelivery(
        user_id=user.id,
        farm_id=farm.id,
        digest_local_date=local_date,
        delivery_kind=delivery_kind,
        advisory_count=len(advisory_items),
        due_task_count=len(task_items),
        status="sent",
        sent_at=resolved_now,
    )
    try:
        with db.begin_nested():
            db.add(delivery)
            db.flush()
    except IntegrityError:
        return DigestSendResult(
            sent=False,
            advisory_count=len(advisory_items),
            due_task_count=len(task_items),
            low_stock_count=len(low_stock_items),
            skipped_reason="already_delivered",
        )

    if delivery_kind == "scheduled" and pref is not None:
        pref.last_digest_sent_at = resolved_now

    db.flush()
    return DigestSendResult(
        sent=True,
        advisory_count=len(advisory_items),
        due_task_count=len(task_items),
        low_stock_count=len(low_stock_items),
        message_id=msg_id,
    )


def enqueue_due_scheduled_digests(
    db: Session,
    *,
    dispatcher: JobDispatcher | None = None,
    now_utc: datetime | None = None,
    max_enqueued: int = 25,
) -> int:
    """Enqueue notifications.send_digest jobs for opt-in preferences due at or past local hour."""
    resolved_now = _ensure_utc(now_utc or datetime.now(UTC))
    job_dispatcher = dispatcher or JobDispatcher()
    if max_enqueued <= 0:
        return 0

    rows = db.execute(
        select(NotificationPreference, Farm, User)
        .join(Farm, Farm.id == NotificationPreference.farm_id)
        .join(User, User.id == NotificationPreference.user_id)
        .join(
            FarmMembership,
            (FarmMembership.farm_id == Farm.id) & (FarmMembership.user_id == User.id),
        )
        .where(
            NotificationPreference.digest_frequency != DigestFrequency.OFF,
            Farm.archived_at.is_(None),
            User.archived_at.is_(None),
            User.is_active.is_(True),
            User.email_verified_at.is_not(None),
            FarmMembership.status == MembershipStatus.ACTIVE,
        )
        .order_by(NotificationPreference.created_at.asc(), NotificationPreference.id.asc())
    ).all()

    enqueued = 0
    for pref, farm, user in rows:
        if enqueued >= max_enqueued:
            break

        farm_local_dt = resolved_now.astimezone(_safe_zoneinfo(farm.timezone))
        if farm_local_dt.hour < pref.digest_hour_local:
            continue
        if (
            pref.digest_frequency == DigestFrequency.WEEKLY
            and farm_local_dt.weekday() != pref.digest_weekday
        ):
            continue

        local_date = farm_local_dt.date()
        already_sent = db.execute(
            select(DigestDelivery.id).where(
                DigestDelivery.user_id == user.id,
                DigestDelivery.farm_id == farm.id,
                DigestDelivery.digest_local_date == local_date,
                DigestDelivery.delivery_kind == "scheduled",
                DigestDelivery.status == "sent",
            )
        ).scalar_one_or_none()
        if already_sent is not None:
            continue

        dedupe_key = f"digest:{user.id}:{farm.id}:{local_date.isoformat()}"
        _job, existed = job_dispatcher.enqueue_unique(
            db,
            job_type="notifications.send_digest",
            dedupe_key=dedupe_key,
            payload={
                "user_id": str(user.id),
                "farm_id": str(farm.id),
                "delivery_kind": "scheduled",
            },
            farm_id=farm.id,
            resource_type="notification_preference",
            resource_id=pref.id,
            provider="email",
            stage_label="queued",
        )
        if not existed:
            enqueued += 1

    if enqueued > 0:
        db.flush()
    return enqueued
