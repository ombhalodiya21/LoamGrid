# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import math
import uuid
from datetime import UTC, date, datetime, time
from typing import Literal

from geoalchemy2 import WKTElement
from sqlalchemy import bindparam, func, select, text
from sqlalchemy.orm import Session

from loamgrid_api.errors import AppError
from loamgrid_api.schemas.soil import (
    ArchiveSoilSampleResponse,
    CreateSoilSampleRequest,
    CsvRowErrorItem,
    DepthAlignedDeltaItem,
    ImportLabCsvData,
    ImportLabCsvRequest,
    ImportLabCsvResponse,
    NutrientBalanceData,
    NutrientBalanceLineItem,
    NutrientBalanceRequest,
    NutrientBalanceResponse,
    SoilComparisonResponse,
    SoilEstimateDepthItem,
    SoilEstimatePropertySeries,
    SoilEstimatesData,
    SoilEstimatesResponse,
    SoilLabResultInput,
    SoilLabResultItem,
    SoilSampleItem,
    SoilSampleListData,
    SoilSampleListResponse,
    SoilSampleResponse,
    UpdateSoilSampleRequest,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_api.services.farm_service import parse_point_element
from loamgrid_api.services.geometry_service import decode_geometry_element
from loamgrid_core.models.auth import User
from loamgrid_core.models.infra import Job
from loamgrid_core.models.parcels import CropPreset, Parcel, Season, SeasonStatus
from loamgrid_core.models.soil import (
    SoilAnalyteCode,
    SoilDepthInterval,
    SoilEstimate,
    SoilEstimateStatus,
    SoilLabResult,
    SoilPropertyCode,
    SoilSample,
)
from loamgrid_core.provenance import (
    DataKind,
    EpistemicBadge,
    ObservedTimeRange,
    ProvenanceEnvelope,
    UncertaintyBounds,
    UncertaintySpec,
)
from loamgrid_core.soil.lab_csv_parser import (
    ANALYTE_SPECS,
    LAB_CSV_METHOD_VERSION,
    has_csv_formula_injection,
    parse_lab_csv,
)
from loamgrid_core.soil.nutrient_balance import (
    NUTRIENT_BALANCE_ADVISORY_NOTE,
    NUTRIENT_BALANCE_METHOD_VERSION,
    NUTRIENT_REMOVAL_CITATION,
    compute_partial_nutrient_balance,
)
from loamgrid_core.soil.soilgrids_units import (
    SOILGRIDS_DEPTHS,
    SOILGRIDS_METHOD_VERSION,
    SOILGRIDS_PROPERTY_SPECS,
    classify_usda_soil_texture,
)

SOILGRIDS_CITATION = (
    "SoilGrids v2.0, ISRIC - World Soil Information "
    "(Poggio et al. 2021, https://soilgrids.org/), CC BY 4.0."
)
LAB_MEASURED_CITATION = "User-uploaded field laboratory soil assay."
SAMPLE_PROXIMITY_METERS = 50.0

_COMPARISON_PAIRS: tuple[tuple[SoilPropertyCode, SoilAnalyteCode, float], ...] = (
    (SoilPropertyCode.PHH2O, SoilAnalyteCode.PH, 1.0),
    # SoilGrids soc is in g/kg while lab organic_carbon_pct is in % -> multiply lab % by 10.0
    (SoilPropertyCode.SOC, SoilAnalyteCode.ORGANIC_CARBON_PCT, 10.0),
    (SoilPropertyCode.CLAY, SoilAnalyteCode.CLAY_PCT, 1.0),
    (SoilPropertyCode.SAND, SoilAnalyteCode.SAND_PCT, 1.0),
    (SoilPropertyCode.SILT, SoilAnalyteCode.SILT_PCT, 1.0),
    (SoilPropertyCode.BDOD, SoilAnalyteCode.BULK_DENSITY_G_CM3, 1.0),
    (SoilPropertyCode.CEC, SoilAnalyteCode.CEC_CMOL_KG, 1.0),
)


def _db_is_postgresql(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _latest_soil_job(db: Session, parcel_id: uuid.UUID) -> Job | None:
    return (
        db.execute(
            select(Job)
            .where(
                Job.resource_type == "parcel",
                Job.resource_id == parcel_id,
                Job.job_type == "enrichment.soil_baseline",
            )
            .order_by(Job.created_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )


def _point_in_ring(lon: float, lat: float, ring: list[list[float]]) -> bool:
    inside = False
    n = len(ring)
    for i in range(n - 1):
        x1, y1 = float(ring[i][0]), float(ring[i][1])
        x2, y2 = float(ring[i + 1][0]), float(ring[i + 1][1])
        if (y1 > lat) != (y2 > lat):
            x_intersect = (x2 - x1) * (lat - y1) / ((y2 - y1) or 1e-18) + x1
            if lon < x_intersect:
                inside = not inside
    return inside


def _point_to_segment_distance_m(
    lon: float,
    lat: float,
    ax: float,
    ay: float,
    bx: float,
    by: float,
) -> float:
    lat_scale = 111_320.0
    lon_scale = 111_320.0 * max(0.05, math.cos(math.radians(lat)))
    px, py = lon * lon_scale, lat * lat_scale
    x1, y1 = ax * lon_scale, ay * lat_scale
    x2, y2 = bx * lon_scale, by * lat_scale
    dx, dy = x2 - x1, y2 - y1
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq <= 1e-9:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / seg_len_sq))
    proj_x = x1 + t * dx
    proj_y = y1 + t * dy
    return math.hypot(px - proj_x, py - proj_y)


def _check_sample_spatial_proximity(
    db: Session,
    *,
    parcel: Parcel,
    lon: float,
    lat: float,
) -> tuple[bool, bool]:
    """Verify (within_parcel_boundary, within_50m) via PostGIS ST_Contains / ST_DWithin."""
    if _db_is_postgresql(db):
        row = db.execute(
            text(
                """
                SELECT
                    ST_Contains(boundary, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)) AS within_boundary,
                    ST_DWithin(
                        boundary::geography,
                        ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography,
                        :dist_m
                    ) AS within_50m
                FROM parcels
                WHERE id = :parcel_id
                """
            ).bindparams(
                bindparam("lon", lon),
                bindparam("lat", lat),
                bindparam("dist_m", SAMPLE_PROXIMITY_METERS),
                bindparam("parcel_id", parcel.id),
            )
        ).one()
        return bool(row.within_boundary), bool(row.within_50m)

    geojson = decode_geometry_element(parcel.boundary)
    rings = geojson.get("coordinates", [])
    if not rings:
        return False, False
    outer_ring = rings[0]
    inside_outer = _point_in_ring(lon, lat, outer_ring)
    inside_hole = any(_point_in_ring(lon, lat, hole) for hole in rings[1:])
    within_boundary = inside_outer and not inside_hole
    if within_boundary:
        return True, True

    min_dist = float("inf")
    for ring in rings:
        for i in range(len(ring) - 1):
            d = _point_to_segment_distance_m(
                lon,
                lat,
                float(ring[i][0]),
                float(ring[i][1]),
                float(ring[i + 1][0]),
                float(ring[i + 1][1]),
            )
            if d < min_dist:
                min_dist = d
    return False, min_dist <= SAMPLE_PROXIMITY_METERS


def _validate_sample_text_metadata(
    *,
    sample_code: str | None = None,
    lab_name: str | None = None,
    lab_report_id: str | None = None,
    lab_method: str | None = None,
    notes: str | None = None,
) -> None:
    for field_name, val in (
        ("sample_code", sample_code),
        ("lab_name", lab_name),
        ("lab_report_id", lab_report_id),
        ("lab_method", lab_method),
        ("notes", notes),
    ):
        if has_csv_formula_injection(val):
            raise AppError(
                status_code=422,
                code="invalid_input",
                message=(
                    f"{field_name} cannot start with spreadsheet formula trigger "
                    "characters (=, +, -, @, tab, CR)."
                ),
                details={"field": field_name, "reason": "formula_injection"},
            )


def _validate_sample_inputs(
    *,
    sampled_at: date,
    depth_top_cm: int,
    depth_bottom_cm: int,
    results: list[SoilLabResultInput],
) -> None:
    if sampled_at > datetime.now(UTC).date():
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="sampled_at cannot be in the future.",
            details={"field": "sampled_at"},
        )
    if depth_top_cm >= depth_bottom_cm:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message="depth_bottom_cm must be strictly greater than depth_top_cm.",
            details={"field": "depth_bottom_cm"},
        )

    seen_analytes: set[SoilAnalyteCode] = set()
    by_code: dict[SoilAnalyteCode, float] = {}
    for item in results:
        if item.analyte_code in seen_analytes:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message=f"Duplicate analyte_code '{item.analyte_code.value}' in sample.",
                details={"analyte_code": item.analyte_code.value},
            )
        seen_analytes.add(item.analyte_code)

        if not math.isfinite(item.measured_value):
            raise AppError(
                status_code=422,
                code="invalid_input",
                message=f"{item.analyte_code.value} must be a finite number.",
            )
        spec = ANALYTE_SPECS[item.analyte_code.value]
        if item.measured_value < spec.min_val or (
            spec.max_val is not None and item.measured_value > spec.max_val
        ):
            raise AppError(
                status_code=422,
                code="invalid_input",
                message=(
                    f"{item.analyte_code.value} ({item.measured_value}) is outside valid "
                    f"agronomic range [{spec.min_val}, {spec.max_val or 'inf'}] {spec.unit}."
                ),
                details={"analyte_code": item.analyte_code.value},
            )
        by_code[item.analyte_code] = item.measured_value

    if (
        SoilAnalyteCode.CLAY_PCT in by_code
        and SoilAnalyteCode.SAND_PCT in by_code
        and SoilAnalyteCode.SILT_PCT in by_code
    ):
        tex_sum = (
            by_code[SoilAnalyteCode.CLAY_PCT]
            + by_code[SoilAnalyteCode.SAND_PCT]
            + by_code[SoilAnalyteCode.SILT_PCT]
        )
        if tex_sum < 97.0 or tex_sum > 103.0:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message=f"clay_pct + sand_pct + silt_pct sums to {tex_sum:.1f}%, outside [97, 103]%.",
                details={"texture_sum": round(tex_sum, 2)},
            )


def _sample_to_item(
    db: Session,
    sample: SoilSample,
    results: list[SoilLabResult],
    coords: tuple[float, float] | None = None,
) -> SoilSampleItem:
    if coords is not None:
        lon, lat = coords
    elif _db_is_postgresql(db):
        pt_row = db.execute(
            select(
                func.ST_X(sample.location).label("lon"),
                func.ST_Y(sample.location).label("lat"),
            )
        ).one()
        lon, lat = float(pt_row.lon), float(pt_row.lat)
    else:
        parsed = parse_point_element(sample.location)
        lon, lat = (parsed.lon, parsed.lat) if parsed else (0.0, 0.0)

    return SoilSampleItem(
        id=sample.id,
        parcel_id=sample.parcel_id,
        farm_id=sample.farm_id,
        sample_code=sample.sample_code,
        longitude=round(lon, 6),
        latitude=round(lat, 6),
        sampled_at=sample.sampled_at,
        depth_top_cm=sample.depth_top_cm,
        depth_bottom_cm=sample.depth_bottom_cm,
        lab_name=sample.lab_name,
        lab_report_id=sample.lab_report_id,
        lab_method=sample.lab_method,
        within_parcel_boundary=bool(sample.within_parcel_boundary),
        notes=sample.notes,
        results=[
            SoilLabResultItem(
                id=r.id,
                analyte_code=r.analyte_code,
                measured_value=r.measured_value,
                unit=r.unit,
                analytical_method=r.analytical_method,
            )
            for r in sorted(results, key=lambda x: x.analyte_code.value)
        ],
        created_at=_ensure_utc(sample.created_at),
        updated_at=_ensure_utc(sample.updated_at),
    )


def _load_sample_coords_batch(
    db: Session,
    samples: list[SoilSample],
) -> dict[uuid.UUID, tuple[float, float]]:
    if not samples:
        return {}
    if _db_is_postgresql(db):
        sample_ids = [s.id for s in samples]
        rows = db.execute(
            select(
                SoilSample.id,
                func.ST_X(SoilSample.location).label("lon"),
                func.ST_Y(SoilSample.location).label("lat"),
            ).where(SoilSample.id.in_(sample_ids))
        ).all()
        return {row.id: (float(row.lon), float(row.lat)) for row in rows}
    coords: dict[uuid.UUID, tuple[float, float]] = {}
    for s in samples:
        parsed = parse_point_element(s.location)
        coords[s.id] = (parsed.lon, parsed.lat) if parsed else (0.0, 0.0)
    return coords


def get_parcel_soil_estimates(
    db: Session,
    *,
    parcel: Parcel,
) -> SoilEstimatesResponse:
    """Return ONLY ISRIC SoilGrids v2.0 modeled baselines (global_model / ESTIMATED)."""
    now_utc = datetime.now(UTC)
    rows = list(
        db.execute(
            select(SoilEstimate)
            .where(
                SoilEstimate.parcel_id == parcel.id,
                SoilEstimate.provider == "soilgrids",
            )
            .order_by(SoilEstimate.property_code.asc(), SoilEstimate.depth_top_cm.asc())
        ).scalars().all()
    )
    latest_job = _latest_soil_job(db, parcel.id)

    if not rows:
        return SoilEstimatesResponse(
            data=SoilEstimatesData(
                parcel_id=parcel.id,
                status="not_synced",
                latest_job_status=latest_job.status if latest_job else None,
                latest_job_error_code=latest_job.error_code if latest_job else None,
                properties=[],
            ),
            provenance=ProvenanceEnvelope(
                data_kind=DataKind.GLOBAL_MODEL,
                epistemic_badge=EpistemicBadge.UNAVAILABLE,
                source_name="ISRIC SoilGrids v2.0 (250 m global baseline)",
                source_identifier=f"parcel:{parcel.id}:soilgrids:v2.0",
                source_citation=SOILGRIDS_CITATION,
                retrieved_at=now_utc,
                observed_at=now_utc,
                method_name="ISRIC SoilGrids v2.0 Quantile Random Forest baseline",
                method_version=SOILGRIDS_METHOD_VERSION,
                spatial_resolution_m=250.0,
                resampling_method=None,
                uncertainty=UncertaintySpec(
                    metric="q05_q95_interval",
                    value=None,
                    unit=None,
                    notes="SoilGrids 250 m baseline has not been synced for this parcel yet.",
                ),
                assumptions=[
                    "250 m global modeled soil prediction; never blended with physical lab_measured assays.",
                    "Does not measure live soil moisture.",
                ],
                missing_inputs=[],
                advisory_boundary_note=(
                    "SoilGrids v2.0 is a 250 m global modeled baseline, not a field laboratory test "
                    "and does not indicate live soil moisture."
                ),
            ),
        )

    by_prop: dict[SoilPropertyCode, list[SoilEstimate]] = {}
    for row in rows:
        by_prop.setdefault(row.property_code, []).append(row)

    depth_order = {label: idx for idx, (label, _, _) in enumerate(SOILGRIDS_DEPTHS)}
    series_list: list[SoilEstimatePropertySeries] = []
    for prop_code_str, spec in SOILGRIDS_PROPERTY_SPECS.items():
        prop_enum = SoilPropertyCode(prop_code_str)
        prop_rows = sorted(
            by_prop.get(prop_enum, []),
            key=lambda r: depth_order.get(r.depth_label.value, 99),
        )
        if not prop_rows:
            continue
        series_list.append(
            SoilEstimatePropertySeries(
                property_code=prop_enum,
                label=spec.label,
                unit=spec.conventional_unit,
                mapped_unit=spec.mapped_unit,
                depths=[
                    SoilEstimateDepthItem(
                        depth_label=r.depth_label,
                        depth_top_cm=r.depth_top_cm,
                        depth_bottom_cm=r.depth_bottom_cm,
                        mean_value=r.mean_value,
                        q05_value=r.q05_value,
                        q50_value=r.q50_value,
                        q95_value=r.q95_value,
                        uncertainty_value=r.uncertainty_value,
                        unit=r.unit,
                        mapped_unit=r.mapped_unit,
                        conversion_factor=r.conversion_factor,
                        status=r.status,
                        is_stale_cache=r.is_stale_cache,
                    )
                    for r in prop_rows
                ],
            )
        )

    topsoil_values = {
        r.property_code: r.mean_value
        for r in rows
        if r.depth_label == SoilDepthInterval.D0_5 and r.status == SoilEstimateStatus.AVAILABLE
    }
    inferred_texture = classify_usda_soil_texture(
        topsoil_values.get(SoilPropertyCode.CLAY),
        topsoil_values.get(SoilPropertyCode.SAND),
        topsoil_values.get(SoilPropertyCode.SILT),
    )

    available_count = sum(1 for r in rows if r.status == SoilEstimateStatus.AVAILABLE)
    is_stale = any(r.is_stale_cache for r in rows)
    status_str: Literal["ready", "unavailable"] = "ready" if available_count > 0 else "unavailable"
    badge = EpistemicBadge.ESTIMATED if available_count > 0 else EpistemicBadge.UNAVAILABLE

    first = rows[0]
    retrieved_at = max(_ensure_utc(r.retrieved_at) for r in rows)

    ph_top = next(
        (
            r
            for r in rows
            if r.property_code == SoilPropertyCode.PHH2O
            and r.depth_label == SoilDepthInterval.D0_5
            and r.q05_value is not None
            and r.q95_value is not None
        ),
        None,
    )
    unc_bounds = (
        UncertaintyBounds(lower=ph_top.q05_value, upper=ph_top.q95_value)
        if ph_top is not None and ph_top.q05_value is not None and ph_top.q95_value is not None
        else None
    )

    return SoilEstimatesResponse(
        data=SoilEstimatesData(
            parcel_id=parcel.id,
            provider=first.provider,
            provider_version=first.provider_version,
            spatial_cell_key=first.spatial_cell_key,
            query_lon=first.query_lon,
            query_lat=first.query_lat,
            spatial_resolution_m=first.spatial_resolution_m,
            status=status_str,
            inferred_topsoil_texture=inferred_texture,
            is_stale_cache=is_stale,
            latest_job_status=latest_job.status if latest_job else None,
            latest_job_error_code=latest_job.error_code if latest_job else None,
            properties=series_list,
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.GLOBAL_MODEL,
            epistemic_badge=badge,
            source_name="ISRIC SoilGrids v2.0 (250 m global baseline)",
            source_identifier=first.spatial_cell_key,
            source_citation=SOILGRIDS_CITATION,
            retrieved_at=retrieved_at,
            observed_at=retrieved_at,
            method_name="ISRIC SoilGrids v2.0 Quantile Random Forest baseline",
            method_version=SOILGRIDS_METHOD_VERSION,
            spatial_resolution_m=float(first.spatial_resolution_m),
            resampling_method=None,
            uncertainty=UncertaintySpec(
                metric="q05_q95_interval",
                value=unc_bounds,
                unit="pH" if unc_bounds is not None else None,
                notes=(
                    "Q0.05-Q0.95 prediction intervals provided per property and depth across "
                    "6 standard SoilGrids intervals (0-5 cm to 100-200 cm)."
                    if available_count > 0
                    else "All SoilGrids cells at this coordinate are masked (urban/water/no-data)."
                ),
            ),
            assumptions=[
                "250 m global modeled soil prediction; never blended with physical lab_measured assays.",
                "Does not measure live soil moisture.",
                "USDA topsoil texture class is inferred from 0-5 cm modeled clay/sand/silt fractions.",
            ],
            missing_inputs=[],
            advisory_boundary_note=(
                "SoilGrids v2.0 is a 250 m global modeled baseline, not a field laboratory test "
                "and does not indicate live soil moisture."
            ),
        ),
    )


def list_parcel_soil_samples(
    db: Session,
    *,
    parcel: Parcel,
    limit: int,
    offset: int,
) -> SoilSampleListResponse:
    """Return ONLY verified non-archived physical laboratory samples (lab_measured / MEASURED)."""
    now_utc = datetime.now(UTC)
    total = int(
        db.execute(
            select(func.count(SoilSample.id)).where(
                SoilSample.parcel_id == parcel.id,
                SoilSample.archived_at.is_(None),
            )
        ).scalar_one()
        or 0
    )

    samples = list(
        db.execute(
            select(SoilSample)
            .where(
                SoilSample.parcel_id == parcel.id,
                SoilSample.archived_at.is_(None),
            )
            .order_by(SoilSample.sampled_at.desc(), SoilSample.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).scalars().all()
    )

    sample_ids = [s.id for s in samples]
    results_by_sample: dict[uuid.UUID, list[SoilLabResult]] = {}
    if sample_ids:
        all_results = list(
            db.execute(
                select(SoilLabResult).where(SoilLabResult.sample_id.in_(sample_ids))
            ).scalars().all()
        )
        for res in all_results:
            results_by_sample.setdefault(res.sample_id, []).append(res)

    coords_map = _load_sample_coords_batch(db, samples)
    items = [
        _sample_to_item(
            db,
            s,
            results_by_sample.get(s.id, []),
            coords=coords_map.get(s.id),
        )
        for s in samples
    ]

    if samples:
        min_date = min(s.sampled_at for s in samples)
        max_date = max(s.sampled_at for s in samples)
        observed: datetime | ObservedTimeRange = ObservedTimeRange(
            start=datetime.combine(min_date, time(0, 0), tzinfo=UTC),
            end=datetime.combine(max_date, time(23, 59, 59), tzinfo=UTC),
        )
        retrieved_at = max(_ensure_utc(s.created_at) for s in samples)
        badge = EpistemicBadge.MEASURED
    else:
        observed = now_utc
        retrieved_at = now_utc
        badge = EpistemicBadge.UNAVAILABLE

    return SoilSampleListResponse(
        data=SoilSampleListData(
            parcel_id=parcel.id,
            items=items,
            total=total,
            limit=limit,
            offset=offset,
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.LAB_MEASURED,
            epistemic_badge=badge,
            source_name="Verified Field Laboratory Soil Assays",
            source_identifier=f"parcel:{parcel.id}:soil_samples",
            source_citation=LAB_MEASURED_CITATION,
            retrieved_at=retrieved_at,
            observed_at=observed,
            method_name="Geo-tagged physical soil core sampling and laboratory assay",
            method_version="soil-lab-sample-v1.0",
            spatial_resolution_m=None,
            resampling_method=None,
            uncertainty=UncertaintySpec(
                metric="lab_protocol",
                value=None,
                unit=None,
                notes=(
                    f"{total} verified sample(s) recorded; analytical precision depends on "
                    "the reporting laboratory method."
                    if total > 0
                    else "No laboratory soil samples uploaded for this parcel yet."
                ),
            ),
            assumptions=[
                "Laboratory assays remain strictly isolated from SoilGrids 250 m global_model estimates.",
            ],
            missing_inputs=[],
            advisory_boundary_note=(
                "Physical laboratory values apply to the sampled GPS coordinates and depth interval; "
                "consult a local agronomist before translating results into variable-rate amendments."
            ),
        ),
    )


def _create_sample_record(
    db: Session,
    *,
    parcel: Parcel,
    actor_user_id: uuid.UUID,
    sample_code: str,
    lon: float,
    lat: float,
    sampled_at: date,
    depth_top_cm: int,
    depth_bottom_cm: int,
    lab_name: str | None,
    lab_report_id: str | None,
    lab_method: str | None,
    notes: str | None,
    within_boundary: bool,
    results: list[SoilLabResultInput],
) -> tuple[SoilSample, list[SoilLabResult]]:
    sample = SoilSample(
        parcel_id=parcel.id,
        farm_id=parcel.farm_id,
        sample_code=sample_code,
        location=WKTElement(f"POINT({lon} {lat})", srid=4326),
        sampled_at=sampled_at,
        depth_top_cm=depth_top_cm,
        depth_bottom_cm=depth_bottom_cm,
        lab_name=lab_name,
        lab_report_id=lab_report_id,
        lab_method=lab_method,
        within_parcel_boundary=within_boundary,
        notes=notes,
        created_by_user_id=actor_user_id,
    )
    db.add(sample)
    db.flush()

    created_results: list[SoilLabResult] = []
    for item in results:
        spec = ANALYTE_SPECS[item.analyte_code.value]
        res = SoilLabResult(
            sample_id=sample.id,
            analyte_code=item.analyte_code,
            measured_value=float(item.measured_value),
            unit=spec.unit,
            analytical_method=item.analytical_method,
        )
        db.add(res)
        created_results.append(res)
    db.flush()
    return sample, created_results


def create_soil_sample(
    db: Session,
    *,
    parcel: Parcel,
    actor: User,
    payload: CreateSoilSampleRequest,
    request_id: str,
    ip_address: str,
) -> SoilSampleResponse:
    """Create a geo-tagged laboratory soil sample after PostGIS ST_DWithin validation."""
    _validate_sample_text_metadata(
        sample_code=payload.sample_code,
        lab_name=payload.lab_name,
        lab_report_id=payload.lab_report_id,
        lab_method=payload.lab_method,
        notes=payload.notes,
    )
    _validate_sample_inputs(
        sampled_at=payload.sampled_at,
        depth_top_cm=payload.depth_top_cm,
        depth_bottom_cm=payload.depth_bottom_cm,
        results=payload.results,
    )

    within_boundary, within_50m = _check_sample_spatial_proximity(
        db,
        parcel=parcel,
        lon=payload.longitude,
        lat=payload.latitude,
    )
    if not within_50m:
        raise AppError(
            status_code=422,
            code="invalid_input",
            message=(
                "Sample GPS point lies more than 50 m outside the parcel boundary "
                "(sample_point_outside_parcel)."
            ),
            details={"reason": "sample_point_outside_parcel"},
        )

    code_clean = payload.sample_code.strip()
    existing = db.execute(
        select(SoilSample.id).where(
            SoilSample.parcel_id == parcel.id,
            SoilSample.sample_code == code_clean,
            SoilSample.archived_at.is_(None),
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message=f"Sample code {code_clean!r} already exists on this parcel.",
            details={"sample_code": code_clean},
        )

    sample, created_results = _create_sample_record(
        db,
        parcel=parcel,
        actor_user_id=actor.id,
        sample_code=code_clean,
        lon=payload.longitude,
        lat=payload.latitude,
        sampled_at=payload.sampled_at,
        depth_top_cm=payload.depth_top_cm,
        depth_bottom_cm=payload.depth_bottom_cm,
        lab_name=payload.lab_name,
        lab_report_id=payload.lab_report_id,
        lab_method=payload.lab_method,
        notes=payload.notes,
        within_boundary=within_boundary,
        results=payload.results,
    )

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=parcel.farm_id,
        action="soil.sample.create",
        resource_type="soil_sample",
        resource_id=str(sample.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={
            "parcel_id": str(parcel.id),
            "sample_code": code_clean,
            "analyte_count": len(created_results),
            "within_parcel_boundary": within_boundary,
        },
    )
    db.commit()
    db.refresh(sample)
    for r in created_results:
        db.refresh(r)

    item = _sample_to_item(
        db,
        sample,
        created_results,
        coords=(payload.longitude, payload.latitude),
    )
    return SoilSampleResponse(
        data=item,
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.LAB_MEASURED,
            epistemic_badge=EpistemicBadge.MEASURED,
            source_name="Verified Field Laboratory Soil Assay",
            source_identifier=f"sample:{sample.sample_code}",
            source_citation=LAB_MEASURED_CITATION,
            retrieved_at=_ensure_utc(sample.created_at),
            observed_at=datetime.combine(sample.sampled_at, time(0, 0), tzinfo=UTC),
            method_name=sample.lab_method or "Physical laboratory soil assay",
            method_version="soil-lab-sample-v1.0",
            spatial_resolution_m=None,
            resampling_method=None,
            uncertainty=UncertaintySpec(
                metric="lab_protocol",
                value=None,
                unit=None,
                notes=(
                    "Point lies inside parcel boundary."
                    if within_boundary
                    else "Point lies within 50 m GPS drift buffer outside parcel polygon."
                ),
            ),
            assumptions=[],
            missing_inputs=[],
            advisory_boundary_note=(
                "Physical laboratory values apply to the sampled GPS coordinates and depth interval."
            ),
        ),
    )


def update_soil_sample(
    db: Session,
    *,
    sample: SoilSample,
    parcel: Parcel,
    actor: User,
    payload: UpdateSoilSampleRequest,
    request_id: str,
    ip_address: str,
) -> SoilSampleResponse:
    """Update a physical soil sample and optionally replace its measured analytes."""
    existing_coords = _load_sample_coords_batch(db, [sample]).get(sample.id, (0.0, 0.0))
    new_lon = payload.longitude if payload.longitude is not None else existing_coords[0]
    new_lat = payload.latitude if payload.latitude is not None else existing_coords[1]
    new_sampled_at = payload.sampled_at if payload.sampled_at is not None else sample.sampled_at
    new_top = payload.depth_top_cm if payload.depth_top_cm is not None else sample.depth_top_cm
    new_bottom = (
        payload.depth_bottom_cm if payload.depth_bottom_cm is not None else sample.depth_bottom_cm
    )

    existing_results = list(
        db.execute(select(SoilLabResult).where(SoilLabResult.sample_id == sample.id))
        .scalars()
        .all()
    )
    results_to_validate = (
        payload.results
        if payload.results is not None
        else [
            SoilLabResultInput(
                analyte_code=r.analyte_code,
                measured_value=r.measured_value,
                analytical_method=r.analytical_method,
            )
            for r in existing_results
        ]
    )
    _validate_sample_text_metadata(
        sample_code=payload.sample_code,
        lab_name=payload.lab_name,
        lab_report_id=payload.lab_report_id,
        lab_method=payload.lab_method,
        notes=payload.notes,
    )
    _validate_sample_inputs(
        sampled_at=new_sampled_at,
        depth_top_cm=new_top,
        depth_bottom_cm=new_bottom,
        results=results_to_validate,
    )

    if payload.longitude is not None or payload.latitude is not None:
        within_boundary, within_50m = _check_sample_spatial_proximity(
            db, parcel=parcel, lon=new_lon, lat=new_lat
        )
        if not within_50m:
            raise AppError(
                status_code=422,
                code="invalid_input",
                message=(
                    "Sample GPS point lies more than 50 m outside the parcel boundary "
                    "(sample_point_outside_parcel)."
                ),
                details={"reason": "sample_point_outside_parcel"},
            )
        sample.location = WKTElement(f"POINT({new_lon} {new_lat})", srid=4326)  # type: ignore[assignment]
        sample.within_parcel_boundary = within_boundary

    if payload.sample_code is not None:
        code_clean = payload.sample_code.strip()
        if code_clean != sample.sample_code:
            conflict = db.execute(
                select(SoilSample.id).where(
                    SoilSample.parcel_id == parcel.id,
                    SoilSample.sample_code == code_clean,
                    SoilSample.archived_at.is_(None),
                    SoilSample.id != sample.id,
                )
            ).scalar_one_or_none()
            if conflict is not None:
                raise AppError(
                    status_code=409,
                    code="duplicate_or_state_conflict",
                    message=f"Sample code {code_clean!r} already exists on this parcel.",
                    details={"sample_code": code_clean},
                )
            sample.sample_code = code_clean

    sample.sampled_at = new_sampled_at
    sample.depth_top_cm = new_top
    sample.depth_bottom_cm = new_bottom
    if "lab_name" in payload.model_fields_set:
        sample.lab_name = payload.lab_name
    if "lab_report_id" in payload.model_fields_set:
        sample.lab_report_id = payload.lab_report_id
    if "lab_method" in payload.model_fields_set:
        sample.lab_method = payload.lab_method
    if "notes" in payload.model_fields_set:
        sample.notes = payload.notes

    final_results = existing_results
    if payload.results is not None:
        for old_r in existing_results:
            db.delete(old_r)
        db.flush()
        final_results = []
        for item in payload.results:
            spec = ANALYTE_SPECS[item.analyte_code.value]
            new_r = SoilLabResult(
                sample_id=sample.id,
                analyte_code=item.analyte_code,
                measured_value=float(item.measured_value),
                unit=spec.unit,
                analytical_method=item.analytical_method,
            )
            db.add(new_r)
            final_results.append(new_r)
        db.flush()

    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=parcel.farm_id,
        action="soil.sample.update",
        resource_type="soil_sample",
        resource_id=str(sample.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"sample_code": sample.sample_code},
    )
    db.commit()
    db.refresh(sample)
    for r in final_results:
        db.refresh(r)

    sample_item = _sample_to_item(db, sample, final_results, coords=(new_lon, new_lat))
    return SoilSampleResponse(
        data=sample_item,
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.LAB_MEASURED,
            epistemic_badge=EpistemicBadge.MEASURED,
            source_name="Verified Field Laboratory Soil Assay",
            source_identifier=f"sample:{sample.sample_code}",
            source_citation=LAB_MEASURED_CITATION,
            retrieved_at=_ensure_utc(sample.updated_at),
            observed_at=datetime.combine(sample.sampled_at, time(0, 0), tzinfo=UTC),
            method_name=sample.lab_method or "Physical laboratory soil assay",
            method_version="soil-lab-sample-v1.0",
            spatial_resolution_m=None,
            resampling_method=None,
            uncertainty=UncertaintySpec(metric="lab_protocol", value=None, unit=None),
            assumptions=[],
            missing_inputs=[],
            advisory_boundary_note=(
                "Physical laboratory values apply to the sampled GPS coordinates and depth interval."
            ),
        ),
    )


def archive_soil_sample(
    db: Session,
    *,
    sample: SoilSample,
    parcel: Parcel,
    actor: User,
    request_id: str,
    ip_address: str,
) -> ArchiveSoilSampleResponse:
    """Soft-archive a physical soil sample."""
    now_utc = datetime.now(UTC)
    sample.archived_at = now_utc
    record_audit_event(
        db,
        actor_user_id=actor.id,
        farm_id=parcel.farm_id,
        action="soil.sample.archive",
        resource_type="soil_sample",
        resource_id=str(sample.id),
        request_id=request_id,
        ip_address=ip_address,
        detail={"sample_code": sample.sample_code},
    )
    db.commit()
    return ArchiveSoilSampleResponse(
        id=sample.id,
        archived=True,
        archived_at=now_utc,
    )


def import_soil_lab_csv(
    db: Session,
    *,
    parcel: Parcel,
    actor: User,
    payload: ImportLabCsvRequest,
    request_id: str,
    ip_address: str,
) -> ImportLabCsvResponse:
    """Validate and optionally commit bulk laboratory soil assays from CSV."""
    now_utc = datetime.now(UTC)
    parsed = parse_lab_csv(payload.csv_text, reference_date=now_utc.date())

    all_errors: list[CsvRowErrorItem] = [
        CsvRowErrorItem(
            row_number=e.row_number,
            column=e.column,
            code=e.code,
            message=e.message,
        )
        for e in parsed.errors
    ]

    existing_codes = set(
        db.execute(
            select(SoilSample.sample_code).where(
                SoilSample.parcel_id == parcel.id,
                SoilSample.archived_at.is_(None),
            )
        ).scalars().all()
    )

    ready_rows: list[tuple[object, bool]] = []
    for row in parsed.valid_rows:
        row_ok = True
        if row.sample_code in existing_codes:
            all_errors.append(
                CsvRowErrorItem(
                    row_number=row.row_number,
                    column="sample_code",
                    code="duplicate_sample_code",
                    message=f"Sample code '{row.sample_code}' already exists on this parcel.",
                )
            )
            row_ok = False

        within_boundary, within_50m = _check_sample_spatial_proximity(
            db,
            parcel=parcel,
            lon=row.longitude,
            lat=row.latitude,
        )
        if not within_50m:
            all_errors.append(
                CsvRowErrorItem(
                    row_number=row.row_number,
                    column="longitude",
                    code="sample_point_outside_parcel",
                    message=(
                        f"GPS ({row.longitude:.5f}, {row.latitude:.5f}) is more than 50 m "
                        "outside parcel boundary."
                    ),
                )
            )
            row_ok = False

        if row_ok:
            ready_rows.append((row, within_boundary))

    all_errors.sort(key=lambda e: (e.row_number, e.column))
    should_commit = (
        not payload.dry_run
        and len(ready_rows) > 0
        and (not payload.all_or_nothing or len(all_errors) == 0)
    )

    imported_items: list[SoilSampleItem] = []
    if should_commit:
        created_pairs: list[tuple[SoilSample, list[SoilLabResult], float, float]] = []
        for row_obj, within_boundary in ready_rows:
            # row_obj is ParsedLabSampleRow
            from loamgrid_core.soil.lab_csv_parser import ParsedLabSampleRow

            assert isinstance(row_obj, ParsedLabSampleRow)
            result_inputs = [
                SoilLabResultInput(
                    analyte_code=SoilAnalyteCode(code),
                    measured_value=val,
                    analytical_method=row_obj.lab_method,
                )
                for code, val in row_obj.analytes.items()
            ]
            sample, res_rows = _create_sample_record(
                db,
                parcel=parcel,
                actor_user_id=actor.id,
                sample_code=row_obj.sample_code,
                lon=row_obj.longitude,
                lat=row_obj.latitude,
                sampled_at=row_obj.sampled_at,
                depth_top_cm=row_obj.depth_top_cm,
                depth_bottom_cm=row_obj.depth_bottom_cm,
                lab_name=row_obj.lab_name,
                lab_report_id=row_obj.lab_report_id,
                lab_method=row_obj.lab_method,
                notes=row_obj.notes,
                within_boundary=within_boundary,
                results=result_inputs,
            )
            created_pairs.append((sample, res_rows, row_obj.longitude, row_obj.latitude))

        record_audit_event(
            db,
            actor_user_id=actor.id,
            farm_id=parcel.farm_id,
            action="soil.sample.import_csv",
            resource_type="soil_sample",
            resource_id=str(parcel.id),
            request_id=request_id,
            ip_address=ip_address,
            detail={
                "parcel_id": str(parcel.id),
                "imported_count": len(created_pairs),
                "skipped_count": max(0, parsed.total_rows - len(created_pairs)),
                "all_or_nothing": payload.all_or_nothing,
            },
        )
        db.commit()
        for sample, res_rows, lon, lat in created_pairs:
            db.refresh(sample)
            for r in res_rows:
                db.refresh(r)
            imported_items.append(_sample_to_item(db, sample, res_rows, coords=(lon, lat)))

    imported_count = len(imported_items)
    skipped_count = max(0, parsed.total_rows - imported_count)

    return ImportLabCsvResponse(
        data=ImportLabCsvData(
            dry_run=payload.dry_run,
            all_or_nothing=payload.all_or_nothing,
            total_rows=parsed.total_rows,
            valid_count=len(ready_rows),
            imported_count=imported_count,
            skipped_count=skipped_count,
            errors=all_errors,
            imported_samples=imported_items,
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.LAB_MEASURED,
            epistemic_badge=EpistemicBadge.MEASURED if imported_count > 0 else EpistemicBadge.PROVISIONAL,
            source_name="Laboratory Soil CSV Bulk Importer",
            source_identifier=f"parcel:{parcel.id}:lab_csv",
            source_citation=LAB_MEASURED_CITATION,
            retrieved_at=now_utc,
            observed_at=now_utc,
            method_name="Strict schema, physical bound, texture sum, and PostGIS ST_DWithin CSV validation",
            method_version=LAB_CSV_METHOD_VERSION,
            spatial_resolution_m=None,
            resampling_method=None,
            uncertainty=UncertaintySpec(
                metric="validation_summary",
                value=None,
                unit=None,
                notes=(
                    f"Dry run: {len(ready_rows)} valid, {len(all_errors)} error(s)."
                    if payload.dry_run
                    else f"Imported {imported_count} sample(s); skipped {skipped_count}."
                ),
            ),
            assumptions=[],
            missing_inputs=[],
            advisory_boundary_note=(
                "Imported laboratory values remain strictly separated from modeled SoilGrids 250 m predictions."
            ),
        ),
    )


def _match_soilgrids_depth(depth_top_cm: int, depth_bottom_cm: int) -> SoilDepthInterval:
    midpoint = (depth_top_cm + depth_bottom_cm) / 2.0
    for label, top_cm, bottom_cm in SOILGRIDS_DEPTHS:
        if top_cm <= midpoint < bottom_cm:
            return SoilDepthInterval(label)
    return SoilDepthInterval.D100_200


def get_parcel_soil_comparison(
    db: Session,
    *,
    parcel: Parcel,
) -> SoilComparisonResponse:
    """Return SoilGrids 250 m baseline and lab assays as separate objects + non-blended deltas."""
    baseline = get_parcel_soil_estimates(db, parcel=parcel)
    samples_resp = list_parcel_soil_samples(db, parcel=parcel, limit=100, offset=0)

    est_index: dict[tuple[SoilPropertyCode, SoilDepthInterval], SoilEstimateDepthItem] = {}
    for prop_series in baseline.data.properties:
        for depth_item in prop_series.depths:
            est_index[(prop_series.property_code, depth_item.depth_label)] = depth_item

    deltas: list[DepthAlignedDeltaItem] = []
    for sample in samples_resp.data.items:
        matched_depth = _match_soilgrids_depth(sample.depth_top_cm, sample.depth_bottom_cm)
        res_by_code = {r.analyte_code: r for r in sample.results}
        for sg_prop, lab_analyte, scale_to_sg_unit in _COMPARISON_PAIRS:
            lab_row = res_by_code.get(lab_analyte)
            if lab_row is None:
                continue
            sg_item = est_index.get((sg_prop, matched_depth))
            spec = SOILGRIDS_PROPERTY_SPECS[sg_prop.value]
            lab_in_sg_unit = round(lab_row.measured_value * scale_to_sg_unit, 4)
            sg_mean = sg_item.mean_value if sg_item is not None else None
            delta = round(lab_in_sg_unit - sg_mean, 4) if sg_mean is not None else None
            if sg_prop == SoilPropertyCode.SOC:
                conversion_note = (
                    "Lab organic_carbon_pct (%) scaled by * 10.0 to match SoilGrids soc (g/kg) "
                    "(equivalently SoilGrids soc g/kg / 10.0 = %); raw tables remain unblended."
                )
            else:
                conversion_note = (
                    f"Direct 1:1 comparison in {spec.conventional_unit} without unit scaling; "
                    "raw tables remain unblended."
                )

            deltas.append(
                DepthAlignedDeltaItem(
                    property_code=sg_prop,
                    analyte_code=lab_analyte,
                    property_label=spec.label,
                    unit=spec.conventional_unit,
                    comparison_unit=spec.conventional_unit,
                    conversion_note=conversion_note,
                    sample_id=sample.id,
                    sample_code=sample.sample_code,
                    sampled_at=sample.sampled_at,
                    sample_depth_label=f"{sample.depth_top_cm}-{sample.depth_bottom_cm} cm",
                    matched_soilgrids_depth_label=matched_depth,
                    soilgrids_mean_value=sg_mean,
                    soilgrids_q05_value=sg_item.q05_value if sg_item is not None else None,
                    soilgrids_q95_value=sg_item.q95_value if sg_item is not None else None,
                    lab_measured_value=lab_in_sg_unit,
                    delta_measured_minus_estimated=delta,
                )
            )

    return SoilComparisonResponse(
        modeled_baseline=baseline,
        measured_lab_samples=samples_resp,
        depth_aligned_deltas=deltas,
    )


def evaluate_parcel_nutrient_balance(
    db: Session,
    *,
    parcel: Parcel,
    payload: NutrientBalanceRequest,
) -> NutrientBalanceResponse:
    """Evaluate partial crop-removal nutrient balance for a parcel without silent zeros."""
    now_utc = datetime.now(UTC)
    resolved_slug = payload.crop_slug
    if not resolved_slug:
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
        if active_season is not None and active_season.crop_preset_id is not None:
            preset = db.get(CropPreset, active_season.crop_preset_id)
            if preset is not None:
                resolved_slug = preset.slug

    result = compute_partial_nutrient_balance(
        crop_slug=resolved_slug,
        target_yield_t_ha=payload.target_yield_t_ha,
        applied_n_kg_ha=payload.applied_n_kg_ha,
        applied_p2o5_kg_ha=payload.applied_p2o5_kg_ha,
        applied_k2o_kg_ha=payload.applied_k2o_kg_ha,
        area_ha=float(parcel.area_ha),
    )

    badge = (
        EpistemicBadge.ESTIMATED
        if result.status == "computed"
        else EpistemicBadge.INSUFFICIENT_INPUTS
    )

    return NutrientBalanceResponse(
        data=NutrientBalanceData(
            parcel_id=parcel.id,
            status=result.status,
            crop_slug=result.crop_slug,
            crop_name=result.crop_name,
            harvested_part=result.harvested_part,
            nitrogen_fixing=result.nitrogen_fixing,
            target_yield_t_ha=result.target_yield_t_ha,
            area_ha=result.area_ha,
            lines=[
                NutrientBalanceLineItem(
                    nutrient=line.nutrient,
                    removal_coeff_kg_per_tonne=line.removal_coeff_kg_per_tonne,
                    crop_removal_kg_ha=line.crop_removal_kg_ha,
                    crop_removal_parcel_kg=line.crop_removal_parcel_kg,
                    applied_kg_ha=line.applied_kg_ha,
                    applied_parcel_kg=line.applied_parcel_kg,
                    net_balance_kg_ha=line.net_balance_kg_ha,
                    net_balance_parcel_kg=line.net_balance_parcel_kg,
                )
                for line in result.lines
            ],
            missing_inputs=result.missing_inputs,
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.GLOBAL_MODEL,
            epistemic_badge=badge,
            source_name="IPNI & FAO Crop Nutrient Removal Baselines",
            source_identifier=f"crop_removal:{result.crop_slug or 'unconfigured'}",
            source_citation=NUTRIENT_REMOVAL_CITATION,
            retrieved_at=now_utc,
            observed_at=now_utc,
            method_name="Partial input-minus-removal macronutrient balance (N, P2O5, K2O)",
            method_version=NUTRIENT_BALANCE_METHOD_VERSION,
            spatial_resolution_m=None,
            resampling_method=None,
            uncertainty=UncertaintySpec(
                metric="uncalibrated_coefficients",
                value=None,
                unit="kg/ha",
                notes=(
                    "Missing inputs: " + ", ".join(result.missing_inputs)
                    if result.missing_inputs
                    else "All macronutrient applied rates provided."
                ),
            ),
            assumptions=result.assumptions,
            missing_inputs=result.missing_inputs,
            advisory_boundary_note=NUTRIENT_BALANCE_ADVISORY_NOTE,
        ),
    )
