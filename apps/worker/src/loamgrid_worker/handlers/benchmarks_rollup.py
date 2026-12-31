# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from loamgrid_core.benchmarks.aggregator import recompute_cooperative_benchmarks
from loamgrid_core.models.infra import Job
from loamgrid_worker.handlers.registry import RecomputeBenchmarksPayload

if TYPE_CHECKING:
    from loamgrid_worker.runner import WorkerContext


def handle_benchmarks_recompute_cohorts(
    job: Job,
    context: WorkerContext,
) -> dict[str, Any]:
    """Recompute k >= 5 cooperative benchmark cohorts from opted-in farm data."""
    payload = RecomputeBenchmarksPayload.model_validate(job.payload or {})
    if context.session_factory is None:
        raise RuntimeError("WorkerContext.session_factory is required for benchmarks.recompute_cohorts.")

    context.update_progress(
        job.id,
        progress_pct=20,
        stage_label="aggregating_cohorts",
    )

    with context.session_factory() as session:
        result = recompute_cooperative_benchmarks(
            session,
            scope_country_codes=[payload.country_code] if payload.country_code else None,
            scope_crop_slugs=[payload.crop_slug] if payload.crop_slug else None,
            scope_season_years=[payload.season_year] if payload.season_year else None,
        )
        session.commit()

    return {
        "cohorts_published": result.cohorts_published,
        "cohorts_suppressed_under_k5": result.cohorts_suppressed_under_k5,
        "cohorts_pruned": result.cohorts_pruned,
        "opted_in_farms_evaluated": result.opted_in_farms_evaluated,
        "computed_at": result.computed_at.isoformat(),
    }
