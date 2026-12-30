# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.farms import FarmQuotaLimits, FarmQuotaStatusResponse
from loamgrid_core.models.exports import ExportStatus, ResearchExport
from loamgrid_core.models.farms import Farm, FarmQuota
from loamgrid_core.models.infra import Job
from loamgrid_core.models.parcels import Parcel
from loamgrid_core.models.satellite import RasterAsset
from loamgrid_core.models.scouting import Attachment, AttachmentStatus
from loamgrid_core.models.vra import VraPrescription, VraPrescriptionStatus


class QuotaService:
    """Reusable per-farm resource quota queries and enforcement guards."""

    STAC_JOB_TYPES: tuple[str, ...] = ("enrichment.satellite_discovery",)
    STAC_JOB_PREFIX: str = "satellite."

    @classmethod
    def is_stac_job_type(cls, job_type: str) -> bool:
        """Return True when job_type consumes the rolling 24h Sentinel-2 STAC quota."""
        return job_type in cls.STAC_JOB_TYPES or job_type.startswith(cls.STAC_JOB_PREFIX)

    @classmethod
    def stac_job_predicate(cls) -> ColumnElement[bool]:
        """SQLAlchemy filter matching all STAC quota-bearing job types."""
        return or_(
            Job.job_type.in_(cls.STAC_JOB_TYPES),
            Job.job_type.like(f"{cls.STAC_JOB_PREFIX}%"),
        )

    @staticmethod
    def _load_quota(
        db: Session,
        farm_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> FarmQuota:
        farm_stmt = select(Farm).where(Farm.id == farm_id, Farm.archived_at.is_(None))
        if for_update:
            farm_stmt = farm_stmt.with_for_update().execution_options(populate_existing=True)
        farm = db.execute(farm_stmt).scalar_one_or_none()
        if farm is None:
            raise AppError(status_code=404, code="not_found", message="Farm not found.")

        quota_stmt = select(FarmQuota).where(FarmQuota.farm_id == farm_id)
        if for_update:
            quota_stmt = quota_stmt.with_for_update().execution_options(populate_existing=True)
        quota = db.execute(quota_stmt).scalar_one_or_none()
        if quota is None:
            raise AppError(
                status_code=404,
                code="not_found",
                message="Quota configuration not found for this farm.",
            )
        return quota

    @staticmethod
    def _count_active_parcels(db: Session, farm_id: uuid.UUID) -> int:
        count = db.execute(
            select(func.count(Parcel.id)).where(
                Parcel.farm_id == farm_id,
                Parcel.archived_at.is_(None),
            )
        ).scalar_one()
        return int(count or 0)

    @staticmethod
    def _sum_active_parcel_area_ha(db: Session, farm_id: uuid.UUID) -> float:
        total = db.execute(
            select(func.coalesce(func.sum(Parcel.area_ha), 0.0)).where(
                Parcel.farm_id == farm_id,
                Parcel.archived_at.is_(None),
            )
        ).scalar_one()
        return float(total or 0.0)

    @classmethod
    def _count_daily_stac_jobs(cls, db: Session, farm_id: uuid.UUID) -> int:
        window_start = datetime.now(UTC) - timedelta(hours=24)
        count = db.execute(
            select(func.count(Job.id)).where(
                Job.farm_id == farm_id,
                cls.stac_job_predicate(),
                Job.created_at >= window_start,
            )
        ).scalar_one()
        return int(count or 0)

    @staticmethod
    def _sum_storage_mb(db: Session, farm_id: uuid.UUID) -> float:
        now = datetime.now(UTC)
        raster_bytes = db.execute(
            select(func.coalesce(func.sum(RasterAsset.byte_size), 0)).where(
                RasterAsset.farm_id == farm_id
            )
        ).scalar_one()
        export_bytes = db.execute(
            select(func.coalesce(func.sum(ResearchExport.byte_size), 0)).where(
                ResearchExport.farm_id == farm_id,
                ResearchExport.archived_at.is_(None),
                ResearchExport.status == ExportStatus.SUCCEEDED,
                or_(
                    ResearchExport.expires_at.is_(None),
                    ResearchExport.expires_at > now,
                ),
            )
        ).scalar_one()
        attachment_bytes = db.execute(
            select(func.coalesce(func.sum(Attachment.byte_size), 0)).where(
                Attachment.farm_id == farm_id,
                Attachment.archived_at.is_(None),
                Attachment.status == AttachmentStatus.READY,
            )
        ).scalar_one()
        vra_bytes = db.execute(
            select(
                func.coalesce(
                    func.sum(
                        VraPrescription.shapefile_byte_size + VraPrescription.isoxml_byte_size
                    ),
                    0,
                )
            ).where(
                VraPrescription.farm_id == farm_id,
                VraPrescription.archived_at.is_(None),
                VraPrescription.status == VraPrescriptionStatus.READY,
                or_(
                    VraPrescription.expires_at.is_(None),
                    VraPrescription.expires_at > now,
                ),
            )
        ).scalar_one()
        total_bytes = (
            int(raster_bytes or 0)
            + int(export_bytes or 0)
            + int(attachment_bytes or 0)
            + int(vra_bytes or 0)
        )
        return round(float(total_bytes) / (1024.0 * 1024.0), 4)

    @classmethod
    def get_quota_status(cls, db: Session, farm_id: uuid.UUID) -> FarmQuotaStatusResponse:
        """Return configured limits and live usage counts for a farm."""
        quota = cls._load_quota(db, farm_id)
        return FarmQuotaStatusResponse(
            farm_id=farm_id,
            limits=FarmQuotaLimits(
                max_parcels=quota.max_parcels,
                max_parcel_area_ha=quota.max_parcel_area_ha,
                max_total_area_ha=quota.max_total_area_ha,
                max_daily_stac_jobs=quota.max_daily_stac_jobs,
                max_storage_mb=quota.max_storage_mb,
            ),
            parcels_used=cls._count_active_parcels(db, farm_id),
            total_area_ha_used=cls._sum_active_parcel_area_ha(db, farm_id),
            daily_stac_jobs_used=cls._count_daily_stac_jobs(db, farm_id),
            storage_mb_used=cls._sum_storage_mb(db, farm_id),
        )

    @classmethod
    def assert_parcel_quota(
        cls,
        db: Session,
        farm_id: uuid.UUID,
        parcel_area_ha: float,
        *,
        replacing_area_ha: float | None = None,
        current_parcels_used: int | None = None,
        current_total_area_ha: float | None = None,
    ) -> None:
        """Enforce max_parcels, max_parcel_area_ha, and max_total_area_ha ceilings."""
        if parcel_area_ha <= 0:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="Parcel area must be greater than zero.",
            )

        quota = cls._load_quota(db, farm_id, for_update=True)
        used_parcels = (
            current_parcels_used
            if current_parcels_used is not None
            else cls._count_active_parcels(db, farm_id)
        )
        used_area_ha = (
            current_total_area_ha
            if current_total_area_ha is not None
            else cls._sum_active_parcel_area_ha(db, farm_id)
        )

        if replacing_area_ha is None and used_parcels + 1 > quota.max_parcels:
            raise AppError(
                status_code=422,
                code="quota_exceeded",
                message=f"Farm parcel quota reached ({used_parcels}/{quota.max_parcels} parcels).",
                details={
                    "quota": "max_parcels",
                    "limit": quota.max_parcels,
                    "used": used_parcels,
                },
            )

        if parcel_area_ha > quota.max_parcel_area_ha:
            raise AppError(
                status_code=422,
                code="quota_exceeded",
                message=(
                    f"Parcel area ({parcel_area_ha:.2f} ha) exceeds single-parcel limit "
                    f"({quota.max_parcel_area_ha:.2f} ha)."
                ),
                details={
                    "quota": "max_parcel_area_ha",
                    "limit": quota.max_parcel_area_ha,
                    "requested": parcel_area_ha,
                },
            )

        base_area = (
            max(0.0, used_area_ha - replacing_area_ha)
            if replacing_area_ha is not None
            else used_area_ha
        )
        projected_area = base_area + parcel_area_ha
        if projected_area > quota.max_total_area_ha:
            raise AppError(
                status_code=422,
                code="quota_exceeded",
                message=(
                    f"Total farm area ({projected_area:.2f} ha) would exceed limit "
                    f"({quota.max_total_area_ha:.2f} ha)."
                ),
                details={
                    "quota": "max_total_area_ha",
                    "limit": quota.max_total_area_ha,
                    "used": used_area_ha,
                    "requested": parcel_area_ha,
                },
            )

    @classmethod
    def assert_parcel_batch_quota(
        cls,
        db: Session,
        farm_id: uuid.UUID,
        parcel_areas_ha: list[float],
    ) -> None:
        """Enforce cumulative parcel count and area ceilings for a batch GeoJSON import."""
        if not parcel_areas_ha:
            return
        quota = cls._load_quota(db, farm_id, for_update=True)
        used_parcels = cls._count_active_parcels(db, farm_id)
        used_area_ha = cls._sum_active_parcel_area_ha(db, farm_id)

        if used_parcels + len(parcel_areas_ha) > quota.max_parcels:
            raise AppError(
                status_code=422,
                code="quota_exceeded",
                message=(
                    f"Importing {len(parcel_areas_ha)} parcels would exceed farm parcel limit "
                    f"({used_parcels + len(parcel_areas_ha)}/{quota.max_parcels})."
                ),
                details={
                    "quota": "max_parcels",
                    "limit": quota.max_parcels,
                    "used": used_parcels,
                    "requested": len(parcel_areas_ha),
                },
            )

        for area_ha in parcel_areas_ha:
            if area_ha > quota.max_parcel_area_ha:
                raise AppError(
                    status_code=422,
                    code="quota_exceeded",
                    message=(
                        f"Parcel area ({area_ha:.2f} ha) exceeds single-parcel limit "
                        f"({quota.max_parcel_area_ha:.2f} ha)."
                    ),
                    details={
                        "quota": "max_parcel_area_ha",
                        "limit": quota.max_parcel_area_ha,
                        "requested": area_ha,
                    },
                )

        batch_total_area = sum(parcel_areas_ha)
        projected_area = used_area_ha + batch_total_area
        if projected_area > quota.max_total_area_ha:
            raise AppError(
                status_code=422,
                code="quota_exceeded",
                message=(
                    f"Total farm area ({projected_area:.2f} ha) would exceed limit "
                    f"({quota.max_total_area_ha:.2f} ha)."
                ),
                details={
                    "quota": "max_total_area_ha",
                    "limit": quota.max_total_area_ha,
                    "used": used_area_ha,
                    "requested": batch_total_area,
                },
            )

    @classmethod
    def assert_stac_job_quota(cls, db: Session, farm_id: uuid.UUID) -> None:
        """Enforce 24-hour rolling Sentinel-2 STAC job cap."""
        quota = cls._load_quota(db, farm_id, for_update=True)
        used_jobs = cls._count_daily_stac_jobs(db, farm_id)
        if used_jobs >= quota.max_daily_stac_jobs:
            raise AppError(
                status_code=429,
                code="rate_limited",
                message=(
                    f"Daily Sentinel-2 sync limit reached "
                    f"({used_jobs}/{quota.max_daily_stac_jobs} jobs in the past 24 hours)."
                ),
                details={
                    "quota": "max_daily_stac_jobs",
                    "limit": quota.max_daily_stac_jobs,
                    "used": used_jobs,
                },
            )

    @classmethod
    def assert_storage_quota(
        cls,
        db: Session,
        farm_id: uuid.UUID,
        additional_mb: float,
        *,
        current_storage_mb: float | None = None,
    ) -> None:
        """Enforce per-farm object storage ceiling in megabytes."""
        if additional_mb < 0:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message="Requested storage increment must be non-negative.",
            )

        quota = cls._load_quota(db, farm_id, for_update=True)
        used_mb = (
            current_storage_mb
            if current_storage_mb is not None
            else cls._sum_storage_mb(db, farm_id)
        )
        projected_mb = used_mb + additional_mb
        if projected_mb > float(quota.max_storage_mb):
            raise AppError(
                status_code=422,
                code="quota_exceeded",
                message=(
                    f"Farm storage quota exceeded ({projected_mb:.2f}/{quota.max_storage_mb} MB)."
                ),
                details={
                    "quota": "max_storage_mb",
                    "limit": quota.max_storage_mb,
                    "used": used_mb,
                    "requested_mb": additional_mb,
                },
            )
