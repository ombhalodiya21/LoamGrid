# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from loamgrid_core.analytics.rollups import recompute_season_rollups
from loamgrid_core.models.infra import Job
from loamgrid_worker.handlers.registry import RefreshSeasonRollupsPayload

if TYPE_CHECKING:
    from loamgrid_worker.runner import WorkerContext


def handle_analytics_refresh_season_rollups(
    job: Job,
    context: WorkerContext,
) -> dict[str, Any]:
    """Recompute materialized season_rollups for a farm (and optional parcel)."""
    payload = RefreshSeasonRollupsPayload.model_validate(job.payload or {})
    if context.session_factory is None:
        raise RuntimeError(
            "WorkerContext.session_factory is required for analytics.refresh_season_rollups."
        )

    context.update_progress(
        job.id,
        progress_pct=20,
        stage_label="recomputing_season_rollups",
    )

    with context.session_factory() as session:
        result = recompute_season_rollups(
            session,
            payload.farm_id,
            parcel_id=payload.parcel_id,
            stale_only=payload.stale_only,
        )
        session.commit()

    return {
        "farm_id": str(result.farm_id),
        "parcel_id": str(payload.parcel_id) if payload.parcel_id else None,
        "stale_only": payload.stale_only,
        "seasons_computed": result.seasons_computed,
        "stale_cleared": result.stale_cleared,
        "orphans_deleted": result.orphans_deleted,
        "computed_at": result.computed_at.isoformat(),
    }
