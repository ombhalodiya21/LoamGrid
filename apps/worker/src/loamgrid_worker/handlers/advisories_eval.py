# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from loamgrid_core.advisories.evaluator import evaluate_and_persist_farm_advisories
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.infra import Job
from loamgrid_worker.handlers.registry import EvaluateFarmAdvisoriesPayload

if TYPE_CHECKING:
    from loamgrid_worker.runner import WorkerContext


def handle_advisories_evaluate_farm(job: Job, context: WorkerContext) -> dict[str, Any]:
    """Evaluate all deterministic advisory rules for a farm (or parcel) and persist updates."""
    from loamgrid_worker.runner import PermanentJobError

    if context.session_factory is None:
        raise RuntimeError("WorkerContext.session_factory is required.")

    payload = EvaluateFarmAdvisoriesPayload.model_validate(job.payload)

    with context.session_factory() as session:
        farm = session.get(Farm, payload.farm_id)
        if farm is None or farm.archived_at is not None:
            raise PermanentJobError(
                error_code="resource_archived",
                message=f"Farm {payload.farm_id} not found or archived.",
            )

        summary = evaluate_and_persist_farm_advisories(
            session,
            farm_id=payload.farm_id,
            parcel_id=payload.parcel_id,
        )
        session.commit()

    return {
        "farm_id": str(payload.farm_id),
        "parcel_id": str(payload.parcel_id) if payload.parcel_id else None,
        "created": summary.created,
        "updated": summary.updated,
        "resolved": summary.resolved,
        "open_total": summary.open_total,
    }
