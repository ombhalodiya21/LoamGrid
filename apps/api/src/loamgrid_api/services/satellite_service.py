# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.satellite import (
    IndexSummaryItem,
    RasterDeliveryDescriptor,
    SatelliteSceneDetailData,
    SatelliteSceneDetailResponse,
    SatelliteSceneItem,
    SatelliteSceneListData,
    SatelliteSceneListResponse,
    SpectralAnomaliesData,
    SpectralAnomaliesResponse,
    SpectralAnomalyItem,
    SpectralTimeseriesData,
    SpectralTimeseriesPoint,
    SpectralTimeseriesResponse,
)
from loamgrid_core.adapters.raster import RasterDeliveryAdapter
from loamgrid_core.models.infra import Job
from loamgrid_core.models.parcels import Parcel
from loamgrid_core.models.satellite import (
    IndexSummary,
    RasterAsset,
    RasterAssetKind,
    SatelliteScene,
    SatelliteSceneStatus,
    SpectralIndexCode,
)
from loamgrid_core.provenance import (
    DataKind,
    EpistemicBadge,
    ObservedTimeRange,
    ProvenanceEnvelope,
    UncertaintySpec,
)
from loamgrid_core.satellite.anomalies import (
    ANOMALY_INSPECTION_BOUNDARY_NOTE,
    SPECTRAL_ANOMALY_METHOD_VERSION,
    SpectralPassSnapshot,
    screen_spectral_anomalies,
)

COPERNICUS_ATTRIBUTION = (
    "Contains modified Copernicus Sentinel data [2026]. "
    "ESA/Copernicus do not endorse derivative outputs."
)

_INDEX_META: dict[SpectralIndexCode, tuple[int, str, str, str]] = {
    SpectralIndexCode.NDVI: (
        10,
        "native_10m",
        "ndvi-scl-v1.0.0",
        "Sentinel-2 L2A NDVI with SCL cloud/shadow masking",
    ),
    SpectralIndexCode.NDMI: (
        20,
        "bilinear",
        "ndmi-scl-v1.0.0",
        "Sentinel-2 L2A NDMI canopy water index (20 m SWIR) with SCL cloud/shadow masking",
    ),
    SpectralIndexCode.EVI: (
        10,
        "native_10m",
        "evi-scl-v1.0.0",
        "Sentinel-2 L2A EVI with PB 04.00+ reflectance scaling and SCL masking",
    ),
    SpectralIndexCode.NDRE: (
        20,
        "bilinear",
        "ndre-scl-v1.0.0",
        "Sentinel-2 L2A NDRE (20 m red-edge) with SCL cloud/shadow masking",
    ),
}


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _latest_satellite_job(db: Session, parcel_id: uuid.UUID) -> Job | None:
    return (
        db.execute(
            select(Job)
            .where(
                Job.resource_type == "parcel",
                Job.resource_id == parcel_id,
                Job.job_type == "enrichment.satellite_discovery",
            )
            .order_by(Job.created_at.desc(), Job.id.asc())
            .limit(1)
        )
        .scalars()
        .first()
    )


def _to_summary_item(row: IndexSummary) -> IndexSummaryItem:
    return IndexSummaryItem(
        index_code=row.index_code,
        native_resolution_m=int(row.native_resolution_m),
        resampling_method=row.resampling_method,
        method_version=row.method_version,
        valid_pixel_count=int(row.valid_pixel_count),
        valid_pixel_fraction=float(row.valid_pixel_fraction),
        mean_value=row.mean_value,
        median_value=row.median_value,
        std_value=row.std_value,
        min_value=row.min_value,
        max_value=row.max_value,
        p10_value=row.p10_value,
        p25_value=row.p25_value,
        p75_value=row.p75_value,
        p90_value=row.p90_value,
    )


def _scene_badge(status: SatelliteSceneStatus) -> EpistemicBadge:
    return EpistemicBadge.ESTIMATED if status == SatelliteSceneStatus.READY else EpistemicBadge.UNAVAILABLE


def _to_scene_item(
    scene: SatelliteScene,
    summaries: list[IndexSummary],
) -> SatelliteSceneItem:
    is_ready = scene.status == SatelliteSceneStatus.READY
    ordered_summaries = sorted(summaries, key=lambda s: s.index_code.value)
    return SatelliteSceneItem(
        id=scene.id,
        parcel_id=scene.parcel_id,
        farm_id=scene.farm_id,
        provider=scene.provider,
        collection=scene.collection,
        stac_item_id=scene.stac_item_id,
        acquired_at=_ensure_utc(scene.acquired_at),
        processing_baseline=scene.processing_baseline,
        stac_cloud_cover_pct=scene.stac_cloud_cover_pct,
        scl_mask_version=scene.scl_mask_version,
        scl_excluded_classes=[int(c) for c in (scene.scl_excluded_classes or [])],
        total_parcel_pixels=int(scene.total_parcel_pixels),
        valid_parcel_pixels=int(scene.valid_parcel_pixels),
        valid_pixel_fraction=float(scene.valid_pixel_fraction),
        cloud_shadow_fraction=float(scene.cloud_shadow_fraction),
        nodata_fraction=float(scene.nodata_fraction),
        min_valid_fraction_threshold=float(scene.min_valid_fraction_threshold),
        status=scene.status,
        epistemic_badge=_scene_badge(scene.status),
        unavailable_reason=scene.unavailable_reason,
        retrieved_at=_ensure_utc(scene.retrieved_at),
        is_stale_cache=bool(scene.is_stale_cache),
        summaries=[_to_summary_item(s) for s in ordered_summaries] if is_ready else [],
    )


def get_parcel_satellite_scenes(
    db: Session,
    *,
    parcel: Parcel,
    limit: int = 20,
    offset: int = 0,
) -> SatelliteSceneListResponse:
    """List Sentinel-2 L2A scenes for a parcel with SCL cloud gating and provenance."""
    total = int(
        db.execute(
            select(func.count(SatelliteScene.id)).where(SatelliteScene.parcel_id == parcel.id)
        ).scalar_one()
        or 0
    )

    scenes = list(
        db.execute(
            select(SatelliteScene)
            .where(SatelliteScene.parcel_id == parcel.id)
            .order_by(SatelliteScene.acquired_at.desc(), SatelliteScene.id.asc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )

    summaries_by_scene: dict[uuid.UUID, list[IndexSummary]] = {}
    if scenes:
        scene_ids = [s.id for s in scenes]
        summary_rows = list(
            db.execute(select(IndexSummary).where(IndexSummary.scene_id.in_(scene_ids)))
            .scalars()
            .all()
        )
        for row in summary_rows:
            summaries_by_scene.setdefault(row.scene_id, []).append(row)

    items = [_to_scene_item(scene, summaries_by_scene.get(scene.id, [])) for scene in scenes]
    latest_job = _latest_satellite_job(db, parcel.id)

    now_utc = datetime.now(UTC)
    ready_scenes = [s for s in items if s.status == SatelliteSceneStatus.READY]
    if ready_scenes:
        badge = EpistemicBadge.ESTIMATED
        source_id = ready_scenes[0].stac_item_id
        retrieved_at = ready_scenes[0].retrieved_at
    elif items:
        badge = EpistemicBadge.UNAVAILABLE
        source_id = items[0].stac_item_id
        retrieved_at = items[0].retrieved_at
    else:
        badge = EpistemicBadge.UNAVAILABLE
        source_id = f"sentinel-2-l2a:{parcel.id}"
        retrieved_at = now_utc

    observed_at: datetime | ObservedTimeRange
    if len(items) > 1:
        observed_at = ObservedTimeRange(
            start=min(s.acquired_at for s in items),
            end=max(s.acquired_at for s in items),
        )
    elif len(items) == 1:
        observed_at = items[0].acquired_at
    else:
        observed_at = now_utc

    provenance = ProvenanceEnvelope(
        data_kind=DataKind.SATELLITE_DERIVED,
        epistemic_badge=badge,
        source_name="Copernicus Sentinel-2 L2A (Microsoft Planetary Computer STAC)",
        source_identifier=source_id,
        source_citation=COPERNICUS_ATTRIBUTION,
        retrieved_at=retrieved_at,
        observed_at=observed_at,
        method_name="Sentinel-2 L2A Parcel Zonal Indices with SCL Cloud Masking",
        method_version="scl-mask-v1.0",
        spatial_resolution_m=10.0,
        resampling_method="bilinear_20m_to_10m_for_ndmi_ndre",
        uncertainty=UncertaintySpec(
            metric="valid_pixel_fraction",
            value=ready_scenes[0].valid_pixel_fraction if ready_scenes else None,
            unit="fraction",
            valid_pixel_fraction=items[0].valid_pixel_fraction if items else None,
            missing_days=None,
            notes=(
                "Scenes below valid_pixel_fraction threshold (0.50) are marked UNAVAILABLE without interpolation. "
                "NDMI (SWIR) and NDRE (red-edge) retain 20 m native spatial resolution."
            ),
        ),
        assumptions=[
            "SCL classes 0, 1, 3, 8, 9, 10, 11 excluded prior to zonal summaries.",
            "NDMI (B08 - B11)/(B08 + B11) is used for canopy water; NDWI is reserved for open water.",
        ],
        missing_inputs=[],
        advisory_boundary_note=(
            "Satellite spectral indices indicate relative canopy vigor and water status; "
            "they are not field measurements. Verify anomalies in-field."
        ),
    )

    return SatelliteSceneListResponse(
        data=SatelliteSceneListData(
            parcel_id=parcel.id,
            items=items,
            total=total,
            limit=limit,
            offset=offset,
            latest_job_status=latest_job.status if latest_job else None,
            latest_job_error_code=latest_job.error_code if latest_job else None,
        ),
        provenance=provenance,
    )


def get_parcel_satellite_scene_detail(
    db: Session,
    *,
    parcel: Parcel,
    scene_id: uuid.UUID,
    raster_adapter: RasterDeliveryAdapter,
) -> SatelliteSceneDetailResponse:
    """Return full scene summaries and RasterDeliveryAdapter overlay/COG descriptors."""
    scene = db.execute(
        select(SatelliteScene).where(
            SatelliteScene.id == scene_id,
            SatelliteScene.parcel_id == parcel.id,
        )
    ).scalar_one_or_none()
    if scene is None:
        raise AppError(status_code=404, code="not_found", message="Satellite scene not found.")

    summaries = list(
        db.execute(select(IndexSummary).where(IndexSummary.scene_id == scene.id))
        .scalars()
        .all()
    )
    scene_item = _to_scene_item(scene, summaries)

    delivery: dict[str, RasterDeliveryDescriptor] = {}
    if scene.status == SatelliteSceneStatus.READY:
        assets = list(
            db.execute(select(RasterAsset).where(RasterAsset.scene_id == scene.id))
            .scalars()
            .all()
        )
        by_key: dict[tuple[str, RasterAssetKind], RasterAsset] = {
            (a.index_code.value, a.asset_kind): a for a in assets
        }
        for code in ("ndvi", "ndmi", "evi", "ndre"):
            webp_asset = by_key.get((code, RasterAssetKind.OVERLAY_WEBP))
            cog_asset = by_key.get((code, RasterAssetKind.COG_FLOAT32))
            target_asset = (
                cog_asset if raster_adapter.mode == "titiler" and cog_asset is not None else webp_asset
            )
            if target_asset is None:
                continue

            bounds = [float(c) for c in target_asset.bounds_wgs84]
            if len(bounds) != 4:
                continue
            west, south, east, north = bounds
            layer_desc = raster_adapter.describe_layer(
                object_key=target_asset.object_key,
                bounds=(west, south, east, north),
                native_resolution_m=float(target_asset.native_resolution_m),
                resampling_method=target_asset.resampling_method,
                expires_in=900,
            )
            cog_download_url = (
                raster_adapter.storage_adapter.presign_get(cog_asset.object_key, expires_in=900)
                if cog_asset is not None
                else None
            )
            delivery[code] = RasterDeliveryDescriptor(
                index_code=SpectralIndexCode(code),
                mode=layer_desc.mode,
                overlay_url=layer_desc.url,
                bounds_wgs84=bounds,
                image_coordinates=[
                    [west, north],
                    [east, north],
                    [east, south],
                    [west, south],
                ],
                mime_type=layer_desc.mime_type,
                native_resolution_m=int(target_asset.native_resolution_m),
                resampling_method=target_asset.resampling_method,
                cog_download_url=cog_download_url,
                cog_byte_size=int(cog_asset.byte_size) if cog_asset is not None else None,
                color_ramp_version=webp_asset.color_ramp_version if webp_asset else None,
            )

    badge = _scene_badge(scene.status)
    provenance = ProvenanceEnvelope(
        data_kind=DataKind.SATELLITE_DERIVED,
        epistemic_badge=badge,
        source_name="Copernicus Sentinel-2 L2A (Microsoft Planetary Computer STAC)",
        source_identifier=scene.stac_item_id,
        source_citation=COPERNICUS_ATTRIBUTION,
        retrieved_at=_ensure_utc(scene.retrieved_at),
        observed_at=_ensure_utc(scene.acquired_at),
        method_name="Sentinel-2 L2A Parcel Zonal Indices & Clip Overlay",
        method_version=scene.scl_mask_version,
        spatial_resolution_m=10.0,
        resampling_method="bilinear_20m_to_10m_for_ndmi_ndre",
        uncertainty=UncertaintySpec(
            metric="valid_pixel_fraction",
            value=float(scene.valid_pixel_fraction),
            unit="fraction",
            valid_pixel_fraction=float(scene.valid_pixel_fraction),
            missing_days=None,
            notes=(
                scene.unavailable_reason
                if scene.status != SatelliteSceneStatus.READY
                else (
                    f"{int(scene.valid_parcel_pixels)}/{int(scene.total_parcel_pixels)} parcel pixels "
                    "valid after SCL cloud/shadow masking."
                )
            ),
        ),
        assumptions=[
            "SCL classes 0, 1, 3, 8, 9, 10, 11 excluded prior to raster encoding.",
            (
                "NDMI (20 m SWIR) and NDRE (20 m red-edge) bilinearly resampled to 10 m grid; "
                "resampling does not add 10 m detail."
            ),
        ],
        missing_inputs=[],
        advisory_boundary_note=(
            "No optical overlay produced due to cloud contamination."
            if scene.status != SatelliteSceneStatus.READY
            else "Remote-sensing overlay only; verify spatial patterns in-field before management actions."
        ),
    )

    return SatelliteSceneDetailResponse(
        data=SatelliteSceneDetailData(scene=scene_item, delivery=delivery),
        provenance=provenance,
    )


def get_parcel_spectral_timeseries(
    db: Session,
    *,
    parcel: Parcel,
    index_code: SpectralIndexCode,
    days: int = 120,
) -> SpectralTimeseriesResponse:
    """Return chronological index series including UNAVAILABLE cloud gaps (never interpolated)."""
    now_utc = datetime.now(UTC)
    cutoff = now_utc - timedelta(days=days)

    scenes = list(
        db.execute(
            select(SatelliteScene)
            .where(
                SatelliteScene.parcel_id == parcel.id,
                SatelliteScene.acquired_at >= cutoff,
            )
            .order_by(SatelliteScene.acquired_at.asc(), SatelliteScene.id.asc())
        )
        .scalars()
        .all()
    )

    summaries_by_scene: dict[uuid.UUID, IndexSummary] = {}
    if scenes:
        scene_ids = [s.id for s in scenes]
        summary_rows = list(
            db.execute(
                select(IndexSummary).where(
                    IndexSummary.scene_id.in_(scene_ids),
                    IndexSummary.index_code == index_code,
                )
            )
            .scalars()
            .all()
        )
        summaries_by_scene = {row.scene_id: row for row in summary_rows}

    points: list[SpectralTimeseriesPoint] = []
    ready_points = 0
    for scene in scenes:
        is_ready = scene.status == SatelliteSceneStatus.READY
        summary = summaries_by_scene.get(scene.id) if is_ready else None
        if is_ready and summary is not None:
            ready_points += 1
        points.append(
            SpectralTimeseriesPoint(
                scene_id=scene.id,
                stac_item_id=scene.stac_item_id,
                acquired_at=_ensure_utc(scene.acquired_at),
                status=scene.status,
                epistemic_badge=_scene_badge(scene.status),
                valid_pixel_fraction=float(scene.valid_pixel_fraction),
                cloud_shadow_fraction=float(scene.cloud_shadow_fraction),
                mean_value=summary.mean_value if summary else None,
                median_value=summary.median_value if summary else None,
                p10_value=summary.p10_value if summary else None,
                p90_value=summary.p90_value if summary else None,
                unavailable_reason=scene.unavailable_reason if not is_ready else None,
            )
        )

    native_res_m, resampling_method, method_version, method_name = _INDEX_META[index_code]
    observed_at: datetime | ObservedTimeRange
    if len(points) > 1:
        observed_at = ObservedTimeRange(start=points[0].acquired_at, end=points[-1].acquired_at)
    elif len(points) == 1:
        observed_at = points[0].acquired_at
    else:
        observed_at = now_utc

    provenance = ProvenanceEnvelope(
        data_kind=DataKind.SATELLITE_DERIVED,
        epistemic_badge=EpistemicBadge.ESTIMATED if ready_points > 0 else EpistemicBadge.UNAVAILABLE,
        source_name="Copernicus Sentinel-2 L2A (Microsoft Planetary Computer STAC)",
        source_identifier=f"sentinel-2-l2a:{parcel.id}:{index_code.value}",
        source_citation=COPERNICUS_ATTRIBUTION,
        retrieved_at=max((_ensure_utc(s.retrieved_at) for s in scenes), default=now_utc),
        observed_at=observed_at,
        method_name=method_name,
        method_version=method_version,
        spatial_resolution_m=float(native_res_m),
        resampling_method=None if resampling_method == "native_10m" else resampling_method,
        uncertainty=UncertaintySpec(
            metric="p10_p90_within_parcel_spread",
            value=None,
            unit="index_units",
            valid_pixel_fraction=(
                round(
                    sum(p.valid_pixel_fraction for p in points if p.status == SatelliteSceneStatus.READY)
                    / ready_points,
                    4,
                )
                if ready_points > 0
                else None
            ),
            missing_days=None,
            notes=(
                "Cloud-masked passes are emitted with null metrics so charts render honest gaps (connectNulls: false). "
                + (
                    f"{index_code.value.upper()} uses 20 m native bands bilinearly resampled to 10 m; "
                    "resampling does not add 10 m detail."
                    if native_res_m == 20
                    else "Computed from 10 m native Sentinel-2 surface reflectance bands."
                )
            ),
        ),
        assumptions=[
            "PB 04.00+ -1000 DN radiometric offset accounted for prior to index calculation.",
            "Cloud-masked scenes are never interpolated across time.",
        ],
        missing_inputs=[],
        advisory_boundary_note=(
            "Temporal spectral curves reflect remote-sensing canopy status, "
            "not direct field yield or soil moisture measurements."
        ),
    )

    return SpectralTimeseriesResponse(
        data=SpectralTimeseriesData(
            parcel_id=parcel.id,
            index_code=index_code,
            native_resolution_m=native_res_m,
            resampling_method=resampling_method,
            method_version=method_version,
            points=points,
        ),
        provenance=provenance,
    )


def get_parcel_spectral_anomalies(
    db: Session,
    *,
    parcel: Parcel,
) -> SpectralAnomaliesResponse:
    """Evaluate evidence-linked spectral shift screening over ready parcel passes."""
    scenes = list(
        db.execute(
            select(SatelliteScene)
            .where(SatelliteScene.parcel_id == parcel.id)
            .order_by(SatelliteScene.acquired_at.asc(), SatelliteScene.id.asc())
        )
        .scalars()
        .all()
    )

    summaries_by_scene: dict[uuid.UUID, list[IndexSummary]] = {}
    if scenes:
        scene_ids = [s.id for s in scenes]
        summary_rows = list(
            db.execute(select(IndexSummary).where(IndexSummary.scene_id.in_(scene_ids)))
            .scalars()
            .all()
        )
        for row in summary_rows:
            summaries_by_scene.setdefault(row.scene_id, []).append(row)

    snapshots: list[SpectralPassSnapshot] = []
    for scene in scenes:
        rows = summaries_by_scene.get(scene.id, [])
        means_by_index = {r.index_code.value: r.mean_value for r in rows}
        res_by_index = {r.index_code.value: int(r.native_resolution_m) for r in rows}
        snapshots.append(
            SpectralPassSnapshot(
                scene_id=scene.id,
                stac_item_id=scene.stac_item_id,
                acquired_at=_ensure_utc(scene.acquired_at),
                status=scene.status.value,
                valid_pixel_fraction=float(scene.valid_pixel_fraction),
                means_by_index=means_by_index,
                native_resolution_by_index=res_by_index,
            )
        )

    alerts_raw = screen_spectral_anomalies(snapshots)
    ready_scenes = [s for s in scenes if s.status == SatelliteSceneStatus.READY]
    now_utc = datetime.now(UTC)

    observed_at: datetime | ObservedTimeRange
    if len(ready_scenes) > 1:
        observed_at = ObservedTimeRange(
            start=_ensure_utc(ready_scenes[0].acquired_at),
            end=_ensure_utc(ready_scenes[-1].acquired_at),
        )
    elif len(ready_scenes) == 1:
        observed_at = _ensure_utc(ready_scenes[0].acquired_at)
    else:
        observed_at = now_utc

    alert_items = [
        SpectralAnomalyItem(
            rule_code=a.rule_code,
            index_code=a.index_code,
            severity=a.severity,
            title=a.title,
            reason=a.reason,
            advisory_boundary_note=a.advisory_boundary_note,
            current_scene_id=a.current_scene_id,
            previous_scene_id=a.previous_scene_id,
            current_stac_item_id=a.current_stac_item_id,
            previous_stac_item_id=a.previous_stac_item_id,
            current_acquired_at=a.current_acquired_at,
            previous_acquired_at=a.previous_acquired_at,
            current_valid_pixel_fraction=a.current_valid_pixel_fraction,
            previous_valid_pixel_fraction=a.previous_valid_pixel_fraction,
            previous_value=a.previous_value,
            current_value=a.current_value,
            delta_value=a.delta_value,
            threshold_triggered=a.threshold_triggered,
            native_resolution_m=a.native_resolution_m,
            days_between_passes=a.days_between_passes,
            method_version=a.method_version,
        )
        for a in alerts_raw
    ]

    provenance = ProvenanceEnvelope(
        data_kind=DataKind.SATELLITE_DERIVED,
        epistemic_badge=EpistemicBadge.PROVISIONAL,
        source_name="LoamGrid Spectral Change Screening (Copernicus Sentinel-2 L2A)",
        source_identifier=(
            alert_items[0].current_stac_item_id
            if alert_items
            else (ready_scenes[-1].stac_item_id if ready_scenes else f"sentinel-2-l2a:{parcel.id}")
        ),
        source_citation=COPERNICUS_ATTRIBUTION,
        retrieved_at=max((_ensure_utc(s.retrieved_at) for s in scenes), default=now_utc),
        observed_at=observed_at,
        method_name="Consecutive Valid Sentinel-2 Pass Drop Screening",
        method_version=SPECTRAL_ANOMALY_METHOD_VERSION,
        spatial_resolution_m=20.0,
        resampling_method="bilinear",
        uncertainty=UncertaintySpec(
            metric="valid_pixel_fraction",
            value=(
                min(a.current_valid_pixel_fraction for a in alert_items)
                if alert_items
                else None
            ),
            unit="fraction",
            valid_pixel_fraction=(
                ready_scenes[-1].valid_pixel_fraction if ready_scenes else None
            ),
            missing_days=None,
            notes=(
                "Evaluated strictly across consecutive SCL-ready passes within 45 days; "
                "cloud-blocked scenes are skipped without triggering false alerts."
            ),
        ),
        assumptions=[
            (
                "Uncalibrated regional thresholds: NDMI <= -0.08 (elevated <= -0.15), "
                "NDVI <= -0.10 (elevated <= -0.18), NDRE <= -0.08."
            ),
        ],
        missing_inputs=[],
        advisory_boundary_note=ANOMALY_INSPECTION_BOUNDARY_NOTE,
    )

    return SpectralAnomaliesResponse(
        data=SpectralAnomaliesData(
            parcel_id=parcel.id,
            evaluated_ready_scenes=len(ready_scenes),
            alerts=alert_items,
        ),
        provenance=provenance,
    )
