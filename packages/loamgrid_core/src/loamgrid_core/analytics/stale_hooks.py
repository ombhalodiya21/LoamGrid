# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid

from sqlalchemy import update
from sqlalchemy.orm import Session

from loamgrid_core.models.analytics import SeasonRollup


def mark_season_rollup_stale(
    db: Session,
    parcel_id: uuid.UUID,
    season_id: uuid.UUID | None = None,
) -> int:
    """Mark matching materialized season_rollups stale in a single SQL UPDATE."""
    stmt = (
        update(SeasonRollup)
        .where(
            SeasonRollup.parcel_id == parcel_id,
            SeasonRollup.is_stale.is_(False),
        )
        .values(is_stale=True)
    )
    if season_id is not None:
        stmt = stmt.where(SeasonRollup.season_id == season_id)

    res = db.execute(stmt)
    return int(getattr(res, "rowcount", 0) or 0)
