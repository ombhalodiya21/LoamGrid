# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.research import (
    ArchiveCalibrationResponse,
    CreateParcelCalibrationRequest,
    EffectiveCalibrationSummary,
    ParcelCalibrationItem,
    ParcelCalibrationMutationResponse,
    ParcelCalibrationsData,
    ParcelCalibrationsResponse,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_api.services.weather_service import recompute_parcel_season_water_balance
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.agromet.fao56 import DEFAULT_ROOT_ZONE_TAW_MM
from loamgrid_core.analytics.stale_hooks import mark_season_rollup_stale
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.infra import JobStatus
from loamgrid_core.models.parcels import Parcel, Season, SeasonStatus
from loamgrid_core.models.research import ParcelCalibration
from loamgrid_core.models.soil import SoilSample
from loamgrid_core.operations.calibration_bridge import (
    CALIBRATION_METHOD_VERSION,
    load_active_parcel_calibration,
)
from loamgrid_core.provenance import (
    DataKind,
    EpistemicBadge,
    ProvenanceEnvelope,
    UncertaintySpec,
)

CALIBRATION_ADVISORY_NOTE = (
    "Parcel TAW and Kc calibrations adjust FAO-56 model parameters based on local field evidence; "
    "water-balance outputs remain model estimates and should be verified against soil moisture checks."
)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _calibration_to_item(
    row: ParcelCalibration,
    *,
    sample_codes: dict[uuid.UUID, str],
) -> ParcelCalibrationItem:
    return ParcelCalibrationItem(
        id=row.id,
        farm_id=row.farm_id,
        parcel_id=row.parcel_id,
        season_id=row.season_id,
        calibration_source=row.calibration_source,
        taw_mm=row.taw_mm,
        root_depth_m=row.root_depth_m,
        kc_ini_override=row.kc_ini_override,
        kc_mid_override=row.kc_mid_override,
        kc_end_override=row.kc_end_override,
        soil_sample_id=row.soil_sample_id,
        soil_sample_code=(
            sample_codes.get(row.soil_sample_id) if row.soil_sample_id is not None else None
        ),
        rationale=row.rationale,
        is_active=bool(row.is_active),
        created_by_user_id=row.created_by_user_id,
        created_at=_ensure_utc(row.created_at),
        updated_at=_ensure_utc(row.updated_at),
    )


def _resolve_affected_seasons(
    db: Session,
    *,
    parcel_id: uuid.UUID,
    season_id: uuid.UUID | None,
) -> list[Season]:
    if season_id is not None:
        season = db.get(Season, season_id)
        if season is not None and season.archived_at is None and season.parcel_id == parcel_id:
            return [season]
        return []

    active_seasons = list(
        db.execute(
            select(Season)
            .where(
                Season.parcel_id == parcel_id,
                Season.archived_at.is_(None),
                Season.status == SeasonStatus.ACTIVE,
            )
            .order_by(Season.season_year.desc(), Season.created_at.desc())
        )
        .scalars()
        .all()
    )
    if active_seasons:
        return active_seasons

    latest = (
        db.execute(
            select(Season)
            .where(Season.parcel_id == parcel_id, Season.archived_at.is_(None))
            .order_by(Season.season_year.desc(), Season.created_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    return [latest] if latest is not None else []


def _calibration_provenance(
    *,
    parcel_id: uuid.UUID,
    active_row: ParcelCalibrationItem | None,
    record_count: int,
) -> ProvenanceEnvelope:
    now_utc = datetime.now(UTC)
    return ProvenanceEnvelope(
        data_kind=DataKind.LAB_MEASURED if active_row is not None else DataKind.GLOBAL_MODEL,
        epistemic_badge=EpistemicBadge.MEASURED if active_row is not None else EpistemicBadge.ESTIMATED,
        source_name=(
            f"Parcel Calibration ({active_row.calibration_source.value})"
            if active_row is not None
            else "FAO-56 Default Uncalibrated Baseline"
        ),
        source_identifier=(
            f"calibration:{active_row.id}"
            if active_row is not None
            else f"parcel:{parcel_id}:default_taw_{int(DEFAULT_ROOT_ZONE_TAW_MM)}mm"
        ),
        source_citation="FAO-56 Allen et al. (1998) + local parcel calibration override ledger.",
        retrieved_at=now_utc,
        observed_at=active_row.updated_at if active_row is not None else now_utc,
        method_name="FAO-56 Local Parcel TAW & Kc Calibration Resolution",
        method_version=CALIBRATION_METHOD_VERSION,
        spatial_resolution_m=None,
        resampling_method=None,
        uncertainty=UncertaintySpec(
            metric="calibration_records",
            value=record_count,
            unit="records",
            notes=(
                active_row.rationale
                if active_row is not None
                else "Using uncalibrated default 100 mm root-zone TAW and FAO-56 Table 12 Kc values."
            ),
        ),
        assumptions=[
            "Season-scoped active calibration takes precedence over parcel-wide active calibration.",
            "Archiving an active calibration immediately reverts FAO-56 water balance to fallback or 100 mm default.",
        ],
        missing_inputs=[],
        advisory_boundary_note=CALIBRATION_ADVISORY_NOTE,
    )


def list_parcel_calibrations(
    db: Session,
    *,
    parcel: Parcel,
    season_id: uuid.UUID | None = None,
) -> ParcelCalibrationsResponse:
    target_season_id = season_id
    if target_season_id is None:
        active_season = (
            db.execute(
                select(Season)
                .where(
                    Season.parcel_id == parcel.id,
                    Season.archived_at.is_(None),
                    Season.status == SeasonStatus.ACTIVE,
                )
                .order_by(Season.season_year.desc(), Season.created_at.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        if active_season is not None:
            target_season_id = active_season.id

    rows = list(
        db.execute(
            select(ParcelCalibration)
            .where(
                ParcelCalibration.parcel_id == parcel.id,
                ParcelCalibration.archived_at.is_(None),
            )
            .order_by(ParcelCalibration.created_at.desc(), ParcelCalibration.id.desc())
        )
        .scalars()
        .all()
    )

    sample_ids = {r.soil_sample_id for r in rows if r.soil_sample_id is not None}
    sample_codes: dict[uuid.UUID, str] = {}
    if sample_ids:
        for smp in (
            db.execute(select(SoilSample).where(SoilSample.id.in_(sample_ids)))
            .scalars()
            .all()
        ):
            sample_codes[smp.id] = smp.sample_code

    items = [_calibration_to_item(r, sample_codes=sample_codes) for r in rows]
    resolved_cfg = load_active_parcel_calibration(db, parcel.id, season_id=target_season_id)
    active_item = (
        next((item for item in items if item.id == resolved_cfg.calibration_id), None)
        if resolved_cfg is not None
        else None
    )

    effective = EffectiveCalibrationSummary(
        is_calibrated=active_item is not None,
        calibration_id=active_item.id if active_item is not None else None,
        calibration_source=(
            active_item.calibration_source.value
            if active_item is not None
            else "default_uncalibrated"
        ),
        taw_mm=(
            float(active_item.taw_mm)
            if active_item is not None and active_item.taw_mm is not None
            else DEFAULT_ROOT_ZONE_TAW_MM
        ),
        root_depth_m=active_item.root_depth_m if active_item is not None else None,
        kc_ini_override=active_item.kc_ini_override if active_item is not None else None,
        kc_mid_override=active_item.kc_mid_override if active_item is not None else None,
        kc_end_override=active_item.kc_end_override if active_item is not None else None,
        soil_sample_id=active_item.soil_sample_id if active_item is not None else None,
        soil_sample_code=active_item.soil_sample_code if active_item is not None else None,
        rationale=active_item.rationale if active_item is not None else None,
    )

    return ParcelCalibrationsResponse(
        data=ParcelCalibrationsData(
            parcel_id=parcel.id,
            effective=effective,
            active_calibration=active_item,
            history=items,
        ),
        provenance=_calibration_provenance(
            parcel_id=parcel.id,
            active_row=active_item,
            record_count=len(items),
        ),
    )


def _enqueue_advisory_eval(
    db: Session,
    *,
    farm_id: uuid.UUID,
    parcel_id: uuid.UUID,
    actor_id: uuid.UUID,
    dispatcher: JobDispatcher | None,
) -> None:
    """Enqueue non-blocking deduplicated advisory re-evaluation after calibration changes."""
    try:
        job_dispatcher = dispatcher or JobDispatcher()
        eval_job, existed = job_dispatcher.enqueue_unique(
            db,
            job_type="advisories.evaluate_farm",
            dedupe_key=f"advisories:{farm_id}:eval",
            payload={"farm_id": str(farm_id), "parcel_id": str(parcel_id)},
            farm_id=farm_id,
            resource_type="parcel",
            resource_id=parcel_id,
            triggered_by_user_id=actor_id,
            stage_label="queued",
        )
        if (
            existed
            and eval_job.status == JobStatus.QUEUED
            and eval_job.payload.get("parcel_id") not in (None, str(parcel_id))
        ):
            eval_job.payload = {"farm_id": str(farm_id), "parcel_id": None}
            eval_job.resource_type = "farm"
            eval_job.resource_id = farm_id
        db.commit()
        job_dispatcher.dispatch_after_commit(eval_job)
    except Exception:  # noqa: BLE001
        db.rollback()


def _deactivate_and_insert_calibration(
    db: Session,
    *,
    farm_id: uuid.UUID,
    parcel_id: uuid.UUID,
    actor_id: uuid.UUID,
    payload: CreateParcelCalibrationRequest,
) -> ParcelCalibration:
    prior_stmt = (
        select(ParcelCalibration)
        .where(
            ParcelCalibration.parcel_id == parcel_id,
            ParcelCalibration.is_active.is_(True),
            ParcelCalibration.archived_at.is_(None),
        )
        .with_for_update()
    )
    if payload.season_id is not None:
        prior_stmt = prior_stmt.where(ParcelCalibration.season_id == payload.season_id)
    else:
        prior_stmt = prior_stmt.where(ParcelCalibration.season_id.is_(None))

    prior_rows = list(db.execute(prior_stmt).scalars().all())
    for prior in prior_rows:
        prior.is_active = False
    if prior_rows:
        db.flush()

    cal = ParcelCalibration(
        farm_id=farm_id,
        parcel_id=parcel_id,
        season_id=payload.season_id,
        calibration_source=payload.calibration_source,
        taw_mm=payload.taw_mm,
        root_depth_m=payload.root_depth_m,
        kc_ini_override=payload.kc_ini_override,
        kc_mid_override=payload.kc_mid_override,
        kc_end_override=payload.kc_end_override,
        soil_sample_id=payload.soil_sample_id,
        rationale=payload.rationale,
        is_active=True,
        created_by_user_id=actor_id,
    )
    db.add(cal)
    db.flush()
    return cal


def create_parcel_calibration(
    db: Session,
    *,
    parcel: Parcel,
    farm: Farm,
    actor: User,
    payload: CreateParcelCalibrationRequest,
    request_id: str,
    ip_address: str,
    dispatcher: JobDispatcher | None = None,
) -> ParcelCalibrationMutationResponse:
    if payload.season_id is not None:
        season = db.get(Season, payload.season_id)
        if (
            season is None
            or season.archived_at is not None
            or season.parcel_id != parcel.id
            or season.farm_id != farm.id
        ):
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="Selected season_id does not belong to this parcel.",
            )

    sample_codes: dict[uuid.UUID, str] = {}
    if payload.soil_sample_id is not None:
        sample = db.get(SoilSample, payload.soil_sample_id)
        if (
            sample is None
            or sample.archived_at is not None
            or sample.parcel_id != parcel.id
            or sample.farm_id != farm.id
        ):
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="Selected soil_sample_id does not belong to this parcel.",
            )
        sample_codes[sample.id] = sample.sample_code

    # Serialize concurrent calibration swaps on this parcel via row locks and a savepoint.
    db.execute(select(Parcel.id).where(Parcel.id == parcel.id).with_for_update()).scalar_one_or_none()

    cal: ParcelCalibration
    try:
        with db.begin_nested():
            cal = _deactivate_and_insert_calibration(
                db,
                farm_id=farm.id,
                parcel_id=parcel.id,
                actor_id=actor.id,
                payload=payload,
            )
    except IntegrityError:
        try:
            with db.begin_nested():
                cal = _deactivate_and_insert_calibration(
                    db,
                    farm_id=farm.id,
                    parcel_id=parcel.id,
                    actor_id=actor.id,
                    payload=payload,
                )
        except IntegrityError as exc:
            raise AppError(
                status_code=409,
                code="duplicate_or_state_conflict",
                message="Concurrent calibration update conflicted; please retry.",
            ) from exc

    affected_seasons = _resolve_affected_seasons(
        db,
        parcel_id=parcel.id,
        season_id=payload.season_id,
    )
    recomputed_days = 0
    for target_season in affected_seasons:
        recomputed_days += recompute_parcel_season_water_balance(
            db,
            parcel=parcel,
            farm=farm,
            season=target_season,
            commit=False,
        )

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="parcel_calibration.create",
        resource_type="parcel_calibration",
        resource_id=str(cal.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "parcel_id": str(parcel.id),
            "season_id": str(payload.season_id) if payload.season_id else None,
            "calibration_source": payload.calibration_source.value,
            "taw_mm": payload.taw_mm,
            "kc_ini_override": payload.kc_ini_override,
            "kc_mid_override": payload.kc_mid_override,
            "kc_end_override": payload.kc_end_override,
            "recomputed_water_balance_days": recomputed_days,
        },
    )
    mark_season_rollup_stale(db, parcel.id, payload.season_id)
    db.commit()
    db.refresh(cal)

    _enqueue_advisory_eval(
        db,
        farm_id=farm.id,
        parcel_id=parcel.id,
        actor_id=actor.id,
        dispatcher=dispatcher,
    )

    item = _calibration_to_item(cal, sample_codes=sample_codes)
    return ParcelCalibrationMutationResponse(
        data=item,
        provenance=_calibration_provenance(
            parcel_id=parcel.id,
            active_row=item,
            record_count=1,
        ),
    )


def archive_parcel_calibration(
    db: Session,
    *,
    calibration: ParcelCalibration,
    parcel: Parcel,
    farm: Farm,
    actor: User,
    request_id: str,
    ip_address: str,
    dispatcher: JobDispatcher | None = None,
) -> ArchiveCalibrationResponse:
    db.execute(select(Parcel.id).where(Parcel.id == parcel.id).with_for_update()).scalar_one_or_none()
    db.execute(
        select(ParcelCalibration.id)
        .where(ParcelCalibration.id == calibration.id)
        .with_for_update()
    ).scalar_one_or_none()

    now_utc = datetime.now(UTC)
    calibration.is_active = False
    calibration.archived_at = now_utc
    db.flush()

    affected_seasons = _resolve_affected_seasons(
        db,
        parcel_id=parcel.id,
        season_id=calibration.season_id,
    )
    recomputed_days = 0
    for target_season in affected_seasons:
        recomputed_days += recompute_parcel_season_water_balance(
            db,
            parcel=parcel,
            farm=farm,
            season=target_season,
            commit=False,
        )

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=farm.id,
        action="parcel_calibration.archive",
        resource_type="parcel_calibration",
        resource_id=str(calibration.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "parcel_id": str(parcel.id),
            "season_id": str(calibration.season_id) if calibration.season_id else None,
            "recomputed_water_balance_days": recomputed_days,
        },
    )
    mark_season_rollup_stale(db, parcel.id, calibration.season_id)
    db.commit()

    _enqueue_advisory_eval(
        db,
        farm_id=farm.id,
        parcel_id=parcel.id,
        actor_id=actor.id,
        dispatcher=dispatcher,
    )

    return ArchiveCalibrationResponse(
        id=calibration.id,
        parcel_id=parcel.id,
        recomputed_water_balance_days=recomputed_days,
    )
