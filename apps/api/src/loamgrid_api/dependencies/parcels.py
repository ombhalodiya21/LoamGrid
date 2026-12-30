# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.auth import require_verified_user
from loamgrid_api.dependencies.farms import FarmPermission, authorize_farm_access
from loamgrid_api.deps import get_db_session
from loamgrid_api.errors import AppError
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm, FarmMembership
from loamgrid_core.models.parcels import FarmFeature, Parcel, Season
from loamgrid_core.models.research import ParcelCalibration, ResearchExperiment
from loamgrid_core.models.scouting import Attachment, FieldEvent
from loamgrid_core.models.soil import SoilSample
from loamgrid_core.models.vra import VraPrescription
from loamgrid_core.models.zones import ZoneMap


@dataclass(frozen=True, slots=True)
class AuthorizedParcelContext:
    """Verified parcel, parent farm, active membership, and user."""

    parcel: Parcel
    farm: Farm
    membership: FarmMembership
    user: User


@dataclass(frozen=True, slots=True)
class AuthorizedFeatureContext:
    """Verified permanent farm feature, parent farm, active membership, and user."""

    feature: FarmFeature
    farm: Farm
    membership: FarmMembership
    user: User


@dataclass(frozen=True, slots=True)
class AuthorizedSeasonContext:
    """Verified crop season, parent parcel, farm, active membership, and user."""

    season: Season
    parcel: Parcel
    farm: Farm
    membership: FarmMembership
    user: User


@dataclass(frozen=True, slots=True)
class AuthorizedSoilSampleContext:
    """Verified physical soil sample, parent parcel, farm, active membership, and user."""

    sample: SoilSample
    parcel: Parcel
    farm: Farm
    membership: FarmMembership
    user: User


@dataclass(frozen=True, slots=True)
class AuthorizedFieldEventContext:
    """Verified field scouting event, parent parcel, farm, active membership, and user."""

    event: FieldEvent
    parcel: Parcel
    farm: Farm
    membership: FarmMembership
    user: User


@dataclass(frozen=True, slots=True)
class AuthorizedAttachmentContext:
    """Verified scouting attachment, parent event, parcel, farm, membership, and user."""

    attachment: Attachment
    event: FieldEvent
    parcel: Parcel
    farm: Farm
    membership: FarmMembership
    user: User


def require_parcel_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedParcelContext]:
    """Resolve parcel by ID, verify non-archived, and enforce farm BOLA permission."""

    def _dependency(
        parcel_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedParcelContext:
        parcel = session.get(Parcel, parcel_id)
        if parcel is None or parcel.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Parcel not found.")
        farm, membership = authorize_farm_access(session, user.id, parcel.farm_id, permission)
        return AuthorizedParcelContext(
            parcel=parcel,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency


def require_feature_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedFeatureContext]:
    """Resolve farm feature by ID, verify non-archived, and enforce farm BOLA permission."""

    def _dependency(
        feature_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedFeatureContext:
        feature = session.get(FarmFeature, feature_id)
        if feature is None or feature.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Farm feature not found.")
        farm, membership = authorize_farm_access(session, user.id, feature.farm_id, permission)
        return AuthorizedFeatureContext(
            feature=feature,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency


def require_season_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedSeasonContext]:
    """Resolve season & parent parcel, verify non-archived, and enforce farm BOLA permission."""

    def _dependency(
        season_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedSeasonContext:
        season = session.get(Season, season_id)
        if season is None or season.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Season not found.")
        parcel = session.get(Parcel, season.parcel_id)
        if parcel is None or parcel.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Parcel not found.")
        farm, membership = authorize_farm_access(session, user.id, parcel.farm_id, permission)
        return AuthorizedSeasonContext(
            season=season,
            parcel=parcel,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency


def require_soil_sample_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedSoilSampleContext]:
    """Resolve soil sample & parent parcel, verify non-archived, and enforce farm BOLA permission."""

    def _dependency(
        sample_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedSoilSampleContext:
        sample = session.get(SoilSample, sample_id)
        if sample is None or sample.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Soil sample not found.")
        parcel = session.get(Parcel, sample.parcel_id)
        if parcel is None or parcel.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Parcel not found.")
        farm, membership = authorize_farm_access(session, user.id, parcel.farm_id, permission)
        return AuthorizedSoilSampleContext(
            sample=sample,
            parcel=parcel,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency


def require_field_event_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedFieldEventContext]:
    """Resolve field event & parent parcel, verify non-archived, and enforce BOLA."""

    def _dependency(
        event_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedFieldEventContext:
        event_row = session.get(FieldEvent, event_id)
        if event_row is None or event_row.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Field event not found.")
        parcel = session.get(Parcel, event_row.parcel_id)
        if parcel is None or parcel.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Parcel not found.")
        farm, membership = authorize_farm_access(session, user.id, parcel.farm_id, permission)
        return AuthorizedFieldEventContext(
            event=event_row,
            parcel=parcel,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency


def require_attachment_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedAttachmentContext]:
    """Resolve attachment, parent event & parcel, verify non-archived, and enforce BOLA."""

    def _dependency(
        attachment_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedAttachmentContext:
        att = session.get(Attachment, attachment_id)
        if att is None or att.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Attachment not found.")
        event_row = session.get(FieldEvent, att.field_event_id)
        if event_row is None or event_row.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Field event not found.")
        parcel = session.get(Parcel, event_row.parcel_id)
        if parcel is None or parcel.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Parcel not found.")
        farm, membership = authorize_farm_access(session, user.id, parcel.farm_id, permission)
        return AuthorizedAttachmentContext(
            attachment=att,
            event=event_row,
            parcel=parcel,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency


@dataclass(frozen=True, slots=True)
class AuthorizedCalibrationContext:
    """Verified parcel calibration, parent parcel, farm, active membership, and user."""

    calibration: ParcelCalibration
    parcel: Parcel
    farm: Farm
    membership: FarmMembership
    user: User


@dataclass(frozen=True, slots=True)
class AuthorizedExperimentContext:
    """Verified saved research experiment, parent farm, active membership, and user."""

    experiment: ResearchExperiment
    farm: Farm
    membership: FarmMembership
    user: User


def require_calibration_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedCalibrationContext]:
    """Resolve parcel calibration & parent parcel, verify non-archived, and enforce BOLA."""

    def _dependency(
        calibration_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedCalibrationContext:
        cal = session.get(ParcelCalibration, calibration_id)
        if cal is None or cal.archived_at is not None:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Parcel calibration not found.",
            )
        parcel = session.get(Parcel, cal.parcel_id)
        if parcel is None or parcel.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Parcel not found.")
        farm, membership = authorize_farm_access(session, user.id, parcel.farm_id, permission)
        return AuthorizedCalibrationContext(
            calibration=cal,
            parcel=parcel,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency


def require_experiment_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedExperimentContext]:
    """Resolve saved research experiment, verify non-archived, and enforce BOLA."""

    def _dependency(
        experiment_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedExperimentContext:
        exp = session.get(ResearchExperiment, experiment_id)
        if exp is None or exp.archived_at is not None:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Research experiment not found.",
            )
        farm, membership = authorize_farm_access(session, user.id, exp.farm_id, permission)
        return AuthorizedExperimentContext(
            experiment=exp,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency


@dataclass(frozen=True, slots=True)
class AuthorizedZoneMapContext:
    """Verified management zone map, parent parcel, farm, active membership, and user."""

    zone_map: ZoneMap
    parcel: Parcel
    farm: Farm
    membership: FarmMembership
    user: User


def require_zone_map_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedZoneMapContext]:
    """Resolve zone map & parent parcel, verify non-archived, and enforce farm BOLA."""

    def _dependency(
        zone_map_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedZoneMapContext:
        zone_map = session.get(ZoneMap, zone_map_id)
        if zone_map is None or zone_map.archived_at is not None:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Zone map not found.",
            )
        parcel = session.get(Parcel, zone_map.parcel_id)
        if parcel is None or parcel.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Parcel not found.")
        farm, membership = authorize_farm_access(session, user.id, parcel.farm_id, permission)
        return AuthorizedZoneMapContext(
            zone_map=zone_map,
            parcel=parcel,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency


@dataclass(frozen=True, slots=True)
class AuthorizedVraPrescriptionContext:
    """Verified VRA prescription, parent parcel, farm, active membership, and user."""

    prescription: VraPrescription
    parcel: Parcel
    farm: Farm
    membership: FarmMembership
    user: User


def require_vra_permission(
    permission: FarmPermission,
) -> Callable[..., AuthorizedVraPrescriptionContext]:
    """Resolve VRA prescription & parent parcel, verify non-archived, and enforce farm BOLA."""

    def _dependency(
        prescription_id: uuid.UUID,
        user: User = Depends(require_verified_user),
        session: Session = Depends(get_db_session),
    ) -> AuthorizedVraPrescriptionContext:
        rx = session.get(VraPrescription, prescription_id)
        if rx is None or rx.archived_at is not None:
            raise AppError(
                status_code=404,
                code="not_found",
                message="VRA prescription not found.",
            )
        parcel = session.get(Parcel, rx.parcel_id)
        if parcel is None or parcel.archived_at is not None:
            raise AppError(status_code=404, code="not_found", message="Parcel not found.")
        farm, membership = authorize_farm_access(session, user.id, parcel.farm_id, permission)
        return AuthorizedVraPrescriptionContext(
            prescription=rx,
            parcel=parcel,
            farm=farm,
            membership=membership,
            user=user,
        )

    return _dependency
