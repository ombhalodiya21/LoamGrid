# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hashlib
import io
import logging
import re
import struct
import uuid
import zipfile
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from geoalchemy2 import WKBElement
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from loamgrid_core.agromet.fao56 import DEFAULT_ROOT_ZONE_TAW_MM
from loamgrid_core.agromet.series import select_best_daily_series
from loamgrid_core.analytics.rollups import recompute_season_rollups
from loamgrid_core.exports import (
    ALL_EXPORT_DOMAINS,
    EXPORT_METHOD_VERSION,
    EXPORT_SCHEMA_VERSION,
    ExportAdvisoryRecord,
    ExportApplicationLogRecord,
    ExportCostEntryRecord,
    ExportDatasetBundle,
    ExportDeviceGeoRecord,
    ExportFarmFeatureRecord,
    ExportFieldEventRecord,
    ExportHarvestRecord,
    ExportParcelCalibrationRecord,
    ExportParcelRecord,
    ExportSatelliteIndexRecord,
    ExportSeasonRecord,
    ExportSeasonRollupRecord,
    ExportSensorReadingRecord,
    ExportSoilEstimateRecord,
    ExportSoilLabRecord,
    ExportWaterBalanceRecord,
    ExportWeatherDailyRecord,
    build_provenance_manifest,
    serialize_csv_zip_bundle,
    serialize_geojson_bundle,
    serialize_json_bundle,
)
from loamgrid_core.models.advisories import Advisory
from loamgrid_core.models.analytics import SeasonRollup
from loamgrid_core.models.exports import ExportFormat, ExportStatus, ResearchExport
from loamgrid_core.models.farms import Farm, FarmQuota
from loamgrid_core.models.infra import Job
from loamgrid_core.models.operations import (
    ApplicationLog,
    CostEntry,
    HarvestRecord,
    InputCatalogItem,
    InventoryLot,
)
from loamgrid_core.models.parcels import (
    CropPreset,
    FarmFeature,
    Parcel,
    Season,
    SeasonStatus,
)
from loamgrid_core.models.research import ParcelCalibration
from loamgrid_core.models.satellite import (
    IndexSummary,
    RasterAsset,
    SatelliteScene,
    SatelliteSceneStatus,
)
from loamgrid_core.models.scouting import Attachment, AttachmentStatus, FieldEvent
from loamgrid_core.models.soil import (
    SoilEstimate,
    SoilLabResult,
    SoilPropertyCode,
    SoilSample,
)
from loamgrid_core.models.telemetry import Device, SensorDataKind, SensorReading
from loamgrid_core.models.weather import (
    WaterBalance,
    WeatherDataKind,
    WeatherGranularity,
    WeatherRecord,
)
from loamgrid_core.operations.calibration_bridge import calibration_row_to_config
from loamgrid_core.provenance import EpistemicBadge

if TYPE_CHECKING:
    from loamgrid_worker.runner import WorkerContext

logger = logging.getLogger(__name__)

_WKT_POINT_RE = re.compile(
    r"^\s*(?:SRID=\d+;)?\s*POINT\s*\(\s*([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s+"
    r"([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s*\)\s*$",
    re.IGNORECASE,
)


def _format_utc(dt: datetime | None) -> str:
    if dt is None:
        return datetime.now(UTC).isoformat().replace("+00:00", "Z")
    utc_dt = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return utc_dt.isoformat().replace("+00:00", "Z")


def _read_wkb_point(raw: bytes, offset: int, endian: str) -> tuple[list[float], int]:
    lon, lat = struct.unpack_from(f"{endian}dd", raw, offset)
    return [float(lon), float(lat)], offset + 16


def _read_wkb_ring(raw: bytes, offset: int, endian: str) -> tuple[list[list[float]], int]:
    (num_pts,) = struct.unpack_from(f"{endian}I", raw, offset)
    offset += 4
    pts: list[list[float]] = []
    for _ in range(num_pts):
        pt, offset = _read_wkb_point(raw, offset, endian)
        pts.append(pt)
    return pts, offset


def _decode_wkb_geojson(raw: bytes) -> dict[str, Any]:
    if len(raw) < 5:
        raise ValueError("WKB buffer too short.")
    endian = "<" if raw[0] == 1 else ">"
    (raw_type,) = struct.unpack_from(f"{endian}I", raw, 1)
    has_srid = bool(raw_type & 0x20000000)
    geom_type = raw_type & 0xFF
    offset = 9 if has_srid else 5

    if geom_type == 1:
        coords, _ = _read_wkb_point(raw, offset, endian)
        return {"type": "Point", "coordinates": coords}
    if geom_type == 2:
        pts, _ = _read_wkb_ring(raw, offset, endian)
        return {"type": "LineString", "coordinates": pts}
    if geom_type == 3:
        (num_rings,) = struct.unpack_from(f"{endian}I", raw, offset)
        offset += 4
        rings: list[list[list[float]]] = []
        for _ in range(num_rings):
            ring, offset = _read_wkb_ring(raw, offset, endian)
            rings.append(ring)
        return {"type": "Polygon", "coordinates": rings}
    raise ValueError(f"Unsupported WKB geometry type code: {geom_type}")


def _parse_wkt_pair(token: str) -> list[float]:
    parts = token.strip().split()
    if len(parts) < 2:
        raise ValueError(f"Invalid WKT coordinate: {token!r}")
    return [float(parts[0]), float(parts[1])]


def _decode_geometry(element: WKBElement | str | object) -> dict[str, Any]:
    if isinstance(element, WKBElement):
        data = element.data
        if isinstance(data, (bytes, bytearray, memoryview)):
            return _decode_wkb_geojson(bytes(data))
        if isinstance(data, str):
            try:
                return _decode_wkb_geojson(bytes.fromhex(data))
            except ValueError:
                element = data
    if isinstance(element, (bytes, bytearray, memoryview)):
        return _decode_wkb_geojson(bytes(element))

    cleaned = str(element).strip()
    if cleaned.upper().startswith("SRID="):
        _, _, cleaned = cleaned.partition(";")
        cleaned = cleaned.strip()

    pt_match = _WKT_POINT_RE.match(cleaned)
    if pt_match:
        return {
            "type": "Point",
            "coordinates": [float(pt_match.group(1)), float(pt_match.group(2))],
        }
    upper = cleaned.upper()
    if upper.startswith("LINESTRING"):
        inner = cleaned[cleaned.find("(") + 1 : cleaned.rfind(")")]
        return {
            "type": "LineString",
            "coordinates": [_parse_wkt_pair(part) for part in inner.split(",") if part.strip()],
        }
    if upper.startswith("POLYGON"):
        inner = cleaned[cleaned.find("((") + 2 : cleaned.rfind("))")]
        raw_rings = inner.split("),(")
        rings: list[list[list[float]]] = []
        for raw_ring in raw_rings:
            ring_clean = raw_ring.strip().lstrip("(").rstrip(")")
            rings.append(
                [_parse_wkt_pair(part) for part in ring_clean.split(",") if part.strip()]
            )
        return {"type": "Polygon", "coordinates": rings}
    raise ValueError(f"Unsupported geometry format: {type(element).__name__}")


def _bbox_from_polygon(boundary_geojson: dict[str, Any], lon: float, lat: float) -> list[float]:
    coords = boundary_geojson.get("coordinates")
    if isinstance(coords, list) and coords and isinstance(coords[0], list):
        xs = [float(pt[0]) for pt in coords[0] if isinstance(pt, (list, tuple)) and len(pt) >= 2]
        ys = [float(pt[1]) for pt in coords[0] if isinstance(pt, (list, tuple)) and len(pt) >= 2]
        if xs and ys:
            return [min(xs), min(ys), max(xs), max(ys)]
    return [lon, lat, lon, lat]


def _parse_iso_date(raw: object) -> date | None:
    if raw is None:
        return None
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    s = str(raw).strip()
    if not s:
        return None
    return date.fromisoformat(s)


def _weather_badge(kind: WeatherDataKind) -> str:
    if kind == WeatherDataKind.OBSERVED:
        return EpistemicBadge.MEASURED.value
    return EpistemicBadge.ESTIMATED.value


class ExportSizeExceededError(RuntimeError):
    """Raised when a domain query exceeds EXPORT_MAX_ROWS_PER_DOMAIN."""


def _fail_export(
    session: Session,
    export_id: uuid.UUID,
    *,
    error_code: str,
    error_message: str,
) -> None:
    row = session.get(ResearchExport, export_id)
    if row is not None and row.archived_at is None:
        row.status = ExportStatus.FAILED
        row.error_code = error_code[:64]
        row.error_message = error_message[:240]
        session.commit()


def _uncompressed_size_bytes(raw_bytes: bytes, fmt: ExportFormat) -> int:
    if fmt != ExportFormat.CSV:
        return len(raw_bytes)
    total = 0
    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
        for info in zf.infolist():
            total += int(info.file_size)
    return max(total, len(raw_bytes))


def _query_bundle_and_manifest(
    session: Session,
    *,
    export_row: ResearchExport,
    farm: Farm,
    max_parcels: int,
    max_rows_per_domain: int,
    now: datetime,
) -> tuple[ExportDatasetBundle, dict[str, Any], dict[str, int]]:
    filters = dict(export_row.filters_json or {})
    requested_domains = [
        d for d in (export_row.domains_json or []) if d in ALL_EXPORT_DOMAINS
    ]
    domain_set = set(requested_domains)
    include_farm_features = bool(filters.get("include_farm_features", True))
    include_simulated = bool(filters.get("include_simulated_telemetry", False))

    start_date = _parse_iso_date(filters.get("start_date"))
    end_date = _parse_iso_date(filters.get("end_date"))
    start_dt = (
        datetime(start_date.year, start_date.month, start_date.day, tzinfo=UTC)
        if start_date is not None
        else None
    )
    end_dt_exclusive = (
        datetime(end_date.year, end_date.month, end_date.day, tzinfo=UTC) + timedelta(days=1)
        if end_date is not None
        else None
    )

    raw_parcel_ids = filters.get("parcel_ids") or []
    parcel_uuids = [uuid.UUID(str(pid)) for pid in raw_parcel_ids]

    parcel_stmt = (
        select(Parcel)
        .where(Parcel.farm_id == farm.id, Parcel.archived_at.is_(None))
        .order_by(Parcel.parcel_code.asc(), Parcel.created_at.asc())
    )
    parcel_stmt = (
        parcel_stmt.where(Parcel.id.in_(parcel_uuids))
        if parcel_uuids
        else parcel_stmt.limit(max_parcels)
    )

    parcels = list(session.execute(parcel_stmt).scalars().all())
    parcel_ids = [p.id for p in parcels]
    parcel_code_by_id = {p.id: p.parcel_code for p in parcels}
    parcel_name_by_id = {p.id: p.name for p in parcels}

    # Seasons + presets (also used for parcel active_season summary)
    all_seasons: list[Season] = []
    if parcel_ids:
        all_seasons = list(
            session.execute(
                select(Season)
                .where(
                    Season.farm_id == farm.id,
                    Season.archived_at.is_(None),
                    Season.parcel_id.in_(parcel_ids),
                )
                .order_by(Season.season_year.desc(), Season.created_at.desc())
            )
            .scalars()
            .all()
        )
    preset_ids = {s.crop_preset_id for s in all_seasons if s.crop_preset_id is not None}
    presets_by_id = (
        {
            cp.id: cp
            for cp in session.execute(select(CropPreset).where(CropPreset.id.in_(preset_ids)))
            .scalars()
            .all()
        }
        if preset_ids
        else {}
    )

    active_season_by_parcel: dict[uuid.UUID, dict[str, Any]] = {}
    for s in all_seasons:
        if s.parcel_id not in active_season_by_parcel and s.status == SeasonStatus.ACTIVE:
            preset = presets_by_id.get(s.crop_preset_id) if s.crop_preset_id else None
            active_season_by_parcel[s.parcel_id] = {
                "season_id": str(s.id),
                "season_year": s.season_year,
                "crop_name": s.crop_name,
                "variety": s.variety,
                "crop_preset_slug": preset.slug if preset else None,
                "sowing_date": s.sowing_date.isoformat() if s.sowing_date else None,
                "status": s.status.value,
            }

    # Satellite scenes + summaries (also feeds parcel latest_ready_satellite_summary)
    sat_scenes: list[SatelliteScene] = []
    summaries_by_scene: dict[uuid.UUID, list[IndexSummary]] = defaultdict(list)
    if parcel_ids and ("satellite_indices" in domain_set or "parcels" in domain_set):
        sat_stmt = (
            select(SatelliteScene)
            .where(SatelliteScene.farm_id == farm.id, SatelliteScene.parcel_id.in_(parcel_ids))
            .order_by(SatelliteScene.acquired_at.desc())
        )
        if start_dt is not None:
            sat_stmt = sat_stmt.where(SatelliteScene.acquired_at >= start_dt)
        if end_dt_exclusive is not None:
            sat_stmt = sat_stmt.where(SatelliteScene.acquired_at < end_dt_exclusive)
        sat_scenes = list(session.execute(sat_stmt).scalars().all())
        if sat_scenes:
            scene_ids = [sc.id for sc in sat_scenes]
            all_summaries = list(
                session.execute(
                    select(IndexSummary)
                    .where(IndexSummary.scene_id.in_(scene_ids))
                    .order_by(IndexSummary.index_code.asc())
                )
                .scalars()
                .all()
            )
            for summ in all_summaries:
                summaries_by_scene[summ.scene_id].append(summ)

    latest_ready_sat_by_parcel: dict[uuid.UUID, dict[str, Any]] = {}
    for sc in sat_scenes:
        if sc.status == SatelliteSceneStatus.READY and sc.parcel_id not in latest_ready_sat_by_parcel:
            sc_sums = summaries_by_scene.get(sc.id, [])
            latest_ready_sat_by_parcel[sc.parcel_id] = {
                "stac_item_id": sc.stac_item_id,
                "acquired_at_utc": _format_utc(sc.acquired_at),
                "valid_pixel_fraction": sc.valid_pixel_fraction,
                "epistemic_badge": EpistemicBadge.ESTIMATED.value,
                "indices": {
                    item.index_code.value: item.mean_value for item in sc_sums
                },
            }

    # Soil baseline + lab sample counts (strictly separated)
    soil_estimates_rows: list[SoilEstimate] = []
    if parcel_ids and ("soil_estimates" in domain_set or "parcels" in domain_set):
        soil_estimates_rows = list(
            session.execute(
                select(SoilEstimate)
                .where(
                    SoilEstimate.farm_id == farm.id,
                    SoilEstimate.parcel_id.in_(parcel_ids),
                )
                .order_by(
                    SoilEstimate.parcel_id.asc(),
                    SoilEstimate.property_code.asc(),
                    SoilEstimate.depth_top_cm.asc(),
                )
            )
            .scalars()
            .all()
        )
    soil_baseline_by_parcel: dict[uuid.UUID, dict[str, Any]] = {}
    for se in soil_estimates_rows:
        if (
            se.property_code == SoilPropertyCode.SOC
            and se.depth_top_cm == 0
            and se.parcel_id not in soil_baseline_by_parcel
        ):
            soil_baseline_by_parcel[se.parcel_id] = {
                "provider": "ISRIC SoilGrids v2.0",
                "spatial_resolution_m": se.spatial_resolution_m,
                "depth_label": se.depth_label.value,
                "soc_mean_g_kg": se.mean_value,
                "soc_q05_g_kg": se.q05_value,
                "soc_q95_g_kg": se.q95_value,
                "data_kind": "global_model",
                "epistemic_badge": EpistemicBadge.ESTIMATED.value,
            }

    lab_samples: list[SoilSample] = []
    if parcel_ids:
        lab_sample_stmt = (
            select(SoilSample)
            .where(
                SoilSample.farm_id == farm.id,
                SoilSample.archived_at.is_(None),
                SoilSample.parcel_id.in_(parcel_ids),
            )
            .order_by(SoilSample.sampled_at.desc(), SoilSample.sample_code.asc())
        )
        if start_date is not None:
            lab_sample_stmt = lab_sample_stmt.where(SoilSample.sampled_at >= start_date)
        if end_date is not None:
            lab_sample_stmt = lab_sample_stmt.where(SoilSample.sampled_at <= end_date)
        lab_samples = list(session.execute(lab_sample_stmt).scalars().all())
    lab_count_by_parcel: dict[uuid.UUID, int] = defaultdict(int)
    for smp in lab_samples:
        lab_count_by_parcel[smp.parcel_id] += 1

    # Active parcel calibrations (attached onto GeoJSON parcel features and water_balance manifest)
    all_calibrations: list[ParcelCalibration] = []
    active_cal_by_parcel: dict[uuid.UUID, dict[str, Any]] = {}
    if parcel_ids and (
        "parcel_calibrations" in domain_set
        or "parcels" in domain_set
        or "water_balance" in domain_set
    ):
        all_calibrations = list(
            session.execute(
                select(ParcelCalibration)
                .where(
                    ParcelCalibration.farm_id == farm.id,
                    ParcelCalibration.parcel_id.in_(parcel_ids),
                    ParcelCalibration.archived_at.is_(None),
                )
                .order_by(ParcelCalibration.created_at.desc())
                .limit(max_rows_per_domain + 1)
            )
            .scalars()
            .all()
        )
        if len(all_calibrations) > max_rows_per_domain:
            raise ExportSizeExceededError(
                f"parcel_calibrations domain exceeds maximum {max_rows_per_domain} rows per export."
            )
        for cal in all_calibrations:
            if cal.is_active and cal.parcel_id not in active_cal_by_parcel:
                active_cal_by_parcel[cal.parcel_id] = {
                    "calibration_id": str(cal.id),
                    "season_id": str(cal.season_id) if cal.season_id else None,
                    "calibration_source": cal.calibration_source.value,
                    "taw_mm": cal.taw_mm,
                    "root_depth_m": cal.root_depth_m,
                    "kc_ini_override": cal.kc_ini_override,
                    "kc_mid_override": cal.kc_mid_override,
                    "kc_end_override": cal.kc_end_override,
                }

    # Parcel records
    parcel_records: list[ExportParcelRecord] = []
    for p in parcels:
        boundary_geojson = _decode_geometry(p.boundary)
        centroid_geojson = _decode_geometry(p.centroid)
        centroid_coords = centroid_geojson.get("coordinates", [0.0, 0.0])
        lon = float(centroid_coords[0])
        lat = float(centroid_coords[1])
        bbox = _bbox_from_polygon(boundary_geojson, lon, lat)
        parcel_records.append(
            ExportParcelRecord(
                id=str(p.id),
                parcel_code=p.parcel_code,
                name=p.name,
                boundary_geojson=boundary_geojson,
                centroid_lon=lon,
                centroid_lat=lat,
                bbox=bbox,
                label_point={"longitude": lon, "latitude": lat},
                area_ha=float(p.area_ha),
                perimeter_m=float(p.perimeter_m),
                perimeter_crs_epsg=int(p.perimeter_crs_epsg),
                area_method="PostGIS GEOGRAPHY geodesic",
                status=p.status.value,
                notes=p.notes,
                active_season_summary=active_season_by_parcel.get(p.id),
                latest_ready_satellite_summary=latest_ready_sat_by_parcel.get(p.id),
                soil_baseline_summary=soil_baseline_by_parcel.get(p.id),
                lab_sample_count=lab_count_by_parcel.get(p.id, 0),
                created_at_utc=_format_utc(p.created_at),
                updated_at_utc=_format_utc(p.updated_at),
                active_calibration=active_cal_by_parcel.get(p.id),
            )
        )

    # Farm features
    feature_records: list[ExportFarmFeatureRecord] = []
    if include_farm_features:
        farm_features = list(
            session.execute(
                select(FarmFeature)
                .where(FarmFeature.farm_id == farm.id, FarmFeature.archived_at.is_(None))
                .order_by(FarmFeature.created_at.asc())
            )
            .scalars()
            .all()
        )
        for ff in farm_features:
            feature_records.append(
                ExportFarmFeatureRecord(
                    id=str(ff.id),
                    name=ff.name,
                    category=ff.category.value,
                    geometry_type=ff.geometry_type.value,
                    geometry_geojson=_decode_geometry(ff.geometry),
                    notes=ff.notes,
                    created_at_utc=_format_utc(ff.created_at),
                )
            )

    # Seasons
    season_records: list[ExportSeasonRecord] = []
    if "seasons" in domain_set:
        for s in all_seasons:
            preset = presets_by_id.get(s.crop_preset_id) if s.crop_preset_id else None
            season_records.append(
                ExportSeasonRecord(
                    id=str(s.id),
                    parcel_id=str(s.parcel_id),
                    parcel_code=parcel_code_by_id.get(s.parcel_id, ""),
                    season_year=int(s.season_year),
                    crop_name=s.crop_name,
                    variety=s.variety,
                    crop_preset_slug=preset.slug if preset else None,
                    sowing_date=s.sowing_date.isoformat() if s.sowing_date else None,
                    expected_harvest_date=(
                        s.expected_harvest_date.isoformat() if s.expected_harvest_date else None
                    ),
                    irrigation_method=s.irrigation_method.value,
                    status=s.status.value,
                    notes=s.notes,
                    source_citation=(
                        preset.source_citation
                        if preset
                        else "Farm-entered crop rotation record"
                    ),
                    created_at_utc=_format_utc(s.created_at),
                )
            )

    # Weather Daily (canonical select_best_daily_series per parcel)
    weather_records_out: list[ExportWeatherDailyRecord] = []
    weather_sources: set[str] = set()
    if "weather_daily" in domain_set and parcel_ids:
        w_stmt = (
            select(WeatherRecord)
            .where(
                WeatherRecord.farm_id == farm.id,
                WeatherRecord.parcel_id.in_(parcel_ids),
                WeatherRecord.granularity == WeatherGranularity.DAILY,
            )
            .order_by(
                WeatherRecord.parcel_id.asc(),
                WeatherRecord.local_date.asc(),
                WeatherRecord.retrieved_at.desc(),
            )
            .limit(max_rows_per_domain + 1)
        )
        if start_date is not None:
            w_stmt = w_stmt.where(WeatherRecord.local_date >= start_date)
        if end_date is not None:
            w_stmt = w_stmt.where(WeatherRecord.local_date <= end_date)
        raw_weather = list(session.execute(w_stmt).scalars().all())
        if len(raw_weather) > max_rows_per_domain:
            raise ExportSizeExceededError(
                f"Weather daily domain exceeds maximum {max_rows_per_domain} rows per export."
            )
        by_parcel_weather: dict[uuid.UUID, list[WeatherRecord]] = defaultdict(list)
        for wr in raw_weather:
            by_parcel_weather[wr.parcel_id].append(wr)
        for pid in parcel_ids:
            best_series = select_best_daily_series(by_parcel_weather.get(pid, []))
            for wr in best_series:
                weather_sources.add(wr.source_identifier)
                weather_records_out.append(
                    ExportWeatherDailyRecord(
                        parcel_id=str(wr.parcel_id),
                        parcel_code=parcel_code_by_id.get(wr.parcel_id, ""),
                        local_date=wr.local_date.isoformat(),
                        timezone_name=wr.timezone_name,
                        provider=wr.provider,
                        data_kind=wr.data_kind.value,
                        epistemic_badge=_weather_badge(wr.data_kind),
                        elevation_m=wr.elevation_m,
                        temp_c=wr.temp_c,
                        tmin_c=wr.tmin_c,
                        tmax_c=wr.tmax_c,
                        rh_pct=wr.rh_pct,
                        rh_min_pct=wr.rh_min_pct,
                        rh_max_pct=wr.rh_max_pct,
                        precip_mm=wr.precip_mm,
                        precip_prob_pct=wr.precip_prob_pct,
                        wind_10m_ms=wr.wind_10m_ms,
                        wind_2m_ms=wr.wind_2m_ms,
                        solar_rad_mj_m2=wr.solar_rad_mj_m2,
                        source_identifier=wr.source_identifier,
                        observed_at_utc=_format_utc(wr.observed_at),
                        retrieved_at_utc=_format_utc(wr.retrieved_at),
                        is_stale_cache=bool(wr.is_stale_cache),
                    )
                )

    # Water balance
    water_records_out: list[ExportWaterBalanceRecord] = []
    water_sources: set[str] = set()
    wb_rows: list[WaterBalance] = []
    if "water_balance" in domain_set and parcel_ids:
        wb_stmt = (
            select(WaterBalance)
            .where(WaterBalance.farm_id == farm.id, WaterBalance.parcel_id.in_(parcel_ids))
            .order_by(WaterBalance.parcel_id.asc(), WaterBalance.balance_date.asc())
        )
        if start_date is not None:
            wb_stmt = wb_stmt.where(WaterBalance.balance_date >= start_date)
        if end_date is not None:
            wb_stmt = wb_stmt.where(WaterBalance.balance_date <= end_date)
        wb_stmt = wb_stmt.limit(max_rows_per_domain + 1)
        wb_rows = list(session.execute(wb_stmt).scalars().all())
        if len(wb_rows) > max_rows_per_domain:
            raise ExportSizeExceededError(
                f"Water balance domain exceeds maximum {max_rows_per_domain} rows per export."
            )
        for wb in wb_rows:
            water_sources.add(wb.weather_provider)
            water_records_out.append(
                ExportWaterBalanceRecord(
                    parcel_id=str(wb.parcel_id),
                    parcel_code=parcel_code_by_id.get(wb.parcel_id, ""),
                    season_id=str(wb.season_id),
                    balance_date=wb.balance_date.isoformat(),
                    weather_data_kind=wb.weather_data_kind.value,
                    weather_provider=wb.weather_provider,
                    et0_mm=wb.et0_mm,
                    kc=wb.kc,
                    etc_mm=wb.etc_mm,
                    crop_stage=wb.crop_stage,
                    precip_mm=wb.precip_mm,
                    effective_precip_mm=wb.effective_precip_mm,
                    irrigation_mm=float(wb.irrigation_mm),
                    daily_balance_mm=wb.daily_balance_mm,
                    cumulative_deficit_mm=wb.cumulative_deficit_mm,
                    gdd_daily=wb.gdd_daily,
                    gdd_cumulative=wb.gdd_cumulative,
                    status=wb.status.value,
                    missing_inputs=list(wb.missing_inputs or []),
                    method_version=wb.method_version,
                    assumptions=list(wb.assumptions_json or []),
                    computed_at_utc=_format_utc(wb.computed_at),
                )
            )

    # Soil estimates (modeled 250m)
    soil_est_out: list[ExportSoilEstimateRecord] = []
    soil_est_sources: set[str] = set()
    if "soil_estimates" in domain_set:
        for se in soil_estimates_rows:
            soil_est_sources.add(se.source_identifier)
            soil_est_out.append(
                ExportSoilEstimateRecord(
                    parcel_id=str(se.parcel_id),
                    parcel_code=parcel_code_by_id.get(se.parcel_id, ""),
                    provider=se.provider,
                    provider_version=se.provider_version,
                    spatial_cell_key=se.spatial_cell_key,
                    query_lon=float(se.query_lon),
                    query_lat=float(se.query_lat),
                    spatial_resolution_m=int(se.spatial_resolution_m),
                    property_code=se.property_code.value,
                    depth_label=se.depth_label.value,
                    depth_top_cm=int(se.depth_top_cm),
                    depth_bottom_cm=int(se.depth_bottom_cm),
                    mean_value=se.mean_value,
                    q05_value=se.q05_value,
                    q50_value=se.q50_value,
                    q95_value=se.q95_value,
                    uncertainty_value=se.uncertainty_value,
                    unit=se.unit,
                    mapped_unit=se.mapped_unit,
                    conversion_factor=float(se.conversion_factor),
                    status=se.status.value,
                    source_identifier=se.source_identifier,
                    retrieved_at_utc=_format_utc(se.retrieved_at),
                    is_stale_cache=bool(se.is_stale_cache),
                )
            )

    # Soil lab measured
    soil_lab_out: list[ExportSoilLabRecord] = []
    soil_lab_sources: set[str] = set()
    if "soil_lab" in domain_set and lab_samples:
        sample_ids = [smp.id for smp in lab_samples]
        results_by_sample: dict[uuid.UUID, list[SoilLabResult]] = defaultdict(list)
        for res_row in (
            session.execute(
                select(SoilLabResult)
                .where(SoilLabResult.sample_id.in_(sample_ids))
                .order_by(SoilLabResult.analyte_code.asc())
            )
            .scalars()
            .all()
        ):
            results_by_sample[res_row.sample_id].append(res_row)

        for smp in lab_samples:
            pt = _decode_geometry(smp.location)
            coords = pt.get("coordinates", [0.0, 0.0])
            lon = float(coords[0])
            lat = float(coords[1])
            src_id = smp.lab_report_id or smp.sample_code
            soil_lab_sources.add(src_id)
            for res_row in results_by_sample.get(smp.id, []):
                soil_lab_out.append(
                    ExportSoilLabRecord(
                        sample_id=str(smp.id),
                        parcel_id=str(smp.parcel_id),
                        parcel_code=parcel_code_by_id.get(smp.parcel_id, ""),
                        sample_code=smp.sample_code,
                        sampled_at=smp.sampled_at.isoformat(),
                        longitude=lon,
                        latitude=lat,
                        depth_top_cm=int(smp.depth_top_cm),
                        depth_bottom_cm=int(smp.depth_bottom_cm),
                        within_parcel_boundary=bool(smp.within_parcel_boundary),
                        lab_name=smp.lab_name,
                        lab_report_id=smp.lab_report_id,
                        lab_method=smp.lab_method,
                        analyte_code=res_row.analyte_code.value,
                        measured_value=float(res_row.measured_value),
                        unit=res_row.unit,
                        analytical_method=res_row.analytical_method,
                        created_at_utc=_format_utc(smp.created_at),
                    )
                )

    # Satellite indices (unavailable_cloudy scenes preserved with null metrics)
    sat_out: list[ExportSatelliteIndexRecord] = []
    sat_sources: set[str] = set()
    if "satellite_indices" in domain_set:
        for sc in sat_scenes:
            sat_sources.add(sc.stac_item_id)
            p_code = parcel_code_by_id.get(sc.parcel_id, "")
            sc_sums = summaries_by_scene.get(sc.id, [])
            if sc.status == SatelliteSceneStatus.READY and sc_sums:
                for summ in sc_sums:
                    sat_out.append(
                        ExportSatelliteIndexRecord(
                            scene_id=str(sc.id),
                            parcel_id=str(sc.parcel_id),
                            parcel_code=p_code,
                            stac_item_id=sc.stac_item_id,
                            collection=sc.collection,
                            acquired_at_utc=_format_utc(sc.acquired_at),
                            retrieved_at_utc=_format_utc(sc.retrieved_at),
                            scene_status=sc.status.value,
                            epistemic_badge=EpistemicBadge.ESTIMATED.value,
                            scl_mask_version=sc.scl_mask_version,
                            valid_pixel_fraction=float(sc.valid_pixel_fraction),
                            cloud_shadow_fraction=float(sc.cloud_shadow_fraction),
                            nodata_fraction=float(sc.nodata_fraction),
                            unavailable_reason=sc.unavailable_reason,
                            is_stale_cache=bool(sc.is_stale_cache),
                            index_code=summ.index_code.value,
                            native_resolution_m=int(summ.native_resolution_m),
                            resampling_method=summ.resampling_method,
                            method_version=summ.method_version,
                            mean_value=summ.mean_value,
                            median_value=summ.median_value,
                            std_value=summ.std_value,
                            min_value=summ.min_value,
                            max_value=summ.max_value,
                            p10_value=summ.p10_value,
                            p90_value=summ.p90_value,
                        )
                    )
            else:
                sat_out.append(
                    ExportSatelliteIndexRecord(
                        scene_id=str(sc.id),
                        parcel_id=str(sc.parcel_id),
                        parcel_code=p_code,
                        stac_item_id=sc.stac_item_id,
                        collection=sc.collection,
                        acquired_at_utc=_format_utc(sc.acquired_at),
                        retrieved_at_utc=_format_utc(sc.retrieved_at),
                        scene_status=sc.status.value,
                        epistemic_badge=EpistemicBadge.UNAVAILABLE.value,
                        scl_mask_version=sc.scl_mask_version,
                        valid_pixel_fraction=float(sc.valid_pixel_fraction),
                        cloud_shadow_fraction=float(sc.cloud_shadow_fraction),
                        nodata_fraction=float(sc.nodata_fraction),
                        unavailable_reason=sc.unavailable_reason,
                        is_stale_cache=bool(sc.is_stale_cache),
                        index_code=None,
                        native_resolution_m=None,
                        resampling_method=None,
                        method_version=sc.scl_mask_version,
                        mean_value=None,
                        median_value=None,
                        std_value=None,
                        min_value=None,
                        max_value=None,
                        p10_value=None,
                        p90_value=None,
                    )
                )

    # Devices & Telemetry (strictly separated observed vs simulated; simulated opt-in only)
    want_observed = "telemetry_observed" in domain_set
    want_simulated = "telemetry_simulated" in domain_set and include_simulated
    device_records: list[ExportDeviceGeoRecord] = []
    obs_readings_out: list[ExportSensorReadingRecord] = []
    sim_readings_out: list[ExportSensorReadingRecord] = []
    obs_sources: set[str] = set()
    sim_sources: set[str] = set()

    if want_observed or want_simulated:
        dev_stmt = (
            select(Device)
            .where(
                Device.farm_id == farm.id,
                Device.archived_at.is_(None),
            )
            .order_by(Device.device_code.asc())
        )
        if parcel_ids:
            dev_stmt = dev_stmt.where(
                or_(Device.parcel_id.in_(parcel_ids), Device.parcel_id.is_(None))
            )
        else:
            dev_stmt = dev_stmt.where(Device.parcel_id.is_(None))
        if not want_simulated:
            dev_stmt = dev_stmt.where(Device.is_virtual.is_(False))
        elif not want_observed:
            dev_stmt = dev_stmt.where(Device.is_virtual.is_(True))

        devices = list(session.execute(dev_stmt).scalars().all())
        device_by_id = {d.id: d for d in devices}
        device_coords: dict[uuid.UUID, tuple[float, float]] = {}
        for d in devices:
            pt = _decode_geometry(d.location)
            coords = pt.get("coordinates", [0.0, 0.0])
            lon, lat = float(coords[0]), float(coords[1])
            device_coords[d.id] = (lon, lat)
            device_records.append(
                ExportDeviceGeoRecord(
                    device_id=str(d.id),
                    device_code=d.device_code,
                    name=d.name,
                    device_type=d.device_type.value,
                    is_virtual=bool(d.is_virtual),
                    parcel_id=str(d.parcel_id) if d.parcel_id else None,
                    parcel_code=parcel_code_by_id.get(d.parcel_id) if d.parcel_id else None,
                    longitude=lon,
                    latitude=lat,
                    within_parcel_boundary=bool(d.within_parcel_boundary),
                    status=d.status.value,
                    last_seen_at_utc=_format_utc(d.last_seen_at) if d.last_seen_at else None,
                )
            )

        if devices:
            for stream_kind, is_sim in (
                (SensorDataKind.OBSERVED, False),
                (SensorDataKind.SIMULATED, True),
            ):
                if is_sim and not want_simulated:
                    continue
                if not is_sim and not want_observed:
                    continue

                sr_stmt = (
                    select(SensorReading)
                    .where(
                        SensorReading.farm_id == farm.id,
                        SensorReading.device_id.in_(list(device_by_id.keys())),
                        SensorReading.data_kind == stream_kind,
                    )
                    .order_by(SensorReading.observed_at.asc(), SensorReading.metric_code.asc())
                    .limit(max_rows_per_domain + 1)
                )
                if start_dt is not None:
                    sr_stmt = sr_stmt.where(SensorReading.observed_at >= start_dt)
                if end_dt_exclusive is not None:
                    sr_stmt = sr_stmt.where(SensorReading.observed_at < end_dt_exclusive)

                sr_rows = list(session.execute(sr_stmt).scalars().all())
                if len(sr_rows) > max_rows_per_domain:
                    domain_label = "telemetry_simulated" if is_sim else "telemetry_observed"
                    raise ExportSizeExceededError(
                        f"{domain_label} domain exceeds maximum {max_rows_per_domain} rows per export."
                    )

                for sr in sr_rows:
                    dev = device_by_id.get(sr.device_id)
                    if dev is None:
                        continue
                    if is_sim and not dev.is_virtual:
                        continue
                    if not is_sim and dev.is_virtual:
                        continue
                    lon, lat = device_coords.get(sr.device_id, (0.0, 0.0))
                    rec = ExportSensorReadingRecord(
                        reading_id=str(sr.id),
                        device_id=str(sr.device_id),
                        device_code=dev.device_code,
                        device_name=dev.name,
                        device_type=dev.device_type.value,
                        is_virtual=bool(dev.is_virtual),
                        parcel_id=str(sr.parcel_id) if sr.parcel_id else None,
                        parcel_code=parcel_code_by_id.get(sr.parcel_id) if sr.parcel_id else None,
                        longitude=lon,
                        latitude=lat,
                        data_kind=sr.data_kind.value,
                        epistemic_badge=(
                            EpistemicBadge.SYNTHETIC.value
                            if is_sim
                            else EpistemicBadge.MEASURED.value
                        ),
                        metric_code=sr.metric_code.value,
                        value=float(sr.value),
                        unit=sr.unit,
                        observed_at_utc=_format_utc(sr.observed_at),
                        ingested_at_utc=_format_utc(sr.ingested_at),
                        source_tag=sr.source_tag,
                        scenario_name=sr.scenario_name,
                        quality_flag=sr.quality_flag,
                    )
                    if is_sim:
                        sim_sources.add(dev.device_code)
                        sim_readings_out.append(rec)
                    else:
                        obs_sources.add(dev.device_code)
                        obs_readings_out.append(rec)

    # Release 2: Field Scouting Events (ready attachments SHA-256 only, zero staging keys)
    field_events_out: list[ExportFieldEventRecord] = []
    field_event_sources: set[str] = set()
    if "field_events" in domain_set and parcel_ids:
        fe_stmt = (
            select(FieldEvent)
            .where(
                FieldEvent.farm_id == farm.id,
                FieldEvent.parcel_id.in_(parcel_ids),
                FieldEvent.archived_at.is_(None),
            )
            .order_by(FieldEvent.observed_at.desc(), FieldEvent.id.asc())
            .limit(max_rows_per_domain + 1)
        )
        if start_dt is not None:
            fe_stmt = fe_stmt.where(FieldEvent.observed_at >= start_dt)
        if end_dt_exclusive is not None:
            fe_stmt = fe_stmt.where(FieldEvent.observed_at < end_dt_exclusive)
        fe_rows = list(session.execute(fe_stmt).scalars().all())
        if len(fe_rows) > max_rows_per_domain:
            raise ExportSizeExceededError(
                f"field_events domain exceeds maximum {max_rows_per_domain} rows per export."
            )
        att_by_event: dict[uuid.UUID, list[str]] = defaultdict(list)
        if fe_rows:
            fe_ids = [fe.id for fe in fe_rows]
            att_rows = list(
                session.execute(
                    select(Attachment)
                    .where(
                        Attachment.farm_id == farm.id,
                        Attachment.field_event_id.in_(fe_ids),
                        Attachment.status == AttachmentStatus.READY,
                        Attachment.archived_at.is_(None),
                    )
                    .order_by(Attachment.created_at.asc())
                )
                .scalars()
                .all()
            )
            for att in att_rows:
                if att.sha256_checksum:
                    att_by_event[att.field_event_id].append(att.sha256_checksum)
        for fe in fe_rows:
            pt = _decode_geometry(fe.location)
            coords = pt.get("coordinates", [0.0, 0.0])
            sha_list = att_by_event.get(fe.id, [])
            field_event_sources.add(str(fe.client_event_id))
            field_events_out.append(
                ExportFieldEventRecord(
                    event_id=str(fe.id),
                    parcel_id=str(fe.parcel_id),
                    client_event_id=str(fe.client_event_id),
                    version=int(fe.version),
                    category=fe.category.value,
                    severity=fe.severity.value,
                    title=fe.title,
                    notes=fe.notes,
                    longitude=float(coords[0]),
                    latitude=float(coords[1]),
                    within_parcel_boundary=bool(fe.within_parcel_boundary),
                    gps_accuracy_m=fe.gps_accuracy_m,
                    location_source=fe.location_source.value,
                    observed_at_utc=_format_utc(fe.observed_at),
                    ready_attachment_count=len(sha_list),
                    ready_attachment_sha256s=sha_list,
                )
            )

    # Release 2: Application Logs
    application_logs_out: list[ExportApplicationLogRecord] = []
    app_log_sources: set[str] = set()
    if "application_logs" in domain_set and parcel_ids:
        app_stmt = (
            select(ApplicationLog, InputCatalogItem, InventoryLot)
            .outerjoin(InputCatalogItem, InputCatalogItem.id == ApplicationLog.input_item_id)
            .outerjoin(InventoryLot, InventoryLot.id == ApplicationLog.inventory_lot_id)
            .where(
                ApplicationLog.farm_id == farm.id,
                ApplicationLog.parcel_id.in_(parcel_ids),
                ApplicationLog.archived_at.is_(None),
            )
            .order_by(ApplicationLog.applied_at.desc(), ApplicationLog.id.asc())
            .limit(max_rows_per_domain + 1)
        )
        if start_date is not None:
            app_stmt = app_stmt.where(ApplicationLog.applied_local_date >= start_date)
        if end_date is not None:
            app_stmt = app_stmt.where(ApplicationLog.applied_local_date <= end_date)
        app_rows = list(session.execute(app_stmt).all())
        if len(app_rows) > max_rows_per_domain:
            raise ExportSizeExceededError(
                f"application_logs domain exceeds maximum {max_rows_per_domain} rows per export."
            )
        for app_row, item_row, lot_row in app_rows:
            app_log_sources.add(str(app_row.id))
            application_logs_out.append(
                ExportApplicationLogRecord(
                    application_id=str(app_row.id),
                    parcel_id=str(app_row.parcel_id),
                    season_id=str(app_row.season_id) if app_row.season_id else None,
                    operation_type=app_row.operation_type.value,
                    input_name=item_row.name if item_row is not None else None,
                    batch_code=lot_row.batch_code if lot_row is not None else None,
                    applied_at_utc=_format_utc(app_row.applied_at),
                    applied_local_date=app_row.applied_local_date.isoformat(),
                    quantity_total=(
                        str(app_row.quantity_total) if app_row.quantity_total is not None else None
                    ),
                    unit=app_row.unit.value if app_row.unit is not None else None,
                    area_treated_ha=str(app_row.area_treated_ha),
                    rate_per_ha=(
                        str(app_row.rate_per_ha) if app_row.rate_per_ha is not None else None
                    ),
                    irrigation_mm=(
                        str(app_row.irrigation_mm) if app_row.irrigation_mm is not None else None
                    ),
                    earliest_safe_harvest_date=(
                        app_row.earliest_safe_harvest_date.isoformat()
                        if app_row.earliest_safe_harvest_date is not None
                        else None
                    ),
                    earliest_reentry_at_utc=(
                        _format_utc(app_row.earliest_reentry_at)
                        if app_row.earliest_reentry_at is not None
                        else None
                    ),
                    notes=app_row.notes,
                )
            )

    # Release 2: Direct Cost Entries
    cost_entries_out: list[ExportCostEntryRecord] = []
    cost_sources: set[str] = set()
    if "cost_entries" in domain_set:
        cost_stmt = (
            select(CostEntry)
            .where(
                CostEntry.farm_id == farm.id,
                CostEntry.archived_at.is_(None),
            )
            .order_by(CostEntry.incurred_on.desc(), CostEntry.id.asc())
            .limit(max_rows_per_domain + 1)
        )
        if parcel_uuids:
            cost_stmt = cost_stmt.where(CostEntry.parcel_id.in_(parcel_ids))
        elif parcel_ids:
            cost_stmt = cost_stmt.where(
                or_(CostEntry.parcel_id.in_(parcel_ids), CostEntry.parcel_id.is_(None))
            )
        else:
            cost_stmt = cost_stmt.where(CostEntry.parcel_id.is_(None))
        if start_date is not None:
            cost_stmt = cost_stmt.where(CostEntry.incurred_on >= start_date)
        if end_date is not None:
            cost_stmt = cost_stmt.where(CostEntry.incurred_on <= end_date)
        cost_rows = list(session.execute(cost_stmt).scalars().all())
        if len(cost_rows) > max_rows_per_domain:
            raise ExportSizeExceededError(
                f"cost_entries domain exceeds maximum {max_rows_per_domain} rows per export."
            )
        for cost in cost_rows:
            cost_sources.add(f"{cost.currency_code}:{cost.id}")
            cost_entries_out.append(
                ExportCostEntryRecord(
                    cost_id=str(cost.id),
                    parcel_id=str(cost.parcel_id) if cost.parcel_id else None,
                    season_id=str(cost.season_id) if cost.season_id else None,
                    application_log_id=(
                        str(cost.application_log_id) if cost.application_log_id else None
                    ),
                    category=cost.category.value,
                    description=cost.description,
                    incurred_on=cost.incurred_on.isoformat(),
                    amount=str(cost.amount),
                    currency_code=cost.currency_code,
                    auto_generated=bool(cost.auto_generated),
                    notes=cost.notes,
                )
            )

    # Release 2: Harvest Records
    harvest_records_out: list[ExportHarvestRecord] = []
    harvest_sources: set[str] = set()
    if "harvest_records" in domain_set and parcel_ids:
        hr_stmt = (
            select(HarvestRecord)
            .where(
                HarvestRecord.farm_id == farm.id,
                HarvestRecord.parcel_id.in_(parcel_ids),
                HarvestRecord.archived_at.is_(None),
            )
            .order_by(HarvestRecord.harvested_at.desc(), HarvestRecord.id.asc())
            .limit(max_rows_per_domain + 1)
        )
        if start_date is not None:
            hr_stmt = hr_stmt.where(HarvestRecord.harvested_at >= start_date)
        if end_date is not None:
            hr_stmt = hr_stmt.where(HarvestRecord.harvested_at <= end_date)
        hr_rows = list(session.execute(hr_stmt).scalars().all())
        if len(hr_rows) > max_rows_per_domain:
            raise ExportSizeExceededError(
                f"harvest_records domain exceeds maximum {max_rows_per_domain} rows per export."
            )
        for hr in hr_rows:
            harvest_sources.add(str(hr.id))
            harvest_records_out.append(
                ExportHarvestRecord(
                    harvest_id=str(hr.id),
                    parcel_id=str(hr.parcel_id),
                    season_id=str(hr.season_id) if hr.season_id else None,
                    harvested_at=hr.harvested_at.isoformat(),
                    crop_name=hr.crop_name,
                    harvested_area_ha=str(hr.harvested_area_ha),
                    gross_quantity_kg=str(hr.gross_quantity_kg),
                    moisture_pct=str(hr.moisture_pct) if hr.moisture_pct is not None else None,
                    standard_moisture_pct=(
                        str(hr.standard_moisture_pct)
                        if hr.standard_moisture_pct is not None
                        else None
                    ),
                    dry_quantity_kg=(
                        str(hr.dry_quantity_kg) if hr.dry_quantity_kg is not None else None
                    ),
                    yield_t_ha=str(hr.yield_t_ha),
                    sale_price_per_kg=(
                        str(hr.sale_price_per_kg) if hr.sale_price_per_kg is not None else None
                    ),
                    gross_revenue=str(hr.gross_revenue) if hr.gross_revenue is not None else None,
                    currency_code=hr.currency_code,
                    phi_warning_flag=bool(hr.phi_warning_flag),
                    notes=hr.notes,
                )
            )

    # Release 2: Advisories
    advisories_out: list[ExportAdvisoryRecord] = []
    advisory_sources: set[str] = set()
    if "advisories" in domain_set:
        adv_stmt = (
            select(Advisory)
            .where(Advisory.farm_id == farm.id)
            .order_by(Advisory.last_evaluated_at.desc(), Advisory.id.asc())
            .limit(max_rows_per_domain + 1)
        )
        if parcel_uuids:
            adv_stmt = adv_stmt.where(Advisory.parcel_id.in_(parcel_ids))
        elif parcel_ids:
            adv_stmt = adv_stmt.where(
                or_(Advisory.parcel_id.in_(parcel_ids), Advisory.parcel_id.is_(None))
            )
        else:
            adv_stmt = adv_stmt.where(Advisory.parcel_id.is_(None))
        if start_dt is not None:
            adv_stmt = adv_stmt.where(Advisory.last_evaluated_at >= start_dt)
        if end_dt_exclusive is not None:
            adv_stmt = adv_stmt.where(Advisory.last_evaluated_at < end_dt_exclusive)
        adv_rows = list(session.execute(adv_stmt).scalars().all())
        if len(adv_rows) > max_rows_per_domain:
            raise ExportSizeExceededError(
                f"advisories domain exceeds maximum {max_rows_per_domain} rows per export."
            )
        for adv in adv_rows:
            advisory_sources.add(adv.fingerprint)
            advisories_out.append(
                ExportAdvisoryRecord(
                    advisory_id=str(adv.id),
                    parcel_id=str(adv.parcel_id) if adv.parcel_id else None,
                    rule_code=adv.rule_code,
                    severity=adv.severity.value,
                    status=adv.status.value,
                    epistemic_badge=adv.epistemic_badge,
                    data_kind=adv.data_kind,
                    title=adv.title,
                    method_version=adv.method_version,
                    first_detected_at_utc=_format_utc(adv.first_detected_at),
                    last_evaluated_at_utc=_format_utc(adv.last_evaluated_at),
                    resolved_at_utc=(
                        _format_utc(adv.resolved_at) if adv.resolved_at is not None else None
                    ),
                    thresholds_json=dict(adv.thresholds_json or {}),
                    evidence_json=dict(adv.evidence_json or {}),
                    advisory_boundary_note=adv.advisory_boundary_note,
                )
            )

    # Release 2: Parcel Calibrations
    calibrations_out: list[ExportParcelCalibrationRecord] = []
    calibration_sources: set[str] = set()
    if "parcel_calibrations" in domain_set:
        for cal in all_calibrations:
            calibration_sources.add(f"{cal.calibration_source.value}:{cal.id}")
            calibrations_out.append(
                ExportParcelCalibrationRecord(
                    calibration_id=str(cal.id),
                    parcel_id=str(cal.parcel_id),
                    season_id=str(cal.season_id) if cal.season_id else None,
                    calibration_source=cal.calibration_source.value,
                    taw_mm=cal.taw_mm,
                    root_depth_m=cal.root_depth_m,
                    kc_ini_override=cal.kc_ini_override,
                    kc_mid_override=cal.kc_mid_override,
                    kc_end_override=cal.kc_end_override,
                    soil_sample_id=str(cal.soil_sample_id) if cal.soil_sample_id else None,
                    is_active=bool(cal.is_active),
                    rationale=cal.rationale,
                    created_at_utc=_format_utc(cal.created_at),
                )
            )

    # Release 3: Multi-Season Rollups
    season_rollups_out: list[ExportSeasonRollupRecord] = []
    season_rollup_sources: set[str] = set()
    if "season_rollups" in domain_set and parcel_ids:
        recompute_season_rollups(session, farm.id, stale_only=True, farm_timezone=farm.timezone)
        rollup_stmt = (
            select(SeasonRollup)
            .where(
                SeasonRollup.farm_id == farm.id,
                SeasonRollup.parcel_id.in_(parcel_ids),
            )
            .order_by(SeasonRollup.season_year.asc(), SeasonRollup.parcel_id.asc())
            .limit(max_rows_per_domain + 1)
        )
        if start_date is not None:
            rollup_stmt = rollup_stmt.where(SeasonRollup.season_year >= start_date.year)
        if end_date is not None:
            rollup_stmt = rollup_stmt.where(SeasonRollup.season_year <= end_date.year)
        rollup_rows = list(session.execute(rollup_stmt).scalars().all())
        if len(rollup_rows) > max_rows_per_domain:
            raise ExportSizeExceededError(
                f"season_rollups domain exceeds maximum {max_rows_per_domain} rows per export."
            )
        for r in rollup_rows:
            season_rollup_sources.add(f"{r.season_year}:{r.crop_slug}:{r.id}")
            season_rollups_out.append(
                ExportSeasonRollupRecord(
                    rollup_id=str(r.id),
                    parcel_id=str(r.parcel_id),
                    parcel_code=parcel_code_by_id.get(r.parcel_id, ""),
                    season_id=str(r.season_id),
                    season_year=int(r.season_year),
                    crop_name=r.crop_name,
                    crop_slug=r.crop_slug,
                    crop_family=r.crop_family.value,
                    sowing_date=r.sowing_date.isoformat() if r.sowing_date else None,
                    harvest_date=r.harvest_date.isoformat() if r.harvest_date else None,
                    parcel_area_ha=str(r.parcel_area_ha),
                    harvest_count=int(r.harvest_count),
                    total_harvest_kg=str(r.total_harvest_kg) if r.total_harvest_kg is not None else None,
                    yield_t_ha=str(r.yield_t_ha) if r.yield_t_ha is not None else None,
                    water_balance_status=r.water_balance_status,
                    water_balance_days_computed=int(r.water_balance_days_computed),
                    total_precip_mm=str(r.total_precip_mm) if r.total_precip_mm is not None else None,
                    effective_precip_mm=(
                        str(r.effective_precip_mm) if r.effective_precip_mm is not None else None
                    ),
                    irrigation_mm=str(r.irrigation_mm) if r.irrigation_mm is not None else None,
                    total_et0_mm=str(r.total_et0_mm) if r.total_et0_mm is not None else None,
                    total_etc_mm=str(r.total_etc_mm) if r.total_etc_mm is not None else None,
                    peak_deficit_mm=str(r.peak_deficit_mm) if r.peak_deficit_mm is not None else None,
                    total_gdd=str(r.total_gdd) if r.total_gdd is not None else None,
                    water_use_efficiency_kg_m3=(
                        str(r.water_use_efficiency_kg_m3)
                        if r.water_use_efficiency_kg_m3 is not None
                        else None
                    ),
                    calibration_status=r.calibration_status.value,
                    calibration_source=r.calibration_source,
                    taw_mm_used=float(r.taw_mm_used),
                    ready_scene_count=int(r.ready_scene_count),
                    cloudy_scene_count=int(r.cloudy_scene_count),
                    peak_ndvi=r.peak_ndvi,
                    peak_ndvi_date=r.peak_ndvi_date.isoformat() if r.peak_ndvi_date else None,
                    mean_ndvi=r.mean_ndvi,
                    integrated_ndvi=r.integrated_ndvi,
                    peak_ndmi=r.peak_ndmi,
                    mean_ndmi=r.mean_ndmi,
                    spectral_20m_disclosed=bool(r.spectral_20m_disclosed),
                    applied_n_kg_ha=str(r.applied_n_kg_ha),
                    applied_p2o5_kg_ha=str(r.applied_p2o5_kg_ha),
                    applied_k2o_kg_ha=str(r.applied_k2o_kg_ha),
                    application_count=int(r.application_count),
                    scouting_event_count=int(r.scouting_event_count),
                    economics_by_currency=list(r.economics_by_currency_json or []),
                    method_version=r.method_version,
                    computed_at_utc=_format_utc(r.computed_at),
                    parcel_name=parcel_name_by_id.get(r.parcel_id, ""),
                    assumptions=tuple(str(a) for a in (r.assumptions_json or [])),
                )
            )

    row_counts: dict[str, int] = {}
    if "parcels" in domain_set:
        row_counts["parcels"] = len(parcel_records)
        if include_farm_features:
            row_counts["farm_features"] = len(feature_records)
    if "seasons" in domain_set:
        row_counts["seasons"] = len(season_records)
    if "weather_daily" in domain_set:
        row_counts["weather_daily"] = len(weather_records_out)
    if "water_balance" in domain_set:
        row_counts["water_balance"] = len(water_records_out)
    if "soil_estimates" in domain_set:
        row_counts["soil_estimates"] = len(soil_est_out)
    if "soil_lab" in domain_set:
        row_counts["soil_lab"] = len(soil_lab_out)
    if "satellite_indices" in domain_set:
        row_counts["satellite_indices"] = len(sat_out)
    if want_observed:
        row_counts["telemetry_observed"] = len(obs_readings_out)
    if want_simulated:
        row_counts["telemetry_simulated"] = len(sim_readings_out)
    if "field_events" in domain_set:
        row_counts["field_events"] = len(field_events_out)
    if "application_logs" in domain_set:
        row_counts["application_logs"] = len(application_logs_out)
    if "cost_entries" in domain_set:
        row_counts["cost_entries"] = len(cost_entries_out)
    if "harvest_records" in domain_set:
        row_counts["harvest_records"] = len(harvest_records_out)
    if "advisories" in domain_set:
        row_counts["advisories"] = len(advisories_out)
    if "parcel_calibrations" in domain_set:
        row_counts["parcel_calibrations"] = len(calibrations_out)
    if "season_rollups" in domain_set:
        row_counts["season_rollups"] = len(season_rollups_out)

    domain_sources: dict[str, list[str]] = {
        "parcels": sorted(p.parcel_code for p in parcels),
        "seasons": sorted({str(s.id) for s in season_records}),
        "weather_daily": sorted(weather_sources),
        "water_balance": sorted(water_sources),
        "soil_estimates": sorted(soil_est_sources),
        "soil_lab": sorted(soil_lab_sources),
        "satellite_indices": sorted(sat_sources),
        "telemetry_observed": sorted(obs_sources),
        "telemetry_simulated": sorted(sim_sources),
        "field_events": sorted(field_event_sources),
        "application_logs": sorted(app_log_sources),
        "cost_entries": sorted(cost_sources),
        "harvest_records": sorted(harvest_sources),
        "advisories": sorted(advisory_sources),
        "parcel_calibrations": sorted(calibration_sources),
        "season_rollups": sorted(season_rollup_sources),
    }

    bundle = ExportDatasetBundle(
        parcels=tuple(parcel_records),
        farm_features=tuple(feature_records),
        seasons=tuple(season_records),
        weather_daily=tuple(weather_records_out),
        water_balance=tuple(water_records_out),
        soil_estimates_modeled=tuple(soil_est_out),
        soil_lab_measured=tuple(soil_lab_out),
        satellite_scenes_and_indices=tuple(sat_out),
        sensor_readings_observed=tuple(obs_readings_out),
        sensor_readings_simulated=tuple(sim_readings_out),
        devices=tuple(device_records),
        field_events=tuple(field_events_out),
        application_logs=tuple(application_logs_out),
        cost_entries=tuple(cost_entries_out),
        harvest_records=tuple(harvest_records_out),
        advisories=tuple(advisories_out),
        parcel_calibrations=tuple(calibrations_out),
        season_rollups=tuple(season_rollups_out),
        requested_domains=tuple(requested_domains),
        include_farm_features=include_farm_features,
        include_simulated_telemetry=include_simulated,
    )

    domain_metadata: dict[str, dict[str, Any]] = {}
    if "water_balance" in domain_set:
        wb_season_by_parcel: dict[uuid.UUID, uuid.UUID] = {}
        for wb_item in wb_rows:
            if wb_item.parcel_id not in wb_season_by_parcel:
                wb_season_by_parcel[wb_item.parcel_id] = wb_item.season_id

        active_cals_by_parcel: dict[uuid.UUID, list[ParcelCalibration]] = defaultdict(list)
        for cal in all_calibrations:
            if cal.is_active:
                active_cals_by_parcel[cal.parcel_id].append(cal)

        wb_active_calibrations: list[dict[str, Any]] = []
        any_calibrated = False
        for p in parcels:
            target_sid = wb_season_by_parcel.get(p.id)
            if target_sid is None:
                active_s = active_season_by_parcel.get(p.id)
                if active_s and active_s.get("season_id"):
                    target_sid = uuid.UUID(str(active_s["season_id"]))
            p_cals = active_cals_by_parcel.get(p.id, [])
            chosen: ParcelCalibration | None = None
            if target_sid is not None:
                chosen = next((c for c in p_cals if c.season_id == target_sid), None)
            if chosen is None:
                chosen = next((c for c in p_cals if c.season_id is None), None)
            cfg = calibration_row_to_config(chosen) if chosen is not None else None
            if cfg is not None:
                any_calibrated = True
            wb_active_calibrations.append(
                {
                    "parcel_id": str(p.id),
                    "parcel_code": p.parcel_code,
                    "season_id": str(target_sid) if target_sid is not None else None,
                    "calibration_id": str(cfg.calibration_id) if cfg is not None else None,
                    "taw_mm": (
                        cfg.taw_mm
                        if (cfg is not None and cfg.taw_mm is not None)
                        else DEFAULT_ROOT_ZONE_TAW_MM
                    ),
                    "taw_source": cfg.taw_source if cfg is not None else "default_uncalibrated",
                    "kc_overrides": dict(cfg.kc_overrides) if cfg is not None else {},
                }
            )
        wb_meta: dict[str, Any] = {"active_calibrations": wb_active_calibrations}
        if any_calibrated:
            wb_meta["method_versions"] = ["calibration-override-v1.0"]
        domain_metadata["water_balance"] = wb_meta

    manifest = build_provenance_manifest(
        export_id=export_row.id,
        farm_meta={
            "id": str(farm.id),
            "name": farm.name,
            "country_code": farm.country_code,
            "timezone": farm.timezone,
        },
        requested_domains=requested_domains,
        filters={
            "parcel_ids": [str(pid) for pid in parcel_uuids],
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None,
            "include_farm_features": include_farm_features,
            "include_simulated_telemetry": include_simulated,
        },
        domain_sources=domain_sources,
        row_counts=row_counts,
        domain_metadata=domain_metadata,
        generated_at_utc=now,
    )
    return bundle, manifest, row_counts


def handle_export_research_bundle(job: Job, context: WorkerContext) -> dict[str, Any]:
    """Generate a provenance-complete GeoJSON, CSV-ZIP, or JSON export and upload to storage."""
    from loamgrid_worker.runner import PermanentJobError

    if context.session_factory is None:
        raise RuntimeError("WorkerContext.session_factory is required for export handlers.")

    raw_export_id = job.payload.get("export_id") or job.resource_id
    if raw_export_id is None:
        raise PermanentJobError(
            error_code="invalid_job_payload",
            message="Export job payload is missing export_id.",
        )
    export_id = (
        raw_export_id if isinstance(raw_export_id, uuid.UUID) else uuid.UUID(str(raw_export_id))
    )

    now = datetime.now(UTC)
    with context.session_factory() as session:
        export_row = session.get(ResearchExport, export_id)
        if export_row is None or export_row.archived_at is not None:
            raise PermanentJobError(
                error_code="resource_archived",
                message=f"Research export {export_id} is archived or no longer exists.",
            )
        farm = session.get(Farm, export_row.farm_id)
        if farm is None or farm.archived_at is not None:
            _fail_export(
                session,
                export_id,
                error_code="resource_archived",
                error_message="Parent farm was archived before export execution.",
            )
            raise PermanentJobError(
                error_code="resource_archived",
                message=f"Parent farm {export_row.farm_id} is archived or no longer exists.",
            )

        export_row.status = ExportStatus.RUNNING
        export_row.error_code = None
        export_row.error_message = None
        session.commit()

    context.update_progress(job.id, progress_pct=20, stage_label="querying_domains")

    with context.session_factory() as session:
        export_row = session.get(ResearchExport, export_id)
        farm = session.get(Farm, export_row.farm_id) if export_row is not None else None
        if (
            export_row is None
            or export_row.archived_at is not None
            or farm is None
            or farm.archived_at is not None
        ):
            raise PermanentJobError(
                error_code="resource_archived",
                message=f"Research export {export_id} or parent farm disappeared during execution.",
            )
        try:
            bundle, manifest, row_counts = _query_bundle_and_manifest(
                session,
                export_row=export_row,
                farm=farm,
                max_parcels=context.settings.EXPORT_MAX_PARCELS_PER_BUNDLE,
                max_rows_per_domain=context.settings.EXPORT_MAX_ROWS_PER_DOMAIN,
                now=now,
            )
        except ExportSizeExceededError as exc:
            _fail_export(
                session,
                export_id,
                error_code="export_size_exceeded",
                error_message=str(exc),
            )
            raise PermanentJobError(
                error_code="export_size_exceeded",
                message=str(exc),
            ) from exc
        export_format = export_row.format
        farm_id = farm.id

    context.update_progress(job.id, progress_pct=60, stage_label="serializing_bundle")

    short_id = str(export_id).split("-")[0]
    if export_format == ExportFormat.GEOJSON:
        raw_bytes = serialize_geojson_bundle(bundle, manifest)
        filename = f"loamgrid-research-{short_id}.geojson"
        mime_type = "application/geo+json"
    elif export_format == ExportFormat.CSV:
        raw_bytes = serialize_csv_zip_bundle(bundle, manifest)
        filename = f"loamgrid-research-{short_id}.zip"
        mime_type = "application/zip"
    else:
        raw_bytes = serialize_json_bundle(bundle, manifest)
        filename = f"loamgrid-research-{short_id}.json"
        mime_type = "application/json"

    max_uncompressed_bytes = int(context.settings.EXPORT_MAX_UNCOMPRESSED_MB) * 1024 * 1024
    uncompressed_bytes = _uncompressed_size_bytes(raw_bytes, export_format)
    if uncompressed_bytes > max_uncompressed_bytes:
        msg = (
            f"Export payload ({uncompressed_bytes / (1024.0 * 1024.0):.2f} MB) exceeds "
            f"maximum {context.settings.EXPORT_MAX_UNCOMPRESSED_MB} MB limit."
        )
        with context.session_factory() as session:
            _fail_export(session, export_id, error_code="export_size_exceeded", error_message=msg)
        raise PermanentJobError(error_code="export_size_exceeded", message=msg)

    byte_size = len(raw_bytes)
    with context.session_factory() as session:
        quota = session.execute(
            select(FarmQuota).where(FarmQuota.farm_id == farm_id)
        ).scalar_one_or_none()
        if quota is not None:
            raster_bytes = int(
                session.execute(
                    select(func.coalesce(func.sum(RasterAsset.byte_size), 0)).where(
                        RasterAsset.farm_id == farm_id
                    )
                ).scalar_one()
                or 0
            )
            export_bytes = int(
                session.execute(
                    select(func.coalesce(func.sum(ResearchExport.byte_size), 0)).where(
                        ResearchExport.farm_id == farm_id,
                        ResearchExport.id != export_id,
                        ResearchExport.archived_at.is_(None),
                        ResearchExport.status == ExportStatus.SUCCEEDED,
                        or_(
                            ResearchExport.expires_at.is_(None),
                            ResearchExport.expires_at > now,
                        ),
                    )
                ).scalar_one()
                or 0
            )
            projected_mb = (raster_bytes + export_bytes + byte_size) / (1024.0 * 1024.0)
            if projected_mb > float(quota.max_storage_mb):
                msg = (
                    f"Farm storage quota exceeded "
                    f"({projected_mb:.2f}/{quota.max_storage_mb} MB)."
                )
                _fail_export(session, export_id, error_code="quota_exceeded", error_message=msg)
                raise PermanentJobError(error_code="quota_exceeded", message=msg)

    context.update_progress(job.id, progress_pct=85, stage_label="uploading_artifact")

    sha256_checksum = hashlib.sha256(raw_bytes).hexdigest()
    object_key = f"exports/{farm_id}/{export_id}/{filename}"
    context.storage_adapter.put_bytes(object_key, raw_bytes, content_type=mime_type)

    expires_at = now + timedelta(days=context.settings.EXPORT_RETENTION_DAYS)
    provenance_summary = {
        "schema_version": EXPORT_SCHEMA_VERSION,
        "method_version": EXPORT_METHOD_VERSION,
        "generated_at_utc": manifest["generated_at_utc"],
        "unit_system": manifest["unit_system"],
        "crs": manifest["crs"],
        "include_simulated_telemetry": bool(bundle.include_simulated_telemetry),
        "domains": {
            key: {
                "data_kind": info["data_kind"],
                "epistemic_badge": info["epistemic_badge"],
                "row_count": info["row_count"],
                "source_count": len(info["source_ids"]),
            }
            for key, info in manifest.get("domains", {}).items()
        },
        "attributions_count": len(manifest.get("attributions", [])),
    }

    try:
        with context.session_factory() as session:
            export_row = session.get(ResearchExport, export_id)
            farm = session.get(Farm, export_row.farm_id) if export_row is not None else None
            if (
                export_row is None
                or export_row.archived_at is not None
                or farm is None
                or farm.archived_at is not None
            ):
                if (
                    export_row is not None
                    and export_row.archived_at is None
                    and (farm is None or farm.archived_at is not None)
                ):
                    export_row.status = ExportStatus.FAILED
                    export_row.error_code = "resource_archived"
                    export_row.error_message = "Parent farm was archived while export was running."
                    session.commit()
                raise PermanentJobError(
                    error_code="resource_archived",
                    message="Export or parent farm was archived while uploading.",
                )
            export_row.status = ExportStatus.SUCCEEDED
            export_row.object_key = object_key
            export_row.filename = filename
            export_row.mime_type = mime_type
            export_row.byte_size = byte_size
            export_row.sha256_checksum = sha256_checksum
            export_row.row_counts_json = row_counts
            export_row.provenance_summary_json = provenance_summary
            export_row.completed_at = now
            export_row.expires_at = expires_at
            export_row.error_code = None
            export_row.error_message = None
            session.commit()
    except Exception:
        try:
            context.storage_adapter.delete_object(object_key)
        except Exception as cleanup_exc:  # noqa: BLE001
            logger.warning(
                "Best-effort S3 rollback failed for export %s (%s)",
                object_key,
                type(cleanup_exc).__name__,
            )
        raise

    return {
        "export_id": str(export_id),
        "format": export_format.value,
        "filename": filename,
        "byte_size": byte_size,
        "sha256_checksum": sha256_checksum,
        "row_counts": row_counts,
        "expires_at_utc": _format_utc(expires_at),
    }
