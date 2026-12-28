# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from loamgrid_core.models.research import ParcelCalibration

CALIBRATION_METHOD_VERSION = "calibration-override-v1.0"


@dataclass(frozen=True, slots=True)
class ActiveCalibrationConfig:
    """Resolved active FAO-56 calibration override for a parcel or parcel+season."""

    calibration_id: uuid.UUID
    parcel_id: uuid.UUID
    season_id: uuid.UUID | None
    calibration_source: str
    taw_mm: float | None
    taw_source: str
    root_depth_m: float | None
    kc_overrides: dict[str, float] = field(default_factory=dict)
    soil_sample_id: uuid.UUID | None = None
    rationale: str = ""


def calibration_row_to_config(row: ParcelCalibration) -> ActiveCalibrationConfig:
    """Convert a ParcelCalibration ORM row into an ActiveCalibrationConfig."""
    kc_overrides: dict[str, float] = {}
    if row.kc_ini_override is not None:
        kc_overrides["kc_ini"] = float(row.kc_ini_override)
    if row.kc_mid_override is not None:
        kc_overrides["kc_mid"] = float(row.kc_mid_override)
    if row.kc_end_override is not None:
        kc_overrides["kc_end"] = float(row.kc_end_override)

    source_val = (
        row.calibration_source.value
        if hasattr(row.calibration_source, "value")
        else str(row.calibration_source)
    )
    return ActiveCalibrationConfig(
        calibration_id=row.id,
        parcel_id=row.parcel_id,
        season_id=row.season_id,
        calibration_source=source_val,
        taw_mm=float(row.taw_mm) if row.taw_mm is not None else None,
        taw_source=source_val if row.taw_mm is not None else "default_uncalibrated",
        root_depth_m=float(row.root_depth_m) if row.root_depth_m is not None else None,
        kc_overrides=kc_overrides,
        soil_sample_id=row.soil_sample_id,
        rationale=row.rationale,
    )


def _row_to_config(row: ParcelCalibration) -> ActiveCalibrationConfig:
    return calibration_row_to_config(row)


def load_active_parcel_calibration(
    db: Session,
    parcel_id: uuid.UUID,
    season_id: uuid.UUID | None = None,
) -> ActiveCalibrationConfig | None:
    """Resolve active season-scoped calibration first, falling back to parcel-wide calibration."""
    if season_id is not None:
        season_cal = (
            db.execute(
                select(ParcelCalibration)
                .where(
                    ParcelCalibration.parcel_id == parcel_id,
                    ParcelCalibration.season_id == season_id,
                    ParcelCalibration.is_active.is_(True),
                    ParcelCalibration.archived_at.is_(None),
                )
                .order_by(ParcelCalibration.created_at.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        if season_cal is not None:
            return _row_to_config(season_cal)

    parcel_cal = (
        db.execute(
            select(ParcelCalibration)
            .where(
                ParcelCalibration.parcel_id == parcel_id,
                ParcelCalibration.season_id.is_(None),
                ParcelCalibration.is_active.is_(True),
                ParcelCalibration.archived_at.is_(None),
            )
            .order_by(ParcelCalibration.created_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if parcel_cal is not None:
        return _row_to_config(parcel_cal)
    return None
