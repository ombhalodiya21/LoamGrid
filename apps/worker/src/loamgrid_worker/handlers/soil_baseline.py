# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import httpx
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from loamgrid_core.models.infra import Job
from loamgrid_core.models.parcels import Parcel
from loamgrid_core.models.soil import (
    SoilDepthInterval,
    SoilEstimate,
    SoilEstimateStatus,
    SoilPropertyCode,
)
from loamgrid_worker.handlers.enrichment_stubs import _extract_lon_lat
from loamgrid_worker.providers.soilgrids import SoilGridsFetchBundle, SoilGridsProvider

if TYPE_CHECKING:
    from loamgrid_worker.runner import WorkerContext


def _upsert_soil_estimates(
    session: Session,
    *,
    parcel_id: uuid.UUID,
    farm_id: uuid.UUID,
    bundle: SoilGridsFetchBundle,
) -> tuple[int, int]:
    if not bundle.estimates:
        return 0, 0

    dialect_name = session.bind.dialect.name if session.bind is not None else "postgresql"
    now_utc = datetime.now(UTC)

    available_count = 0
    masked_count = 0
    values: list[dict[str, Any]] = []

    for est in bundle.estimates:
        status_enum = (
            SoilEstimateStatus.AVAILABLE
            if est.status == "available"
            else SoilEstimateStatus.UNAVAILABLE_MASKED
        )
        if status_enum == SoilEstimateStatus.AVAILABLE:
            available_count += 1
        else:
            masked_count += 1

        values.append(
            {
                "id": uuid.uuid4(),
                "parcel_id": parcel_id,
                "farm_id": farm_id,
                "provider": "soilgrids",
                "provider_version": "v2.0",
                "spatial_cell_key": bundle.spatial_cell_key,
                "query_lon": bundle.query_lon,
                "query_lat": bundle.query_lat,
                "spatial_resolution_m": 250,
                "property_code": SoilPropertyCode(est.property_code),
                "depth_label": SoilDepthInterval(est.depth_label),
                "depth_top_cm": est.depth_top_cm,
                "depth_bottom_cm": est.depth_bottom_cm,
                "mean_value": est.mean_value,
                "q05_value": est.q05_value,
                "q50_value": est.q50_value,
                "q95_value": est.q95_value,
                "uncertainty_value": est.uncertainty_value,
                "unit": est.unit,
                "mapped_unit": est.mapped_unit,
                "conversion_factor": est.conversion_factor,
                "status": status_enum,
                "source_identifier": bundle.source_identifier,
                "retrieved_at": bundle.retrieved_at,
                "is_stale_cache": bundle.is_stale_cache,
                "created_at": now_utc,
                "updated_at": now_utc,
            }
        )

    insert_fn = sqlite_insert if dialect_name == "sqlite" else pg_insert
    stmt = insert_fn(SoilEstimate).values(values)
    upsert_stmt = stmt.on_conflict_do_update(
        index_elements=["parcel_id", "provider", "property_code", "depth_label"],
        set_={
            "provider_version": stmt.excluded.provider_version,
            "spatial_cell_key": stmt.excluded.spatial_cell_key,
            "query_lon": stmt.excluded.query_lon,
            "query_lat": stmt.excluded.query_lat,
            "spatial_resolution_m": stmt.excluded.spatial_resolution_m,
            "depth_top_cm": stmt.excluded.depth_top_cm,
            "depth_bottom_cm": stmt.excluded.depth_bottom_cm,
            "mean_value": stmt.excluded.mean_value,
            "q05_value": stmt.excluded.q05_value,
            "q50_value": stmt.excluded.q50_value,
            "q95_value": stmt.excluded.q95_value,
            "uncertainty_value": stmt.excluded.uncertainty_value,
            "unit": stmt.excluded.unit,
            "mapped_unit": stmt.excluded.mapped_unit,
            "conversion_factor": stmt.excluded.conversion_factor,
            "status": stmt.excluded.status,
            "source_identifier": stmt.excluded.source_identifier,
            "retrieved_at": stmt.excluded.retrieved_at,
            "is_stale_cache": stmt.excluded.is_stale_cache,
            "updated_at": now_utc,
        },
    )
    session.execute(upsert_stmt)
    return available_count, masked_count


def handle_enrichment_soil_baseline(
    job: Job,
    ctx: WorkerContext,
    *,
    soilgrids_transport: httpx.BaseTransport | None = None,
    now_fn: Any | None = None,
) -> dict[str, Any]:
    """Fetch ISRIC SoilGrids v2.0 250 m baseline and atomically upsert 48 property-depth rows."""
    from loamgrid_worker.runner import PermanentJobError

    if ctx.session_factory is None:
        raise RuntimeError("WorkerContext.session_factory is required for soil baseline sync.")

    raw_parcel_id = job.resource_id or job.payload.get("parcel_id")
    if raw_parcel_id is None:
        raise PermanentJobError(
            error_code="invalid_job_payload",
            message="Soil baseline payload is missing parcel_id.",
        )

    parcel_uuid = (
        raw_parcel_id if isinstance(raw_parcel_id, uuid.UUID) else uuid.UUID(str(raw_parcel_id))
    )
    force_refresh = bool(job.payload.get("force_refresh", False))

    ctx.update_progress(job.id, progress_pct=15, stage_label="loading_parcel")

    with ctx.session_factory() as session:
        parcel = session.get(Parcel, parcel_uuid)
        if parcel is None or parcel.archived_at is not None:
            raise PermanentJobError(
                error_code="resource_archived",
                message=f"Parcel {parcel_uuid} is archived or no longer exists.",
            )
        farm_id = parcel.farm_id
        lon, lat = _extract_lon_lat(parcel.centroid)

    ctx.update_progress(job.id, progress_pct=40, stage_label="fetching_soilgrids")

    with SoilGridsProvider(transport=soilgrids_transport, now_fn=now_fn) as provider:
        bundle = provider.fetch_parcel_baseline(
            ctx.session_factory,
            lat=lat,
            lon=lon,
            force_refresh=force_refresh,
        )

    ctx.update_progress(job.id, progress_pct=75, stage_label="persisting_soil_estimates")

    with ctx.session_factory() as session:
        available_rows, masked_rows = _upsert_soil_estimates(
            session,
            parcel_id=parcel_uuid,
            farm_id=farm_id,
            bundle=bundle,
        )
        session.commit()

    return {
        "pipeline_phase": "phase_09_soil_baseline",
        "provider": "soilgrids",
        "spatial_cell_key": bundle.spatial_cell_key,
        "available_rows": available_rows,
        "unavailable_masked_rows": masked_rows,
        "from_cache": bundle.from_cache,
        "is_stale_cache": bundle.is_stale_cache,
        "retrieved_at_utc": bundle.retrieved_at.isoformat().replace("+00:00", "Z"),
    }
