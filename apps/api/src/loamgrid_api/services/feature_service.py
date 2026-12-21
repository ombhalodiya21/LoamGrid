# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from datetime import UTC, datetime

from geoalchemy2 import WKTElement
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.parcels import (
    ArchiveFarmFeatureResponse,
    CreateFarmFeatureRequest,
    FarmFeatureListResponse,
    FarmFeatureSummary,
    GeoJsonLineString,
    GeoJsonPoint,
    GeoJsonPolygon,
    UpdateFarmFeatureRequest,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_api.services.geometry_service import (
    decode_geometry_element,
    validate_feature_geometry,
)
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.parcels import FarmFeature, FeatureGeometryType


def _parse_feature_geojson(
    feature: FarmFeature,
) -> GeoJsonPoint | GeoJsonLineString | GeoJsonPolygon:
    raw = decode_geometry_element(feature.geometry)
    if feature.geometry_type == FeatureGeometryType.POINT:
        return GeoJsonPoint.model_validate(raw)
    if feature.geometry_type == FeatureGeometryType.LINESTRING:
        return GeoJsonLineString.model_validate(raw)
    return GeoJsonPolygon.model_validate(raw)


def _to_feature_summary(feature: FarmFeature) -> FarmFeatureSummary:
    return FarmFeatureSummary(
        id=feature.id,
        farm_id=feature.farm_id,
        name=feature.name,
        category=feature.category,
        geometry_type=feature.geometry_type,
        geometry=_parse_feature_geojson(feature),
        notes=feature.notes,
        created_at=feature.created_at,
        updated_at=feature.updated_at,
    )


def list_farm_features(
    db: Session,
    *,
    farm: Farm,
    limit: int,
    offset: int,
) -> FarmFeatureListResponse:
    """List paginated active permanent farm features."""
    base_filter = (
        FarmFeature.farm_id == farm.id,
        FarmFeature.archived_at.is_(None),
    )
    total = int(
        db.execute(select(func.count(FarmFeature.id)).where(*base_filter)).scalar_one() or 0
    )
    rows = list(
        db.execute(
            select(FarmFeature)
            .where(*base_filter)
            .order_by(FarmFeature.created_at.desc(), FarmFeature.id.asc())
            .limit(limit)
            .offset(offset)
        ).scalars().all()
    )
    return FarmFeatureListResponse(
        items=[_to_feature_summary(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def create_farm_feature(
    db: Session,
    *,
    farm: Farm,
    actor: User,
    payload: CreateFarmFeatureRequest,
    request_id: str,
    ip_address: str,
) -> FarmFeatureSummary:
    """Validate and create a permanent farm infrastructure feature."""
    validated = validate_feature_geometry(db, payload.geometry)
    feature = FarmFeature(
        farm_id=farm.id,
        name=payload.name,
        category=payload.category,
        geometry_type=FeatureGeometryType(validated.geometry_type),
        geometry=WKTElement(validated.wkt, srid=4326),
        notes=payload.notes,
        created_by_user_id=actor.id,
    )
    db.add(feature)
    db.flush()

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="feature.create",
        resource_type="farm_feature",
        resource_id=str(feature.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "category": feature.category.value,
            "geometry_type": feature.geometry_type.value,
        },
    )
    db.commit()
    db.refresh(feature)
    return _to_feature_summary(feature)


def update_farm_feature(
    db: Session,
    *,
    feature: FarmFeature,
    farm: Farm,
    actor: User,
    payload: UpdateFarmFeatureRequest,
    request_id: str,
    ip_address: str,
) -> FarmFeatureSummary:
    """Update a permanent farm feature's metadata or geometry."""
    locked = (
        db.execute(
            select(FarmFeature)
            .where(FarmFeature.id == feature.id, FarmFeature.archived_at.is_(None))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        .scalar_one_or_none()
    )
    if locked is None:
        raise AppError(status_code=404, code="not_found", message="Farm feature not found.")

    updated_fields: list[str] = []

    if payload.geometry is not None:
        validated = validate_feature_geometry(db, payload.geometry)
        locked.geometry_type = FeatureGeometryType(validated.geometry_type)
        locked.geometry = WKTElement(validated.wkt, srid=4326)  # type: ignore[assignment]
        updated_fields.append("geometry")

    if payload.name is not None and payload.name != locked.name:
        locked.name = payload.name
        updated_fields.append("name")

    if payload.category is not None and payload.category != locked.category:
        locked.category = payload.category
        updated_fields.append("category")

    if "notes" in payload.model_fields_set and payload.notes != locked.notes:
        locked.notes = payload.notes
        updated_fields.append("notes")

    if updated_fields:
        record_audit_event(
            db,
            actor_user_id=actor.id,
            farm_id=farm.id,
            action="feature.update",
            resource_type="farm_feature",
            resource_id=str(locked.id),
            request_id=request_id,
            ip_address=ip_address,
            detail={"updated_fields": updated_fields},
        )
        db.commit()
        db.refresh(locked)

    return _to_feature_summary(locked)


def archive_farm_feature(
    db: Session,
    *,
    feature: FarmFeature,
    farm: Farm,
    actor: User,
    request_id: str,
    ip_address: str,
) -> ArchiveFarmFeatureResponse:
    """Soft-archive a permanent farm feature."""
    locked = (
        db.execute(
            select(FarmFeature)
            .where(FarmFeature.id == feature.id, FarmFeature.archived_at.is_(None))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        .scalar_one_or_none()
    )
    if locked is None:
        raise AppError(status_code=404, code="not_found", message="Farm feature not found.")

    now = datetime.now(UTC)
    locked.archived_at = now
    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="feature.archive",
        resource_type="farm_feature",
        resource_id=str(locked.id),
        request_id=request_id,
        ip_address=ip_address,
    )
    db.commit()
    return ArchiveFarmFeatureResponse(id=locked.id, farm_id=farm.id, archived_at=now)
