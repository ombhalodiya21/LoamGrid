# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from loamgrid_core.advisories.rules import (
    ADVISORY_METHOD_VERSION,
    AdvisoryCandidate,
    InventoryLotInput,
    ObservedMoistureInput,
    ParcelAdvisoryInputs,
    PhiApplicationInput,
    WaterBalanceInput,
    evaluate_farm_advisory_rules,
    evaluate_parcel_advisory_rules,
)
from loamgrid_core.agromet.spray_windows import HourlySprayInput
from loamgrid_core.models.advisories import Advisory, AdvisorySeverity, AdvisoryStatus
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.operations import ApplicationLog, InputCatalogItem, InventoryLot
from loamgrid_core.models.parcels import Parcel, ParcelStatus, Season, SeasonStatus
from loamgrid_core.models.satellite import (
    IndexSummary,
    SatelliteScene,
    SatelliteSceneStatus,
)
from loamgrid_core.models.telemetry import (
    Device,
    SensorDataKind,
    SensorMetricCode,
    SensorReading,
)
from loamgrid_core.models.weather import (
    WaterBalance,
    WaterBalanceStatus,
    WeatherDataKind,
    WeatherGranularity,
    WeatherRecord,
)
from loamgrid_core.satellite.anomalies import SpectralPassSnapshot

DISMISSED_SUPPRESSION_DAYS = 14


@dataclass(frozen=True, slots=True)
class AdvisoryEvalResult:
    """Summary counts from a deterministic farm or parcel advisory evaluation."""

    created: int
    updated: int
    resolved: int
    open_total: int


def _safe_zoneinfo(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _to_hourly_spray_input(rec: WeatherRecord, tz: ZoneInfo) -> HourlySprayInput:
    obs_utc = _ensure_utc(rec.observed_at)
    local_dt = obs_utc.astimezone(tz)
    return HourlySprayInput(
        observed_at=obs_utc,
        local_time_label=local_dt.strftime("%Y-%m-%d %H:%M"),
        temp_c=rec.temp_c,
        rh_pct=rec.rh_pct,
        wind_10m_ms=rec.wind_10m_ms,
        wind_gust_10m_ms=rec.wind_gust_10m_ms,
        precip_mm=rec.precip_mm,
        precip_prob_pct=rec.precip_prob_pct,
    )


def _build_parcel_inputs(
    db: Session,
    *,
    parcel: Parcel,
    farm_tz: ZoneInfo,
    farm_today: datetime | object,
    now_utc: datetime,
) -> ParcelAdvisoryInputs:
    from datetime import date

    resolved_today = farm_today if isinstance(farm_today, date) else now_utc.astimezone(farm_tz).date()

    # 1. Active season + latest computed water balance
    active_season = db.execute(
        select(Season)
        .where(
            Season.parcel_id == parcel.id,
            Season.archived_at.is_(None),
            Season.status == SeasonStatus.ACTIVE,
        )
        .order_by(Season.season_year.desc(), Season.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    wb_input: WaterBalanceInput | None = None
    if active_season is not None:
        latest_wb = db.execute(
            select(WaterBalance)
            .where(
                WaterBalance.parcel_id == parcel.id,
                WaterBalance.season_id == active_season.id,
                WaterBalance.status == WaterBalanceStatus.COMPUTED,
            )
            .order_by(WaterBalance.balance_date.desc())
            .limit(1)
        ).scalar_one_or_none()
        if latest_wb is not None:
            wb_input = WaterBalanceInput(
                season_id=active_season.id,
                crop_name=active_season.crop_name,
                balance_date=latest_wb.balance_date,
                status=latest_wb.status.value,
                weather_data_kind=latest_wb.weather_data_kind.value,
                cumulative_deficit_mm=latest_wb.cumulative_deficit_mm,
                et0_mm=latest_wb.et0_mm,
                etc_mm=latest_wb.etc_mm,
                irrigation_mm=latest_wb.irrigation_mm,
            )

    # 2. Satellite ready scenes + index summaries (strictly ignoring unavailable_cloudy)
    ready_scenes = list(
        db.execute(
            select(SatelliteScene)
            .where(
                SatelliteScene.parcel_id == parcel.id,
                SatelliteScene.status == SatelliteSceneStatus.READY,
            )
            .order_by(SatelliteScene.acquired_at.desc())
            .limit(10)
        )
        .scalars()
        .all()
    )
    satellite_passes: list[SpectralPassSnapshot] = []
    if ready_scenes:
        scene_ids = [s.id for s in ready_scenes]
        summaries = list(
            db.execute(
                select(IndexSummary).where(IndexSummary.scene_id.in_(scene_ids))
            )
            .scalars()
            .all()
        )
        by_scene: dict[uuid.UUID, list[IndexSummary]] = {}
        for summ in summaries:
            by_scene.setdefault(summ.scene_id, []).append(summ)

        for scene in ready_scenes:
            means: dict[str, float | None] = {}
            res_map: dict[str, int] = {}
            for summ in by_scene.get(scene.id, ()):
                means[summ.index_code.value] = summ.mean_value
                res_map[summ.index_code.value] = summ.native_resolution_m
            satellite_passes.append(
                SpectralPassSnapshot(
                    scene_id=scene.id,
                    stac_item_id=scene.stac_item_id,
                    acquired_at=_ensure_utc(scene.acquired_at),
                    status=scene.status.value,
                    valid_pixel_fraction=scene.valid_pixel_fraction,
                    means_by_index=means,
                    native_resolution_by_index=res_map,
                )
            )

    # 3. Recent 72h hourly weather for disease screening
    window_72h_start = now_utc - timedelta(hours=72)
    recent_weather_rows = list(
        db.execute(
            select(WeatherRecord)
            .where(
                WeatherRecord.parcel_id == parcel.id,
                WeatherRecord.granularity == WeatherGranularity.HOURLY,
                WeatherRecord.observed_at >= window_72h_start,
                WeatherRecord.observed_at <= now_utc,
            )
            .order_by(WeatherRecord.observed_at.asc())
        )
        .scalars()
        .all()
    )
    kind_rank = {
        WeatherDataKind.OBSERVED: 3,
        WeatherDataKind.REANALYSIS: 2,
        WeatherDataKind.FORECAST: 1,
    }
    dedup_recent: dict[datetime, WeatherRecord] = {}
    for rec in recent_weather_rows:
        obs = _ensure_utc(rec.observed_at)
        prev = dedup_recent.get(obs)
        if prev is None or kind_rank.get(rec.data_kind, 0) > kind_rank.get(prev.data_kind, 0):
            dedup_recent[obs] = rec
    recent_hourly = [
        _to_hourly_spray_input(rec, farm_tz)
        for rec in sorted(dedup_recent.values(), key=lambda r: _ensure_utc(r.observed_at))
    ]

    # 4. Upcoming 48h hourly forecast for spray windows
    forecast_end = now_utc + timedelta(hours=48)
    forecast_rows = list(
        db.execute(
            select(WeatherRecord)
            .where(
                WeatherRecord.parcel_id == parcel.id,
                WeatherRecord.granularity == WeatherGranularity.HOURLY,
                WeatherRecord.data_kind == WeatherDataKind.FORECAST,
                WeatherRecord.observed_at >= now_utc,
                WeatherRecord.observed_at <= forecast_end,
            )
            .order_by(WeatherRecord.observed_at.asc())
        )
        .scalars()
        .all()
    )
    forecast_hourly = [_to_hourly_spray_input(rec, farm_tz) for rec in forecast_rows]

    # 5. Observed-only 24h sensor readings (explicitly excluding simulated/virtual telemetry)
    sensor_cutoff = now_utc - timedelta(hours=24)
    sensor_rows = db.execute(
        select(SensorReading, Device)
        .join(Device, Device.id == SensorReading.device_id)
        .where(
            SensorReading.parcel_id == parcel.id,
            SensorReading.data_kind == SensorDataKind.OBSERVED,
            SensorReading.metric_code == SensorMetricCode.SOIL_MOISTURE_PCT,
            SensorReading.observed_at >= sensor_cutoff,
            Device.archived_at.is_(None),
            Device.is_virtual.is_(False),
        )
        .order_by(SensorReading.observed_at.desc())
    ).all()
    sensor_inputs = [
        ObservedMoistureInput(
            device_id=device.id,
            device_code=device.device_code,
            device_name=device.name,
            data_kind=reading.data_kind.value,
            metric_code=reading.metric_code.value,
            value=reading.value,
            observed_at=_ensure_utc(reading.observed_at),
        )
        for reading, device in sensor_rows
    ]

    # 6. Active PHI application logs
    phi_rows = db.execute(
        select(ApplicationLog, InputCatalogItem.name)
        .outerjoin(InputCatalogItem, InputCatalogItem.id == ApplicationLog.input_item_id)
        .where(
            ApplicationLog.parcel_id == parcel.id,
            ApplicationLog.archived_at.is_(None),
            ApplicationLog.earliest_safe_harvest_date.is_not(None),
            ApplicationLog.earliest_safe_harvest_date >= resolved_today,
        )
    ).all()
    phi_inputs = [
        PhiApplicationInput(
            application_log_id=app.id,
            input_item_name=item_name,
            applied_local_date=app.applied_local_date,
            earliest_safe_harvest_date=app.earliest_safe_harvest_date,
        )
        for app, item_name in phi_rows
        if app.earliest_safe_harvest_date is not None
    ]

    return ParcelAdvisoryInputs(
        parcel_id=parcel.id,
        parcel_name=parcel.name,
        farm_today=resolved_today,
        water_balance=wb_input,
        satellite_passes=satellite_passes,
        recent_hourly_weather_72h=recent_hourly,
        forecast_hourly_48h=forecast_hourly,
        sensor_readings_24h=sensor_inputs,
        phi_applications=phi_inputs,
    )


def evaluate_and_persist_farm_advisories(
    db: Session,
    *,
    farm_id: uuid.UUID,
    parcel_id: uuid.UUID | None = None,
    now_utc: datetime | None = None,
) -> AdvisoryEvalResult:
    """Evaluate advisory rules for a farm (or single parcel) and persist deduplicated alerts."""
    resolved_now = _ensure_utc(now_utc or datetime.now(UTC))
    farm = db.get(Farm, farm_id)
    if farm is None or farm.archived_at is not None:
        raise ValueError(f"Farm {farm_id} not found or archived.")

    farm_tz = _safe_zoneinfo(farm.timezone)
    farm_today = resolved_now.astimezone(farm_tz).date()

    parcel_stmt = select(Parcel).where(
        Parcel.farm_id == farm.id,
        Parcel.archived_at.is_(None),
        Parcel.status != ParcelStatus.ARCHIVED,
    )
    if parcel_id is not None:
        parcel_stmt = parcel_stmt.where(Parcel.id == parcel_id)
    parcels = list(db.execute(parcel_stmt.order_by(Parcel.name.asc())).scalars().all())

    parcel_inputs = [
        _build_parcel_inputs(
            db,
            parcel=p,
            farm_tz=farm_tz,
            farm_today=farm_today,
            now_utc=resolved_now,
        )
        for p in parcels
    ]

    candidates: list[AdvisoryCandidate]
    if parcel_id is not None:
        candidates = []
        for p_input in parcel_inputs:
            candidates.extend(evaluate_parcel_advisory_rules(p_input))
    else:
        lot_rows = db.execute(
            select(InventoryLot, InputCatalogItem)
            .join(InputCatalogItem, InputCatalogItem.id == InventoryLot.input_item_id)
            .where(
                InventoryLot.farm_id == farm.id,
                InventoryLot.archived_at.is_(None),
                InputCatalogItem.archived_at.is_(None),
            )
        ).all()
        lot_inputs = [
            InventoryLotInput(
                inventory_lot_id=lot.id,
                input_item_name=item.name,
                batch_code=lot.batch_code,
                unit=item.unit.value,
                quantity_initial=lot.quantity_initial,
                quantity_remaining=lot.quantity_remaining,
                expires_at=lot.expires_at,
            )
            for lot, item in lot_rows
        ]
        candidates = evaluate_farm_advisory_rules(
            parcel_inputs=parcel_inputs,
            inventory_lots=lot_inputs,
            farm_today=farm_today,
        )

    # Deduplicate candidates by fingerprint within this evaluation pass
    by_fingerprint: dict[str, AdvisoryCandidate] = {}
    for cand in candidates:
        by_fingerprint[cand.fingerprint] = cand

    active_stmt = select(Advisory).where(
        Advisory.farm_id == farm.id,
        Advisory.status.in_([AdvisoryStatus.OPEN, AdvisoryStatus.ACKNOWLEDGED]),
    )
    if parcel_id is not None:
        active_stmt = active_stmt.where(Advisory.parcel_id == parcel_id)
    active_rows = list(db.execute(active_stmt).scalars().all())
    active_by_fp = {row.fingerprint: row for row in active_rows}

    dismiss_cutoff = resolved_now - timedelta(days=DISMISSED_SUPPRESSION_DAYS)
    dismissed_stmt = select(Advisory.fingerprint).where(
        Advisory.farm_id == farm.id,
        Advisory.status == AdvisoryStatus.DISMISSED,
        Advisory.updated_at >= dismiss_cutoff,
    )
    if parcel_id is not None:
        dismissed_stmt = dismissed_stmt.where(Advisory.parcel_id == parcel_id)
    dismissed_fps = set(db.execute(dismissed_stmt).scalars().all())

    created = 0
    updated = 0
    resolved = 0

    for fp, cand in by_fingerprint.items():
        existing = active_by_fp.get(fp)
        if existing is not None:
            existing.severity = AdvisorySeverity(cand.severity)
            existing.epistemic_badge = cand.epistemic_badge
            existing.data_kind = cand.data_kind
            existing.title = cand.title[:180]
            existing.summary = cand.summary
            existing.recommended_action = cand.recommended_action
            existing.method_version = ADVISORY_METHOD_VERSION
            existing.thresholds_json = cand.thresholds_json
            existing.evidence_json = cand.evidence_json
            existing.advisory_boundary_note = cand.advisory_boundary_note[:320]
            existing.last_evaluated_at = resolved_now
            updated += 1
            continue

        if fp in dismissed_fps:
            continue

        new_adv = Advisory(
            farm_id=farm.id,
            parcel_id=cand.parcel_id,
            rule_code=cand.rule_code,
            fingerprint=fp,
            severity=AdvisorySeverity(cand.severity),
            status=AdvisoryStatus.OPEN,
            epistemic_badge=cand.epistemic_badge,
            data_kind=cand.data_kind,
            title=cand.title[:180],
            summary=cand.summary,
            recommended_action=cand.recommended_action,
            method_version=ADVISORY_METHOD_VERSION,
            thresholds_json=cand.thresholds_json,
            evidence_json=cand.evidence_json,
            advisory_boundary_note=cand.advisory_boundary_note[:320],
            first_detected_at=resolved_now,
            last_evaluated_at=resolved_now,
        )
        try:
            with db.begin_nested():
                db.add(new_adv)
                db.flush()
            created += 1
        except IntegrityError:
            # Concurrent evaluation inserted the active fingerprint simultaneously.
            concurrent = db.execute(
                select(Advisory).where(
                    Advisory.farm_id == farm.id,
                    Advisory.fingerprint == fp,
                    Advisory.status.in_([AdvisoryStatus.OPEN, AdvisoryStatus.ACKNOWLEDGED]),
                )
            ).scalar_one_or_none()
            if concurrent is not None:
                concurrent.last_evaluated_at = resolved_now
                updated += 1

    # Auto-resolve previously active advisories whose rule condition is no longer triggered
    for fp, active_row in active_by_fp.items():
        if fp not in by_fingerprint:
            active_row.status = AdvisoryStatus.RESOLVED
            active_row.resolved_at = resolved_now
            active_row.last_evaluated_at = resolved_now
            resolved += 1

    db.flush()

    open_total = int(
        db.execute(
            select(Advisory)
            .where(
                Advisory.farm_id == farm.id,
                Advisory.status.in_([AdvisoryStatus.OPEN, AdvisoryStatus.ACKNOWLEDGED]),
            )
        )
        .scalars()
        .all().__len__()
    )

    return AdvisoryEvalResult(
        created=created,
        updated=updated,
        resolved=resolved,
        open_total=open_total,
    )
