# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from geoalchemy2 import WKTElement
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.farms import FarmLocationPoint
from loamgrid_api.schemas.jobs import EnrichmentSummaryItem, JobBrief
from loamgrid_api.schemas.parcels import (
    ArchiveParcelResponse,
    CreateParcelRequest,
    GeoJsonPolygon,
    GeometryProvenance,
    ImportFeatureError,
    ImportParcelsRequest,
    ImportParcelsResponse,
    ParcelDetailResponse,
    ParcelLabelPoint,
    ParcelListResponse,
    ParcelSummary,
    SeasonBrief,
    SeasonSummary,
    UpdateParcelRequest,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_api.services.farm_service import parse_point_element
from loamgrid_api.services.geometry_service import (
    ValidatedPolygonMetrics,
    compute_parcel_spatial_anchors,
    decode_geometry_element,
    validate_and_measure_polygon,
)
from loamgrid_api.services.job_service import enqueue_parcel_enrichment_jobs
from loamgrid_api.services.quota_service import QuotaService
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.analytics.stale_hooks import (
    delete_orphaned_season_rollups,
    mark_season_rollup_stale,
)
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.infra import Job
from loamgrid_core.models.parcels import (
    CropPreset,
    Parcel,
    ParcelStatus,
    Season,
    SeasonStatus,
)

_AUTO_CODE_RE = re.compile(r"^P-(\d+)$")
MAX_IMPORT_BATCH_FEATURES = 25


def _next_parcel_codes(db: Session, farm_id: uuid.UUID, count: int = 1) -> list[str]:
    """Allocate monotonic P-NNN codes under the parent farm FOR UPDATE lock (including archived rows)."""
    db.execute(
        select(Farm.id).where(Farm.id == farm_id).with_for_update()
    ).scalar_one_or_none()
    existing_codes = list(
        db.execute(
            select(Parcel.parcel_code).where(Parcel.farm_id == farm_id)
        ).scalars().all()
    )
    existing_set = set(existing_codes)
    max_num = 0
    for code in existing_codes:
        m = _AUTO_CODE_RE.match(code)
        if m:
            max_num = max(max_num, int(m.group(1)))

    generated: list[str] = []
    candidate_num = max_num + 1
    while len(generated) < count:
        candidate = f"P-{candidate_num:03d}"
        if candidate not in existing_set:
            existing_set.add(candidate)
            generated.append(candidate)
        candidate_num += 1
    return generated


def _ensure_unique_parcel_code(
    db: Session,
    farm_id: uuid.UUID,
    parcel_code: str,
    *,
    exclude_parcel_id: uuid.UUID | None = None,
) -> None:
    stmt = select(Parcel.id).where(
        Parcel.farm_id == farm_id,
        Parcel.parcel_code == parcel_code,
    )
    if exclude_parcel_id is not None:
        stmt = stmt.where(Parcel.id != exclude_parcel_id)
    existing = db.execute(stmt).scalar_one_or_none()
    if existing is not None:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message=f"Parcel code {parcel_code!r} is already used in this farm.",
            details={"parcel_code": parcel_code},
        )


def _season_to_brief(season: Season, color_key: str | None) -> SeasonBrief:
    return SeasonBrief(
        id=season.id,
        season_year=season.season_year,
        crop_name=season.crop_name,
        variety=season.variety,
        crop_preset_id=season.crop_preset_id,
        color_key=color_key,
        sowing_date=season.sowing_date,
        expected_harvest_date=season.expected_harvest_date,
        irrigation_method=season.irrigation_method,
        status=season.status,
    )


def _season_to_summary(
    season: Season,
    preset: CropPreset | None,
) -> SeasonSummary:
    return SeasonSummary(
        id=season.id,
        parcel_id=season.parcel_id,
        farm_id=season.farm_id,
        season_year=season.season_year,
        crop_name=season.crop_name,
        variety=season.variety,
        crop_preset_id=season.crop_preset_id,
        crop_preset_slug=preset.slug if preset else None,
        color_key=preset.color_key if preset else None,
        sowing_date=season.sowing_date,
        expected_harvest_date=season.expected_harvest_date,
        irrigation_method=season.irrigation_method,
        status=season.status,
        notes=season.notes,
        created_at=season.created_at,
        updated_at=season.updated_at,
    )


def _pick_active_and_previous_seasons(
    seasons_with_presets: list[tuple[Season, CropPreset | None]],
    *,
    target_year: int,
) -> tuple[SeasonBrief | None, SeasonBrief | None]:
    current_candidates = [
        (s, p) for s, p in seasons_with_presets if s.season_year == target_year
    ]
    current_candidates.sort(
        key=lambda pair: (
            1 if pair[0].status == SeasonStatus.ACTIVE else 0,
            pair[0].created_at,
        ),
        reverse=True,
    )
    active_brief = (
        _season_to_brief(
            current_candidates[0][0],
            current_candidates[0][1].color_key if current_candidates[0][1] else None,
        )
        if current_candidates
        else None
    )

    prior_candidates = [
        (s, p) for s, p in seasons_with_presets if s.season_year < target_year
    ]
    prior_candidates.sort(
        key=lambda pair: (pair[0].season_year, pair[0].created_at),
        reverse=True,
    )
    prev_brief = (
        _season_to_brief(
            prior_candidates[0][0],
            prior_candidates[0][1].color_key if prior_candidates[0][1] else None,
        )
        if prior_candidates
        else None
    )
    return active_brief, prev_brief


def _build_parcel_summary(
    parcel: Parcel,
    *,
    seasons_with_presets: list[tuple[Season, CropPreset | None]],
    season_year: int,
    raw_geojson: dict[str, Any] | None = None,
    spatial_anchor: tuple[list[float], tuple[float, float]] | None = None,
    db: Session | None = None,
    enrichment_jobs: list[JobBrief] | None = None,
    enrichment_summary: list[EnrichmentSummaryItem] | None = None,
) -> ParcelSummary:
    decoded = raw_geojson if raw_geojson is not None else decode_geometry_element(parcel.boundary)
    boundary = GeoJsonPolygon.model_validate(decoded)
    centroid_pt = parse_point_element(parcel.centroid)
    if centroid_pt is None:
        centroid_pt = FarmLocationPoint(lon=0.0, lat=0.0)

    if spatial_anchor is None and db is not None:
        spatial_anchor = compute_parcel_spatial_anchors(
            db,
            parcel_ids=[parcel.id],
            boundaries_by_id={parcel.id: decoded},
        ).get(parcel.id)

    if spatial_anchor is not None:
        bbox, (label_lon, label_lat) = spatial_anchor
    else:
        outer = decoded.get("coordinates", [[]])[0]
        xs = [float(pt[0]) for pt in outer] if outer else [centroid_pt.lon]
        ys = [float(pt[1]) for pt in outer] if outer else [centroid_pt.lat]
        bbox = [min(xs), min(ys), max(xs), max(ys)]
        label_lon, label_lat = centroid_pt.lon, centroid_pt.lat

    active_brief, prev_brief = _pick_active_and_previous_seasons(
        seasons_with_presets,
        target_year=season_year,
    )

    return ParcelSummary(
        id=parcel.id,
        farm_id=parcel.farm_id,
        parcel_code=parcel.parcel_code,
        name=parcel.name,
        boundary=boundary,
        area_ha=float(parcel.area_ha),
        perimeter_m=float(parcel.perimeter_m),
        perimeter_crs_epsg=int(parcel.perimeter_crs_epsg),
        centroid=centroid_pt,
        bbox=bbox,
        label_point=ParcelLabelPoint(longitude=label_lon, latitude=label_lat),
        status=parcel.status,
        notes=parcel.notes,
        active_season=active_brief,
        previous_season=prev_brief,
        enrichment_jobs=enrichment_jobs or [],
        enrichment_summary=enrichment_summary or [],
        created_at=parcel.created_at,
        updated_at=parcel.updated_at,
    )


def _fetch_seasons_for_parcels(
    db: Session,
    parcel_ids: list[uuid.UUID],
) -> dict[uuid.UUID, list[tuple[Season, CropPreset | None]]]:
    if not parcel_ids:
        return {}
    rows = db.execute(
        select(Season, CropPreset)
        .outerjoin(CropPreset, CropPreset.id == Season.crop_preset_id)
        .where(
            Season.parcel_id.in_(parcel_ids),
            Season.archived_at.is_(None),
        )
        .order_by(Season.season_year.desc(), Season.created_at.desc())
    ).all()

    grouped: dict[uuid.UUID, list[tuple[Season, CropPreset | None]]] = {
        pid: [] for pid in parcel_ids
    }
    for season, preset in rows:
        grouped.setdefault(season.parcel_id, []).append((season, preset))
    return grouped


def _resolve_crop_preset(db: Session, crop_preset_id: uuid.UUID | None) -> CropPreset | None:
    if crop_preset_id is None:
        return None
    preset = db.get(CropPreset, crop_preset_id)
    if preset is None:
        raise AppError(
            status_code=404,
            code="not_found",
            message="Crop preset not found.",
            details={"crop_preset_id": str(crop_preset_id)},
        )
    return preset


def list_farm_parcels(
    db: Session,
    *,
    farm: Farm,
    limit: int,
    offset: int,
    season_year: int | None = None,
) -> ParcelListResponse:
    """List paginated active parcels for a farm with active and previous season crops."""
    resolved_year = season_year if season_year is not None else datetime.now(UTC).year
    base_filter = (
        Parcel.farm_id == farm.id,
        Parcel.archived_at.is_(None),
    )

    total = int(
        db.execute(select(func.count(Parcel.id)).where(*base_filter)).scalar_one() or 0
    )

    parcels = list(
        db.execute(
            select(Parcel)
            .where(*base_filter)
            .order_by(Parcel.created_at.desc(), Parcel.id.asc())
            .limit(limit)
            .offset(offset)
        ).scalars().all()
    )

    seasons_by_parcel = _fetch_seasons_for_parcels(db, [p.id for p in parcels])
    decoded_by_id = {p.id: decode_geometry_element(p.boundary) for p in parcels}
    anchors_by_id = compute_parcel_spatial_anchors(
        db,
        parcel_ids=[p.id for p in parcels],
        boundaries_by_id=decoded_by_id,
    )
    items = [
        _build_parcel_summary(
            parcel,
            seasons_with_presets=seasons_by_parcel.get(parcel.id, []),
            season_year=resolved_year,
            raw_geojson=decoded_by_id[parcel.id],
            spatial_anchor=anchors_by_id.get(parcel.id),
        )
        for parcel in parcels
    ]
    return ParcelListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        season_year=resolved_year,
    )


def create_parcel(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    payload: CreateParcelRequest,
    request_id: str,
    ip_address: str,
    dispatcher: JobDispatcher | None = None,
) -> ParcelSummary:
    """Validate polygon via PostGIS, enforce row-locked quota, and persist immediately."""
    metrics = validate_and_measure_polygon(db, payload.boundary)
    QuotaService.assert_parcel_quota(db, farm.id, metrics.area_ha)

    if payload.parcel_code is not None:
        _ensure_unique_parcel_code(db, farm.id, payload.parcel_code)
        parcel_code = payload.parcel_code
    else:
        parcel_code = _next_parcel_codes(db, farm.id, 1)[0]

    preset: CropPreset | None = None
    if payload.initial_season is not None:
        preset = _resolve_crop_preset(db, payload.initial_season.crop_preset_id)

    parcel = Parcel(
        farm_id=farm.id,
        parcel_code=parcel_code,
        name=payload.name,
        boundary=WKTElement(metrics.wkt, srid=4326),
        area_ha=metrics.area_ha,
        perimeter_m=metrics.perimeter_m,
        perimeter_crs_epsg=metrics.perimeter_crs_epsg,
        centroid=WKTElement(metrics.centroid_wkt, srid=4326),
        status=payload.status,
        notes=payload.notes,
        created_by_user_id=actor.id,
    )
    db.add(parcel)
    db.flush()

    created_seasons: list[tuple[Season, CropPreset | None]] = []
    season_year = datetime.now(UTC).year
    if payload.initial_season is not None:
        init_s = payload.initial_season
        season_year = init_s.season_year
        season = Season(
            parcel_id=parcel.id,
            farm_id=farm.id,
            season_year=init_s.season_year,
            crop_name=init_s.crop_name,
            variety=init_s.variety,
            crop_preset_id=init_s.crop_preset_id,
            sowing_date=init_s.sowing_date,
            expected_harvest_date=init_s.expected_harvest_date,
            irrigation_method=init_s.irrigation_method,
            status=init_s.status,
            notes=init_s.notes,
        )
        db.add(season)
        db.flush()
        created_seasons.append((season, preset))

    enrichment_briefs, enrichment_summary, new_jobs = enqueue_parcel_enrichment_jobs(
        db,
        farm_id=farm.id,
        parcel_id=parcel.id,
        triggered_by_user_id=actor.id,
        trigger_reason="parcel_create",
        dispatcher=dispatcher,
        raise_on_stac_quota=False,
    )

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="parcel.create",
        resource_type="parcel",
        resource_id=str(parcel.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "parcel_code": parcel.parcel_code,
            "area_ha": metrics.area_ha,
            "perimeter_m": metrics.perimeter_m,
            "perimeter_crs_epsg": metrics.perimeter_crs_epsg,
        },
    )
    db.commit()
    (dispatcher or JobDispatcher()).dispatch_pending(new_jobs)
    db.refresh(parcel)
    for season, _ in created_seasons:
        db.refresh(season)

    return _build_parcel_summary(
        parcel,
        seasons_with_presets=created_seasons,
        season_year=season_year,
        raw_geojson=metrics.geojson,
        spatial_anchor=(metrics.bbox, (metrics.label_point_lon, metrics.label_point_lat)),
        enrichment_jobs=enrichment_briefs,
        enrichment_summary=enrichment_summary,
    )


def get_parcel_detail(
    db: Session,
    *,
    parcel: Parcel,
    season_year: int | None = None,
) -> ParcelDetailResponse:
    """Return full parcel detail with multi-year season history and geodesy provenance."""
    resolved_year = season_year if season_year is not None else datetime.now(UTC).year
    seasons_with_presets = _fetch_seasons_for_parcels(db, [parcel.id]).get(parcel.id, [])
    summary = _build_parcel_summary(
        parcel,
        seasons_with_presets=seasons_with_presets,
        season_year=resolved_year,
        db=db,
    )
    seasons = [_season_to_summary(s, p) for s, p in seasons_with_presets]
    return ParcelDetailResponse(
        parcel=summary,
        seasons=seasons,
        geometry_provenance=GeometryProvenance(
            area_method="PostGIS GEOGRAPHY geodesic",
            perimeter_crs=f"EPSG:{parcel.perimeter_crs_epsg}",
            centroid_srid=4326,
        ),
    )


def update_parcel(
    db: Session,
    *,
    parcel: Parcel,
    farm: Farm,
    actor: User,
    payload: UpdateParcelRequest,
    request_id: str,
    ip_address: str,
    dispatcher: JobDispatcher | None = None,
) -> ParcelSummary:
    """Update parcel metadata or boundary with live quota and PostGIS re-validation."""
    locked = (
        db.execute(
            select(Parcel)
            .where(Parcel.id == parcel.id, Parcel.archived_at.is_(None))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        .scalar_one_or_none()
    )
    if locked is None:
        raise AppError(status_code=404, code="not_found", message="Parcel not found.")

    updated_fields: list[str] = []

    if payload.boundary is not None:
        metrics = validate_and_measure_polygon(db, payload.boundary)
        QuotaService.assert_parcel_quota(
            db,
            farm.id,
            metrics.area_ha,
            replacing_area_ha=float(locked.area_ha),
        )
        locked.boundary = WKTElement(metrics.wkt, srid=4326)  # type: ignore[assignment]
        locked.area_ha = metrics.area_ha
        locked.perimeter_m = metrics.perimeter_m
        locked.perimeter_crs_epsg = metrics.perimeter_crs_epsg
        locked.centroid = WKTElement(metrics.centroid_wkt, srid=4326)  # type: ignore[assignment]
        updated_fields.append("boundary")

    if payload.name is not None and payload.name != locked.name:
        locked.name = payload.name
        updated_fields.append("name")

    if payload.parcel_code is not None and payload.parcel_code != locked.parcel_code:
        _ensure_unique_parcel_code(
            db,
            farm.id,
            payload.parcel_code,
            exclude_parcel_id=locked.id,
        )
        locked.parcel_code = payload.parcel_code
        updated_fields.append("parcel_code")

    if payload.status is not None and payload.status != locked.status:
        locked.status = payload.status
        if payload.status == ParcelStatus.ARCHIVED and locked.archived_at is None:
            locked.archived_at = datetime.now(UTC)
        updated_fields.append("status")

    if "notes" in payload.model_fields_set and payload.notes != locked.notes:
        locked.notes = payload.notes
        updated_fields.append("notes")

    enrichment_briefs: list[JobBrief] = []
    enrichment_summary: list[EnrichmentSummaryItem] = []
    new_jobs: list[Job] = []
    if "boundary" in updated_fields:
        enrichment_briefs, enrichment_summary, new_jobs = enqueue_parcel_enrichment_jobs(
            db,
            farm_id=farm.id,
            parcel_id=locked.id,
            triggered_by_user_id=actor.id,
            trigger_reason="boundary_update",
            force_refresh=True,
            dispatcher=dispatcher,
            raise_on_stac_quota=False,
        )

    if updated_fields:
        if locked.status == ParcelStatus.ARCHIVED or locked.archived_at is not None:
            delete_orphaned_season_rollups(db, locked.id)
        elif "boundary" in updated_fields:
            mark_season_rollup_stale(db, locked.id)
        record_audit_event(
            db,
            actor_user_id=actor.id,
            farm_id=farm.id,
            action="parcel.update",
            resource_type="parcel",
            resource_id=str(locked.id),
            request_id=request_id,
            ip_address=ip_address,
            detail={"updated_fields": updated_fields},
        )
        db.commit()
        (dispatcher or JobDispatcher()).dispatch_pending(new_jobs)
        db.refresh(locked)

    seasons_with_presets = _fetch_seasons_for_parcels(db, [locked.id]).get(locked.id, [])
    return _build_parcel_summary(
        locked,
        seasons_with_presets=seasons_with_presets,
        season_year=datetime.now(UTC).year,
        db=db,
        enrichment_jobs=enrichment_briefs,
        enrichment_summary=enrichment_summary,
    )


def archive_parcel(
    db: Session,
    *,
    parcel: Parcel,
    farm: Farm,
    actor: User,
    request_id: str,
    ip_address: str,
) -> ArchiveParcelResponse:
    """Soft-archive a parcel without destroying historical rotation records."""
    locked = (
        db.execute(
            select(Parcel)
            .where(Parcel.id == parcel.id, Parcel.archived_at.is_(None))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        .scalar_one_or_none()
    )
    if locked is None:
        raise AppError(status_code=404, code="not_found", message="Parcel not found.")

    now = datetime.now(UTC)
    locked.archived_at = now
    locked.status = ParcelStatus.ARCHIVED
    delete_orphaned_season_rollups(db, locked.id)

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="parcel.archive",
        resource_type="parcel",
        resource_id=str(locked.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"parcel_code": locked.parcel_code},
    )
    db.commit()
    return ArchiveParcelResponse(id=locked.id, farm_id=farm.id, archived_at=now)


def _extract_feature_list(geojson: dict[str, Any]) -> list[dict[str, Any]]:
    gj_type = geojson.get("type")
    if gj_type == "Feature":
        return [geojson]
    if gj_type == "FeatureCollection":
        features = geojson.get("features")
        if not isinstance(features, list):
            raise AppError(
                status_code=400,
                code="invalid_geometry",
                message="GeoJSON FeatureCollection must contain a 'features' list.",
            )
        if len(features) == 0:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="GeoJSON FeatureCollection contains no features to import.",
            )
        if len(features) > MAX_IMPORT_BATCH_FEATURES:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message=f"GeoJSON import is limited to {MAX_IMPORT_BATCH_FEATURES} features per batch.",
            )
        return features
    raise AppError(
        status_code=400,
        code="invalid_geometry",
        message="GeoJSON root must be a 'Feature' or 'FeatureCollection'.",
    )


def _extract_prop_str(props: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        val = props.get(key)
        if isinstance(val, str):
            cleaned = " ".join(val.split())
            if cleaned:
                return cleaned
    return None


def import_parcels_geojson(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    payload: ImportParcelsRequest,
    request_id: str,
    ip_address: str,
    dispatcher: JobDispatcher | None = None,
) -> ImportParcelsResponse:
    """Validate and import a GeoJSON Feature or FeatureCollection with per-feature reporting."""
    raw_features = _extract_feature_list(payload.geojson)

    candidates: list[
        tuple[int, str, str | None, str | None, ValidatedPolygonMetrics]
    ] = []
    errors: list[ImportFeatureError] = []
    seen_codes: set[str] = set()

    for idx, feat in enumerate(raw_features):
        if not isinstance(feat, dict) or feat.get("type") != "Feature":
            errors.append(
                ImportFeatureError(
                    feature_index=idx,
                    feature_name=None,
                    code="invalid_geometry",
                    message="Each entry in 'features' must be a GeoJSON Feature object.",
                )
            )
            continue

        props_raw = feat.get("properties")
        props: dict[str, Any] = props_raw if isinstance(props_raw, dict) else {}
        name = _extract_prop_str(props, "name", "title", "parcel_name") or f"Imported Parcel {idx + 1}"
        if len(name) > 140:
            name = name[:140]
        raw_code = _extract_prop_str(props, "parcel_code", "code")
        if raw_code is not None and len(raw_code) > 32:
            errors.append(
                ImportFeatureError(
                    feature_index=idx,
                    feature_name=name,
                    code="invalid_input",
                    message="Feature parcel_code exceeds 32 characters.",
                )
            )
            continue
        if raw_code is not None:
            if raw_code in seen_codes:
                errors.append(
                    ImportFeatureError(
                        feature_index=idx,
                        feature_name=name,
                        code="duplicate_or_state_conflict",
                        message=f"Duplicate parcel_code {raw_code!r} in import batch.",
                    )
                )
                continue
            try:
                _ensure_unique_parcel_code(db, farm.id, raw_code)
            except AppError as exc:
                errors.append(
                    ImportFeatureError(
                        feature_index=idx,
                        feature_name=name,
                        code=exc.code,
                        message=exc.message,
                    )
                )
                continue
            seen_codes.add(raw_code)

        notes = _extract_prop_str(props, "notes", "description")
        try:
            metrics = validate_and_measure_polygon(db, feat.get("geometry"))
        except AppError as exc:
            errors.append(
                ImportFeatureError(
                    feature_index=idx,
                    feature_name=name,
                    code=exc.code,
                    message=exc.message,
                )
            )
            continue

        candidates.append((idx, name, raw_code, notes, metrics))

    if payload.all_or_nothing and errors:
        return ImportParcelsResponse(
            created_parcel_ids=[],
            imported_count=0,
            rejected_count=len(raw_features),
            errors=errors,
        )

    if not candidates:
        return ImportParcelsResponse(
            created_parcel_ids=[],
            imported_count=0,
            rejected_count=len(errors),
            errors=errors,
        )

    created_ids: list[uuid.UUID] = []
    all_briefs: list[JobBrief] = []
    all_summary: list[EnrichmentSummaryItem] = []
    all_new_jobs: list[Job] = []
    try:
        QuotaService.assert_parcel_batch_quota(
            db,
            farm.id,
            [cand[4].area_ha for cand in candidates],
        )

        # Re-verify explicit parcel_codes under the parent Farm FOR UPDATE lock before writing.
        for _idx, _name, raw_code, _notes, _metrics in candidates:
            if raw_code is not None:
                _ensure_unique_parcel_code(db, farm.id, raw_code)

        auto_needed = sum(1 for cand in candidates if cand[2] is None)
        auto_codes = iter(_next_parcel_codes(db, farm.id, auto_needed))

        for _idx, name, raw_code, notes, metrics in candidates:
            parcel_code = raw_code if raw_code is not None else next(auto_codes)
            parcel = Parcel(
                farm_id=farm.id,
                parcel_code=parcel_code,
                name=name,
                boundary=WKTElement(metrics.wkt, srid=4326),
                area_ha=metrics.area_ha,
                perimeter_m=metrics.perimeter_m,
                perimeter_crs_epsg=metrics.perimeter_crs_epsg,
                centroid=WKTElement(metrics.centroid_wkt, srid=4326),
                status=ParcelStatus.ACTIVE,
                notes=notes,
                created_by_user_id=actor.id,
            )
            db.add(parcel)
            db.flush()
            created_ids.append(parcel.id)

            briefs, summary, new_jobs = enqueue_parcel_enrichment_jobs(
                db,
                farm_id=farm.id,
                parcel_id=parcel.id,
                triggered_by_user_id=actor.id,
                trigger_reason="geojson_import",
                dispatcher=dispatcher,
                raise_on_stac_quota=False,
            )
            all_briefs.extend(briefs)
            all_summary.extend(summary)
            all_new_jobs.extend(new_jobs)

        record_audit_event(
            db,
            actor_user_id=actor.id,
            farm_id=farm.id,
            action="parcel.import",
            resource_type="parcel",
            resource_id=str(created_ids[0]) if created_ids else None,
            request_id=request_id,
            ip_address=ip_address,
            detail={
                "imported_count": len(created_ids),
                "rejected_count": len(errors),
                "all_or_nothing": payload.all_or_nothing,
            },
        )
        db.commit()
        (dispatcher or JobDispatcher()).dispatch_pending(all_new_jobs)
    except Exception:
        db.rollback()
        raise

    return ImportParcelsResponse(
        created_parcel_ids=created_ids,
        imported_count=len(created_ids),
        rejected_count=len(errors),
        errors=errors,
        enrichment_jobs=all_briefs,
        enrichment_summary=all_summary,
    )
