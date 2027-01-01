# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.parcels import (
    ArchiveSeasonResponse,
    CreateSeasonRequest,
    CropPresetListResponse,
    CropPresetSummary,
    SeasonListResponse,
    SeasonSummary,
    UpdateSeasonRequest,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_api.services.weather_service import recompute_parcel_season_water_balance
from loamgrid_core.analytics.stale_hooks import (
    delete_orphaned_season_rollups,
    mark_season_rollup_stale,
)
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.parcels import CropPreset, Parcel, Season, SeasonStatus


def list_crop_presets(db: Session) -> CropPresetListResponse:
    """Return all seeded FAO-56 baseline crop presets with citations."""
    presets = list(
        db.execute(select(CropPreset).order_by(CropPreset.name.asc())).scalars().all()
    )
    items = [
        CropPresetSummary(
            id=p.id,
            slug=p.slug,
            name=p.name,
            color_key=p.color_key,
            base_temp_c=float(p.base_temp_c),
            upper_temp_c=float(p.upper_temp_c),
            kc_ini=float(p.kc_ini),
            kc_mid=float(p.kc_mid),
            kc_end=float(p.kc_end),
            stage_days_json={str(k): int(v) for k, v in (p.stage_days_json or {}).items()},
            source_citation=p.source_citation,
            version=p.version,
            region=p.region,
        )
        for p in presets
    ]
    return CropPresetListResponse(items=items, total=len(items))


def _to_season_summary(season: Season, preset: CropPreset | None) -> SeasonSummary:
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


def _resolve_preset(db: Session, preset_id: uuid.UUID | None) -> CropPreset | None:
    if preset_id is None:
        return None
    preset = db.get(CropPreset, preset_id)
    if preset is None:
        raise AppError(
            status_code=404,
            code="not_found",
            message="Crop preset not found.",
            details={"crop_preset_id": str(preset_id)},
        )
    return preset


def list_parcel_seasons(db: Session, *, parcel: Parcel) -> SeasonListResponse:
    """List non-archived crop rotation seasons for a parcel."""
    rows = db.execute(
        select(Season, CropPreset)
        .outerjoin(CropPreset, CropPreset.id == Season.crop_preset_id)
        .where(Season.parcel_id == parcel.id, Season.archived_at.is_(None))
        .order_by(Season.season_year.desc(), Season.created_at.desc())
    ).all()
    items = [_to_season_summary(season, preset) for season, preset in rows]
    return SeasonListResponse(items=items, total=len(items))


def create_season(
    db: Session,
    *,
    parcel: Parcel,
    farm: Farm,
    actor: User,
    payload: CreateSeasonRequest,
    request_id: str,
    ip_address: str,
) -> SeasonSummary:
    """Create a crop rotation season for a parcel."""
    preset = _resolve_preset(db, payload.crop_preset_id)
    season = Season(
        parcel_id=parcel.id,
        farm_id=farm.id,
        season_year=payload.season_year,
        crop_name=payload.crop_name,
        variety=payload.variety,
        crop_preset_id=payload.crop_preset_id,
        sowing_date=payload.sowing_date,
        expected_harvest_date=payload.expected_harvest_date,
        irrigation_method=payload.irrigation_method,
        status=payload.status,
        notes=payload.notes,
    )
    db.add(season)
    db.flush()

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="season.create",
        resource_type="season",
        resource_id=str(season.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "parcel_id": str(parcel.id),
            "season_year": season.season_year,
            "crop_name": season.crop_name,
        },
    )
    recompute_parcel_season_water_balance(
        db,
        parcel=parcel,
        farm=farm,
        season=season,
        commit=False,
    )
    mark_season_rollup_stale(db, parcel.id)
    db.commit()
    db.refresh(season)
    return _to_season_summary(season, preset)


def update_season(
    db: Session,
    *,
    season: Season,
    farm: Farm,
    actor: User,
    payload: UpdateSeasonRequest,
    request_id: str,
    ip_address: str,
) -> SeasonSummary:
    """Update a crop season with strict sowing/harvest date ordering validation."""
    locked = (
        db.execute(
            select(Season)
            .where(Season.id == season.id, Season.archived_at.is_(None))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        .scalar_one_or_none()
    )
    if locked is None:
        raise AppError(status_code=404, code="not_found", message="Season not found.")

    next_sowing = (
        payload.sowing_date if "sowing_date" in payload.model_fields_set else locked.sowing_date
    )
    next_harvest = (
        payload.expected_harvest_date
        if "expected_harvest_date" in payload.model_fields_set
        else locked.expected_harvest_date
    )
    if next_sowing is not None and next_harvest is not None and next_harvest < next_sowing:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="expected_harvest_date must be on or after sowing_date.",
        )

    updated_fields: list[str] = []

    if "crop_preset_id" in payload.model_fields_set:
        _resolve_preset(db, payload.crop_preset_id)
        if payload.crop_preset_id != locked.crop_preset_id:
            locked.crop_preset_id = payload.crop_preset_id
            updated_fields.append("crop_preset_id")

    if payload.season_year is not None and payload.season_year != locked.season_year:
        locked.season_year = payload.season_year
        updated_fields.append("season_year")

    if payload.crop_name is not None and payload.crop_name != locked.crop_name:
        locked.crop_name = payload.crop_name
        updated_fields.append("crop_name")

    if "variety" in payload.model_fields_set and payload.variety != locked.variety:
        locked.variety = payload.variety
        updated_fields.append("variety")

    if "sowing_date" in payload.model_fields_set and payload.sowing_date != locked.sowing_date:
        locked.sowing_date = payload.sowing_date
        updated_fields.append("sowing_date")

    if (
        "expected_harvest_date" in payload.model_fields_set
        and payload.expected_harvest_date != locked.expected_harvest_date
    ):
        locked.expected_harvest_date = payload.expected_harvest_date
        updated_fields.append("expected_harvest_date")

    if (
        payload.irrigation_method is not None
        and payload.irrigation_method != locked.irrigation_method
    ):
        locked.irrigation_method = payload.irrigation_method
        updated_fields.append("irrigation_method")

    if payload.status is not None and payload.status != locked.status:
        locked.status = payload.status
        if payload.status == SeasonStatus.ARCHIVED and locked.archived_at is None:
            locked.archived_at = datetime.now(UTC)
        updated_fields.append("status")

    if "notes" in payload.model_fields_set and payload.notes != locked.notes:
        locked.notes = payload.notes
        updated_fields.append("notes")

    if updated_fields:
        record_audit_event(
            db,
            actor_user_id=actor.id,
            farm_id=farm.id,
            action="season.update",
            resource_type="season",
            resource_id=str(locked.id),
            request_id=request_id,
            ip_address=ip_address,
            detail={"updated_fields": updated_fields},
        )
        if any(
            field in updated_fields
            for field in ("sowing_date", "expected_harvest_date", "crop_preset_id")
        ):
            parcel = db.get(Parcel, locked.parcel_id)
            if parcel is not None:
                recompute_parcel_season_water_balance(
                    db,
                    parcel=parcel,
                    farm=farm,
                    season=locked,
                    commit=False,
                )
        if locked.status == SeasonStatus.ARCHIVED or locked.archived_at is not None:
            delete_orphaned_season_rollups(db, locked.parcel_id, locked.id)
        else:
            date_or_crop_changed = any(
                field in updated_fields
                for field in ("sowing_date", "expected_harvest_date", "season_year", "crop_name", "crop_preset_id")
            )
            mark_season_rollup_stale(
                db,
                locked.parcel_id,
                None if date_or_crop_changed else locked.id,
            )
        db.commit()
        db.refresh(locked)

    preset = _resolve_preset(db, locked.crop_preset_id)
    return _to_season_summary(locked, preset)


def archive_season(
    db: Session,
    *,
    season: Season,
    farm: Farm,
    actor: User,
    request_id: str,
    ip_address: str,
) -> ArchiveSeasonResponse:
    """Soft-archive a crop season."""
    locked = (
        db.execute(
            select(Season)
            .where(Season.id == season.id, Season.archived_at.is_(None))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        .scalar_one_or_none()
    )
    if locked is None:
        raise AppError(status_code=404, code="not_found", message="Season not found.")

    now = datetime.now(UTC)
    locked.archived_at = now
    locked.status = SeasonStatus.ARCHIVED

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="season.archive",
        resource_type="season",
        resource_id=str(locked.id),
        request_id=request_id,
        ip_address=ip_address,
    )
    delete_orphaned_season_rollups(db, locked.parcel_id, locked.id)
    db.commit()
    return ArchiveSeasonResponse(id=locked.id, parcel_id=locked.parcel_id, archived_at=now)
