# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from loamgrid_core.models.operations import ApplicationLog, OperationType

_MM_Q = Decimal("0.01")


def load_parcel_daily_irrigation_mm(
    db: Session,
    parcel_id: uuid.UUID,
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict[date, float]:
    """Load non-archived logged parcel irrigation depths (mm) summed by farm local date."""
    conditions = [
        ApplicationLog.parcel_id == parcel_id,
        ApplicationLog.operation_type == OperationType.IRRIGATION,
        ApplicationLog.irrigation_mm.is_not(None),
        ApplicationLog.archived_at.is_(None),
    ]
    if start_date is not None:
        conditions.append(ApplicationLog.applied_local_date >= start_date)
    if end_date is not None:
        conditions.append(ApplicationLog.applied_local_date <= end_date)

    rows = db.execute(
        select(
            ApplicationLog.applied_local_date,
            func.sum(ApplicationLog.irrigation_mm),
        )
        .where(*conditions)
        .group_by(ApplicationLog.applied_local_date)
        .order_by(ApplicationLog.applied_local_date.asc())
    ).all()

    totals: dict[date, float] = {}
    for local_d, total_mm in rows:
        if total_mm is None:
            continue
        quantized = Decimal(str(total_mm)).quantize(_MM_Q, rounding=ROUND_HALF_UP)
        totals[local_d] = float(quantized)
    return totals
