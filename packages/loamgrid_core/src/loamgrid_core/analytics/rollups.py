# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import math
import re
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from loamgrid_core.agromet.fao56 import DEFAULT_ROOT_ZONE_TAW_MM
from loamgrid_core.models.analytics import (
    CropRotationFamily,
    RollupCalibrationStatus,
    SeasonRollup,
)
from loamgrid_core.models.operations import (
    ApplicationLog,
    CostEntry,
    HarvestRecord,
    InputCatalogItem,
    MeasurementUnit,
    OperationType,
)
from loamgrid_core.models.parcels import CropPreset, Parcel, ParcelStatus, Season, SeasonStatus
from loamgrid_core.models.research import ParcelCalibration
from loamgrid_core.models.satellite import (
    IndexSummary,
    SatelliteScene,
    SatelliteSceneStatus,
    SpectralIndexCode,
)
from loamgrid_core.models.scouting import FieldEvent
from loamgrid_core.models.weather import WaterBalance, WaterBalanceStatus
from loamgrid_core.operations.accounting import (
    CostLedgerInput,
    HarvestLedgerInput,
    compute_currency_economics_summary,
    quantize_mm,
    quantize_money,
    quantize_qty,
    to_decimal,
)

MULTI_SEASON_METHOD_VERSION = "multi-season-analytics-v1.0"

_ZERO = Decimal("0")
_TEN = Decimal("10")
_HUNDRED = Decimal("100")
_THOUSAND = Decimal("1000")
_PCT_Q = Decimal("0.01")
_NON_SLUG_RE = re.compile(r"[^a-z0-9]+")

_CEREAL_TOKENS = frozenset(
    {
        "wheat",
        "maize",
        "corn",
        "rice",
        "paddy",
        "barley",
        "sorghum",
        "millet",
        "oat",
        "oats",
        "rye",
        "triticale",
        "teff",
    }
)
_LEGUME_TOKENS = frozenset(
    {
        "soybean",
        "soy",
        "groundnut",
        "peanut",
        "chickpea",
        "lentil",
        "alfalfa",
        "pea",
        "peas",
        "bean",
        "beans",
        "clover",
        "cowpea",
        "pigeonpea",
        "mung",
        "lupin",
        "vetch",
    }
)
_OILSEED_TOKENS = frozenset(
    {
        "sunflower",
        "canola",
        "mustard",
        "rapeseed",
        "sesame",
        "safflower",
        "linseed",
        "flax",
    }
)
_FIBER_TOKENS = frozenset({"cotton", "jute", "hemp", "kenaf"})
_ROOT_TUBER_TOKENS = frozenset(
    {"potato", "sugarbeet", "beet", "cassava", "yam", "sweetpotato", "taro"}
)
_VEGETABLE_TOKENS = frozenset(
    {
        "tomato",
        "onion",
        "pepper",
        "chili",
        "cabbage",
        "carrot",
        "lettuce",
        "eggplant",
        "okra",
        "cucumber",
        "spinach",
        "garlic",
        "broccoli",
    }
)
_FORAGE_TOKENS = frozenset(
    {"forage", "pasture", "hay", "silage", "berseem", "ryegrass", "fescue", "sudangrass"}
)


def normalize_crop_slug(raw: str) -> str:
    """Normalize a crop name or preset slug into a stable lowercase snake-case slug."""
    cleaned = _NON_SLUG_RE.sub("_", raw.strip().lower()).strip("_")
    return (cleaned or "other")[:80]


def infer_crop_family(crop_slug: str) -> CropRotationFamily:
    """Map a normalized crop slug or crop name deterministically to an agronomic family."""
    normalized = normalize_crop_slug(crop_slug)
    tokens = set(normalized.split("_"))

    def _matches(vocab: frozenset[str]) -> bool:
        if tokens & vocab:
            return True
        return any(tok in normalized for tok in vocab)

    if _matches(_CEREAL_TOKENS):
        return CropRotationFamily.CEREAL
    if _matches(_LEGUME_TOKENS):
        return CropRotationFamily.LEGUME
    if _matches(_OILSEED_TOKENS):
        return CropRotationFamily.OILSEED
    if _matches(_FIBER_TOKENS):
        return CropRotationFamily.FIBER
    if _matches(_ROOT_TUBER_TOKENS):
        return CropRotationFamily.ROOT_TUBER
    if _matches(_VEGETABLE_TOKENS):
        return CropRotationFamily.VEGETABLE
    if _matches(_FORAGE_TOKENS):
        return CropRotationFamily.FORAGE
    return CropRotationFamily.OTHER


def compute_trapezoidal_integrated_ndvi(
    dated_ready_ndvi: Sequence[tuple[date, float]],
) -> float | None:
    """Compute trapezoidal integrated NDVI (NDVI-days) across >= 2 ready scenes."""
    grouped: dict[date, list[float]] = defaultdict(list)
    for dt, val in dated_ready_ndvi:
        if val is None or not math.isfinite(float(val)):
            continue
        grouped[dt].append(float(val))

    if not grouped:
        return None

    # Count total valid ready scenes; require at least 2 scenes
    total_valid = sum(len(vals) for vals in grouped.values())
    if total_valid < 2:
        return None

    ordered_dates = sorted(grouped.keys())
    if len(ordered_dates) < 2:
        return 0.0

    averaged: list[tuple[date, float]] = [
        (dt, sum(grouped[dt]) / len(grouped[dt])) for dt in ordered_dates
    ]
    total_area = 0.0
    for idx in range(len(averaged) - 1):
        d0, v0 = averaged[idx]
        d1, v1 = averaged[idx + 1]
        delta_days = (d1 - d0).days
        if delta_days > 0:
            total_area += ((v0 + v1) / 2.0) * float(delta_days)

    return round(total_area, 3)


def compute_water_use_efficiency(
    total_harvest_kg: Decimal | None,
    effective_precip_mm: Decimal | None,
    irrigation_mm: Decimal | None,
    area_ha: Decimal,
) -> Decimal | None:
    """Compute FAO crop water productivity (kg/m3) strictly when harvest and water > 0."""
    if total_harvest_kg is None:
        return None
    harvest_kg = to_decimal(total_harvest_kg)
    area = to_decimal(area_ha)
    if harvest_kg <= _ZERO or area <= _ZERO:
        return None

    eff_p = to_decimal(effective_precip_mm) if effective_precip_mm is not None else _ZERO
    irrig = to_decimal(irrigation_mm) if irrigation_mm is not None else _ZERO
    total_water_mm = eff_p + irrig
    if total_water_mm <= _ZERO:
        return None

    total_water_m3 = total_water_mm * _TEN * area
    if total_water_m3 <= _ZERO:
        return None
    return quantize_qty(harvest_kg / total_water_m3)


def compute_yoy_delta(
    current: Decimal | None,
    previous: Decimal | None,
) -> dict[str, Decimal | None] | None:
    """Compute exact Decimal absolute and percentage year-over-year delta."""
    if current is None or previous is None:
        return None
    cur = to_decimal(current)
    prev = to_decimal(previous)
    abs_delta = quantize_qty(cur - prev)
    if prev == _ZERO:
        pct_delta: Decimal | None = None
    else:
        pct_delta = ((cur - prev) / abs(prev) * _HUNDRED).quantize(_PCT_Q, rounding=ROUND_HALF_UP)
    return {
        "absolute_delta": abs_delta,
        "pct_delta": pct_delta,
    }


@dataclass(frozen=True, slots=True)
class RotationSeasonPoint:
    """Chronological parcel-season point used for crop-rotation sequence analysis."""

    season_id: uuid.UUID
    season_year: int
    crop_name: str
    crop_slug: str
    crop_family: CropRotationFamily
    sowing_date: date | None = None
    yield_t_ha: Decimal | None = None
    calibration_status: str = RollupCalibrationStatus.DEFAULT_UNCALIBRATED.value


@dataclass(frozen=True, slots=True)
class RotationStreak:
    """Detected consecutive same-crop streak (>= 2 consecutive seasons)."""

    crop_slug: str
    crop_name: str
    start_year: int
    end_year: int
    season_count: int


@dataclass(frozen=True, slots=True)
class ParcelRotationSummary:
    """Non-prescriptive parcel crop-rotation sequence and streak summary."""

    ordered_seasons: list[RotationSeasonPoint]
    total_seasons: int
    distinct_crops: list[str]
    distinct_families: list[CropRotationFamily]
    consecutive_same_crop_count: int
    streaks: list[RotationStreak] = field(default_factory=list)
    observations: list[str] = field(default_factory=list)


def analyze_parcel_crop_rotation(
    ordered_seasons: Sequence[RotationSeasonPoint],
) -> ParcelRotationSummary:
    """Analyze chronological crop sequence for diversity and consecutive same-crop streaks."""
    sorted_pts = sorted(
        ordered_seasons,
        key=lambda pt: (pt.season_year, pt.sowing_date or date.min, pt.crop_slug),
    )
    if not sorted_pts:
        return ParcelRotationSummary(
            ordered_seasons=[],
            total_seasons=0,
            distinct_crops=[],
            distinct_families=[],
            consecutive_same_crop_count=0,
            streaks=[],
            observations=[],
        )

    distinct_crops = list(dict.fromkeys(pt.crop_slug for pt in sorted_pts))
    distinct_families = list(dict.fromkeys(pt.crop_family for pt in sorted_pts))

    streaks: list[RotationStreak] = []
    run_start = 0
    for idx in range(1, len(sorted_pts) + 1):
        is_break = (
            idx == len(sorted_pts)
            or sorted_pts[idx].crop_slug != sorted_pts[run_start].crop_slug
        )
        if is_break:
            run_len = idx - run_start
            if run_len >= 2:
                first_pt = sorted_pts[run_start]
                last_pt = sorted_pts[idx - 1]
                streaks.append(
                    RotationStreak(
                        crop_slug=first_pt.crop_slug,
                        crop_name=first_pt.crop_name,
                        start_year=first_pt.season_year,
                        end_year=last_pt.season_year,
                        season_count=run_len,
                    )
                )
            run_start = idx

    max_streak = max((s.season_count for s in streaks), default=0)
    observations = [
        (
            f"Same crop ({s.crop_name}) recorded for {s.season_count} consecutive seasons "
            "— review rotation balance and soil health."
        )
        for s in streaks
    ]

    return ParcelRotationSummary(
        ordered_seasons=sorted_pts,
        total_seasons=len(sorted_pts),
        distinct_crops=distinct_crops,
        distinct_families=distinct_families,
        consecutive_same_crop_count=max_streak,
        streaks=streaks,
        observations=observations,
    )


@dataclass(frozen=True, slots=True)
class RollupRefreshResult:
    """Summary counts returned by recompute_season_rollups."""

    farm_id: uuid.UUID
    seasons_computed: int
    stale_cleared: int
    orphans_deleted: int
    computed_at: datetime


_CAL_ASSUMP_RE = re.compile(
    r"Calibrated TAW\s*=\s*([0-9]+(?:\.[0-9]+)?)\s*mm\s*\(([^,)]+)(?:,\s*calibration_id=([0-9a-fA-F-]+))?\)",
    re.IGNORECASE,
)
_ROOT_TAW_ASSUMP_RE = re.compile(
    r"Root-zone TAW\s*=\s*([0-9]+(?:\.[0-9]+)?)\s*mm\s*\(source:\s*([^)]+)\)",
    re.IGNORECASE,
)
_UNCAL_ASSUMP_RE = re.compile(
    r"Uncalibrated default root-zone TAW\s*=\s*([0-9]+(?:\.[0-9]+)?)\s*mm\s*\(source:\s*([^);]+)\)",
    re.IGNORECASE,
)


def _safe_zoneinfo(tz_name: str | None) -> ZoneInfo:
    if not tz_name:
        return ZoneInfo("UTC")
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _build_parcel_season_windows(
    parcel_seasons: Sequence[Season],
    max_harvest_by_season: dict[uuid.UUID, date],
) -> dict[uuid.UUID, tuple[date, date]]:
    """Compute non-overlapping [start, end] windows, capping open seasons at next_sowing_date - 1d."""
    ordered = sorted(
        parcel_seasons,
        key=lambda s: (s.sowing_date or date(int(s.season_year), 1, 1), s.created_at, s.id),
    )
    windows: dict[uuid.UUID, tuple[date, date]] = {}
    for idx, season in enumerate(ordered):
        start_d = season.sowing_date or date(int(season.season_year), 1, 1)
        max_h = max_harvest_by_season.get(season.id)
        next_sowing: date | None = None
        for nxt in ordered[idx + 1 :]:
            if nxt.sowing_date is not None and nxt.sowing_date > start_d:
                next_sowing = nxt.sowing_date
                break

        if season.expected_harvest_date is not None:
            end_d = season.expected_harvest_date
        elif max_h is not None and max_h >= start_d:
            end_d = max_h
        elif next_sowing is not None:
            end_d = next_sowing - timedelta(days=1)
        elif season.sowing_date is not None:
            end_d = max(
                date(int(season.season_year), 12, 31),
                season.sowing_date + timedelta(days=240),
            )
        else:
            end_d = date(int(season.season_year), 12, 31)

        if end_d < start_d:
            end_d = start_d
        windows[season.id] = (start_d, end_d)
    return windows


def _parse_wb_calibration_evidence(
    wb: WaterBalance,
    valid_cal_ids: set[uuid.UUID],
) -> tuple[RollupCalibrationStatus, str, float, uuid.UUID | None] | None:
    """Extract historical calibration status, source, TAW, and calibration_id from WaterBalance."""
    assumptions = wb.assumptions_json if isinstance(wb.assumptions_json, list) else []
    for entry in assumptions:
        if isinstance(entry, dict):
            src = str(entry.get("taw_source") or "").strip()
            taw_raw = entry.get("taw_mm")
            if src and taw_raw is not None:
                taw_val = float(taw_raw)
                if src == "default_uncalibrated":
                    return (
                        RollupCalibrationStatus.DEFAULT_UNCALIBRATED,
                        "default_uncalibrated",
                        taw_val,
                        None,
                    )
                raw_cid = entry.get("calibration_id")
                cid: uuid.UUID | None = None
                if raw_cid:
                    try:
                        parsed_cid = uuid.UUID(str(raw_cid))
                        if parsed_cid in valid_cal_ids:
                            cid = parsed_cid
                    except ValueError:
                        cid = None
                return (RollupCalibrationStatus.CALIBRATED, src, taw_val, cid)
            continue

        text_entry = str(entry)
        m_cal = _CAL_ASSUMP_RE.search(text_entry)
        if m_cal:
            taw_val = float(m_cal.group(1))
            src = m_cal.group(2).strip()
            cid = None
            if m_cal.group(3):
                try:
                    parsed_cid = uuid.UUID(m_cal.group(3))
                    if parsed_cid in valid_cal_ids:
                        cid = parsed_cid
                except ValueError:
                    cid = None
            if src == "default_uncalibrated":
                return (
                    RollupCalibrationStatus.DEFAULT_UNCALIBRATED,
                    "default_uncalibrated",
                    taw_val,
                    None,
                )
            return (RollupCalibrationStatus.CALIBRATED, src, taw_val, cid)

        m_root = _ROOT_TAW_ASSUMP_RE.search(text_entry)
        if m_root:
            taw_val = float(m_root.group(1))
            src = m_root.group(2).strip()
            if src == "default_uncalibrated":
                return (
                    RollupCalibrationStatus.DEFAULT_UNCALIBRATED,
                    "default_uncalibrated",
                    taw_val,
                    None,
                )
            return (RollupCalibrationStatus.CALIBRATED, src, taw_val, None)

        m_uncal = _UNCAL_ASSUMP_RE.search(text_entry)
        if m_uncal:
            taw_val = float(m_uncal.group(1))
            src = m_uncal.group(2).strip() or "default_uncalibrated"
            return (RollupCalibrationStatus.DEFAULT_UNCALIBRATED, src, taw_val, None)

    return None


def _resolve_season_calibration(
    *,
    season: Season,
    s_wb: Sequence[WaterBalance],
    season_cal_by_sid: dict[uuid.UUID, ParcelCalibration],
    parcel_cal_by_pid: dict[uuid.UUID, ParcelCalibration],
    valid_cal_ids: set[uuid.UUID],
) -> tuple[RollupCalibrationStatus, str, float, uuid.UUID | None, str]:
    """Resolve truthful season calibration without retroactively rewriting historical seasons."""
    season_cal = season_cal_by_sid.get(season.id)
    if s_wb:
        latest_wb = max(s_wb, key=lambda r: (r.balance_date, r.computed_at))
        wb_evidence = _parse_wb_calibration_evidence(latest_wb, valid_cal_ids)
        if wb_evidence is not None:
            cal_status, cal_source, taw_used, cal_id = wb_evidence
            if (
                cal_status == RollupCalibrationStatus.DEFAULT_UNCALIBRATED
                and season_cal is not None
            ):
                taw_val = (
                    float(season_cal.taw_mm)
                    if season_cal.taw_mm is not None
                    else DEFAULT_ROOT_ZONE_TAW_MM
                )
                return (
                    RollupCalibrationStatus.CALIBRATED,
                    season_cal.calibration_source.value,
                    taw_val,
                    season_cal.id,
                    (
                        f"Water balance calibrated using season-scoped {season_cal.calibration_source.value} "
                        f"(TAW={taw_val:.1f} mm)."
                    ),
                )
            note = (
                f"Water balance calibrated using {cal_source} (TAW={taw_used:.1f} mm) from persisted water_balances."
                if cal_status == RollupCalibrationStatus.CALIBRATED
                else (
                    f"Water balance ran with uncalibrated default root-zone TAW ({taw_used:.1f} mm) "
                    "recorded in persisted water_balances."
                )
            )
            return cal_status, cal_source, taw_used, cal_id, note

        # Computed water_balances exist without explicit TAW tag: honor season-scoped override only,
        # never retroactively applying a later parcel-wide calibration (season_id IS NULL).
        if season_cal is not None:
            taw_val = (
                float(season_cal.taw_mm)
                if season_cal.taw_mm is not None
                else DEFAULT_ROOT_ZONE_TAW_MM
            )
            return (
                RollupCalibrationStatus.CALIBRATED,
                season_cal.calibration_source.value,
                taw_val,
                season_cal.id,
                (
                    f"Water balance calibrated using season-scoped {season_cal.calibration_source.value} "
                    f"(TAW={taw_val:.1f} mm)."
                ),
            )
        return (
            RollupCalibrationStatus.DEFAULT_UNCALIBRATED,
            "default_uncalibrated",
            DEFAULT_ROOT_ZONE_TAW_MM,
            None,
            (
                f"Water balance uses uncalibrated default root-zone TAW "
                f"({DEFAULT_ROOT_ZONE_TAW_MM:.1f} mm); parcel-wide calibrations are not back-projected."
            ),
        )

    # No computed water_balances exist yet: fall back to season-scoped or parcel-wide calibration.
    fallback_cal = season_cal or parcel_cal_by_pid.get(season.parcel_id)
    if fallback_cal is not None:
        taw_val = (
            float(fallback_cal.taw_mm)
            if fallback_cal.taw_mm is not None
            else DEFAULT_ROOT_ZONE_TAW_MM
        )
        scope_label = "season-scoped" if fallback_cal.season_id is not None else "parcel-wide"
        return (
            RollupCalibrationStatus.CALIBRATED,
            fallback_cal.calibration_source.value,
            taw_val,
            fallback_cal.id,
            (
                f"No computed water_balances persisted yet; fallback resolved from active "
                f"{scope_label} {fallback_cal.calibration_source.value} calibration (TAW={taw_val:.1f} mm)."
            ),
        )

    return (
        RollupCalibrationStatus.DEFAULT_UNCALIBRATED,
        "default_uncalibrated",
        DEFAULT_ROOT_ZONE_TAW_MM,
        None,
        (
            f"No computed water_balances persisted yet; fallback uses uncalibrated default "
            f"root-zone TAW ({DEFAULT_ROOT_ZONE_TAW_MM:.1f} mm)."
        ),
    )


def _assign_unlinked_to_season(
    record_date: date,
    parcel_seasons: Sequence[Season],
    windows_by_season: dict[uuid.UUID, tuple[date, date]],
    *,
    preferred_crop_slug: str | None = None,
    slug_by_season: dict[uuid.UUID, str] | None = None,
) -> uuid.UUID | None:
    """Assign an unlinked record to at most one unambiguous season without double counting."""
    candidates: list[Season] = []
    for s in parcel_seasons:
        w_start, w_end = windows_by_season[s.id]
        if w_start <= record_date <= w_end:
            if (
                preferred_crop_slug is not None
                and slug_by_season is not None
                and slug_by_season.get(s.id) != preferred_crop_slug
            ):
                continue
            candidates.append(s)

    if len(candidates) == 1:
        return candidates[0].id
    if len(candidates) > 1:
        sown_candidates = [
            s for s in candidates if s.sowing_date is not None and s.sowing_date <= record_date
        ]
        if len(sown_candidates) == 1:
            return sown_candidates[0].id
        if len(sown_candidates) > 1:
            # Pick the most recent sowing date strictly if unique
            sown_candidates.sort(key=lambda s: s.sowing_date or date.min, reverse=True)
            if sown_candidates[0].sowing_date != sown_candidates[1].sowing_date:
                return sown_candidates[0].id
    return None


def _build_rollup_economics(
    *,
    cur_costs: Sequence[CostLedgerInput],
    cur_harvests: Sequence[HarvestLedgerInput],
    parcel_area_ha: Decimal,
) -> list[dict[str, Any]]:
    """Build exact 2-decimal string JSONB economics entries strictly isolated by currency_code."""
    costs_by_cur: dict[str, list[CostLedgerInput]] = defaultdict(list)
    for c in cur_costs:
        costs_by_cur[c.currency_code.strip().upper()].append(c)

    priced_by_cur: dict[str, list[HarvestLedgerInput]] = defaultdict(list)
    for h in cur_harvests:
        if h.gross_revenue is not None and h.currency_code:
            priced_by_cur[h.currency_code.strip().upper()].append(h)

    breakdowns = compute_currency_economics_summary(cur_costs, cur_harvests, parcel_area_ha)
    out: list[dict[str, Any]] = []
    for b in breakdowns:
        code = b.currency_code
        has_costs = bool(costs_by_cur.get(code))
        has_revenue = bool(priced_by_cur.get(code))

        direct_cost_str = str(quantize_money(b.direct_parcel_cost)) if has_costs else None
        cost_per_ha_str = (
            str(quantize_money(b.direct_parcel_cost / parcel_area_ha))
            if (has_costs and parcel_area_ha > _ZERO)
            else None
        )
        gross_rev_str = (
            str(quantize_money(b.total_gross_revenue))
            if (has_revenue and b.total_gross_revenue is not None)
            else None
        )
        rev_per_ha_str = (
            str(quantize_money(b.total_gross_revenue / parcel_area_ha))
            if (has_revenue and b.total_gross_revenue is not None and parcel_area_ha > _ZERO)
            else None
        )

        if has_costs and has_revenue:
            econ_status = "computed"
            net_margin_val = quantize_money(
                (b.total_gross_revenue or _ZERO) - b.direct_parcel_cost
            )
            net_margin_str: str | None = str(net_margin_val)
            margin_per_ha_str: str | None = (
                str(quantize_money(net_margin_val / parcel_area_ha))
                if parcel_area_ha > _ZERO
                else None
            )
            breakeven_str: str | None = (
                str(quantize_qty(b.breakeven_yield_t_ha))
                if b.breakeven_yield_t_ha is not None
                else None
            )
        elif has_costs and not has_revenue:
            econ_status = "cost_only_missing_revenue"
            net_margin_str = None
            margin_per_ha_str = None
            breakeven_str = None
        else:
            econ_status = "revenue_only_missing_cost"
            net_margin_str = None
            margin_per_ha_str = None
            breakeven_str = None

        out.append(
            {
                "currency_code": code,
                "direct_cost": direct_cost_str,
                "cost_per_ha": cost_per_ha_str,
                "gross_revenue": gross_rev_str,
                "revenue_per_ha": rev_per_ha_str,
                "net_margin": net_margin_str,
                "margin_per_ha": margin_per_ha_str,
                "breakeven_yield_t_ha": breakeven_str,
                "economics_status": econ_status,
            }
        )
    return out


def recompute_season_rollups(
    db: Session,
    farm_id: uuid.UUID,
    *,
    parcel_id: uuid.UUID | None = None,
    season_id: uuid.UUID | None = None,
    stale_only: bool = False,
    farm_timezone: str | None = None,
) -> RollupRefreshResult:
    """Materialize or refresh season_rollups using advisory locks, batched queries, and Decimal math."""
    now_utc = datetime.now(UTC)
    bind = db.get_bind()
    dialect_name = bind.dialect.name if bind is not None else "postgresql"
    if dialect_name == "postgresql":
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
            {"lock_key": f"season_rollups:{farm_id}"},
        )

    parcel_stmt = select(Parcel).where(
        Parcel.farm_id == farm_id,
        Parcel.archived_at.is_(None),
        Parcel.status != ParcelStatus.ARCHIVED,
    )
    if parcel_id is not None:
        parcel_stmt = parcel_stmt.where(Parcel.id == parcel_id)
    parcels = list(db.execute(parcel_stmt).scalars().all())
    parcel_by_id = {p.id: p for p in parcels}
    active_parcel_ids = set(parcel_by_id.keys())

    seasons: list[Season] = []
    if active_parcel_ids:
        season_stmt = select(Season).where(
            Season.farm_id == farm_id,
            Season.archived_at.is_(None),
            Season.status != SeasonStatus.ARCHIVED,
            Season.parcel_id.in_(active_parcel_ids),
        )
        if season_id is not None:
            season_stmt = season_stmt.where(Season.id == season_id)
        seasons = list(db.execute(season_stmt).scalars().all())

    active_season_ids = {s.id for s in seasons}

    # Fetch existing rollup freshness + prune orphans in one round trip
    existing_stmt = select(SeasonRollup.id, SeasonRollup.season_id, SeasonRollup.is_stale).where(
        SeasonRollup.farm_id == farm_id,
    )
    if parcel_id is not None:
        existing_stmt = existing_stmt.where(SeasonRollup.parcel_id == parcel_id)
    if season_id is not None:
        existing_stmt = existing_stmt.where(SeasonRollup.season_id == season_id)
    existing_rows = db.execute(existing_stmt).all()

    orphan_ids = [rid for rid, sid, _ in existing_rows if sid not in active_season_ids]
    orphans_deleted = 0
    if orphan_ids:
        orphan_res = db.execute(delete(SeasonRollup).where(SeasonRollup.id.in_(orphan_ids)))
        orphans_deleted = int(getattr(orphan_res, "rowcount", 0) or 0)

    if not seasons:
        return RollupRefreshResult(
            farm_id=farm_id,
            seasons_computed=0,
            stale_cleared=0,
            orphans_deleted=orphans_deleted,
            computed_at=now_utc,
        )

    existing_stale_map = {
        sid: bool(is_stale) for _, sid, is_stale in existing_rows if sid in active_season_ids
    }

    if stale_only:
        target_seasons = [
            s
            for s in seasons
            if s.id not in existing_stale_map or existing_stale_map[s.id]
        ]
    else:
        target_seasons = seasons

    if not target_seasons:
        return RollupRefreshResult(
            farm_id=farm_id,
            seasons_computed=0,
            stale_cleared=0,
            orphans_deleted=orphans_deleted,
            computed_at=now_utc,
        )

    target_season_ids = {s.id for s in target_seasons}
    target_parcel_ids = {s.parcel_id for s in target_seasons}

    # Crop presets
    preset_ids = {s.crop_preset_id for s in seasons if s.crop_preset_id is not None}
    presets_by_id = (
        {
            cp.id: cp
            for cp in db.execute(select(CropPreset).where(CropPreset.id.in_(preset_ids)))
            .scalars()
            .all()
        }
        if preset_ids
        else {}
    )

    slug_by_season: dict[uuid.UUID, str] = {}
    family_by_season: dict[uuid.UUID, CropRotationFamily] = {}
    seasons_by_parcel: dict[uuid.UUID, list[Season]] = defaultdict(list)
    for s in seasons:
        preset = presets_by_id.get(s.crop_preset_id) if s.crop_preset_id is not None else None
        raw_slug = preset.slug if preset is not None else s.crop_name
        c_slug = normalize_crop_slug(raw_slug)
        fam = infer_crop_family(c_slug)
        if fam == CropRotationFamily.OTHER:
            fam = infer_crop_family(s.crop_name)
        slug_by_season[s.id] = c_slug
        family_by_season[s.id] = fam
        seasons_by_parcel[s.parcel_id].append(s)

    # Batched domain queries (zero N+1 loops)
    harvests = list(
        db.execute(
            select(HarvestRecord).where(
                HarvestRecord.farm_id == farm_id,
                HarvestRecord.archived_at.is_(None),
                HarvestRecord.parcel_id.in_(target_parcel_ids),
            )
        )
        .scalars()
        .all()
    )

    # Pre-scan max harvest date per linked season to help establish open-ended season windows
    max_harvest_by_season: dict[uuid.UUID, date] = {}
    for h in harvests:
        if h.season_id is not None:
            prev_d = max_harvest_by_season.get(h.season_id)
            if prev_d is None or h.harvested_at > prev_d:
                max_harvest_by_season[h.season_id] = h.harvested_at

    windows_by_season: dict[uuid.UUID, tuple[date, date]] = {}
    for p_seasons in seasons_by_parcel.values():
        windows_by_season.update(_build_parcel_season_windows(p_seasons, max_harvest_by_season))

    target_season_by_id = {s.id: s for s in target_seasons}

    # Assign harvests cleanly (zero double counting)
    harvests_by_season: dict[uuid.UUID, list[HarvestRecord]] = defaultdict(list)
    for h in harvests:
        if h.season_id is not None:
            target_s = target_season_by_id.get(h.season_id)
            if target_s is not None and h.parcel_id == target_s.parcel_id:
                harvests_by_season[h.season_id].append(h)
        else:
            assigned_sid = _assign_unlinked_to_season(
                h.harvested_at,
                seasons_by_parcel.get(h.parcel_id, ()),
                windows_by_season,
                preferred_crop_slug=normalize_crop_slug(h.crop_name),
                slug_by_season=slug_by_season,
            )
            if assigned_sid is not None and assigned_sid in target_season_ids:
                harvests_by_season[assigned_sid].append(h)

    # Direct parcel costs (parcel_id IS NOT NULL; excludes farm-wide overhead)
    costs = list(
        db.execute(
            select(CostEntry).where(
                CostEntry.farm_id == farm_id,
                CostEntry.archived_at.is_(None),
                CostEntry.parcel_id.is_not(None),
                CostEntry.parcel_id.in_(target_parcel_ids),
            )
        )
        .scalars()
        .all()
    )
    costs_by_season: dict[uuid.UUID, list[CostEntry]] = defaultdict(list)
    for c in costs:
        if c.parcel_id is None:
            continue
        if c.season_id is not None:
            if c.season_id in target_season_ids:
                costs_by_season[c.season_id].append(c)
        else:
            assigned_sid = _assign_unlinked_to_season(
                c.incurred_on,
                seasons_by_parcel.get(c.parcel_id, ()),
                windows_by_season,
            )
            if assigned_sid is not None and assigned_sid in target_season_ids:
                costs_by_season[assigned_sid].append(c)

    # Application logs + catalog items
    app_rows = list(
        db.execute(
            select(ApplicationLog, InputCatalogItem)
            .outerjoin(InputCatalogItem, InputCatalogItem.id == ApplicationLog.input_item_id)
            .where(
                ApplicationLog.farm_id == farm_id,
                ApplicationLog.archived_at.is_(None),
                ApplicationLog.parcel_id.in_(target_parcel_ids),
            )
        ).all()
    )
    apps_by_season: dict[uuid.UUID, list[tuple[ApplicationLog, InputCatalogItem | None]]] = (
        defaultdict(list)
    )
    for app_log, item in app_rows:
        if app_log.season_id is not None:
            if app_log.season_id in target_season_ids:
                apps_by_season[app_log.season_id].append((app_log, item))
        else:
            assigned_sid = _assign_unlinked_to_season(
                app_log.applied_local_date,
                seasons_by_parcel.get(app_log.parcel_id, ()),
                windows_by_season,
            )
            if assigned_sid is not None and assigned_sid in target_season_ids:
                apps_by_season[assigned_sid].append((app_log, item))

    # Field scouting events (explicit season_id wins; unlinked uses deterministic window)
    farm_tz = _safe_zoneinfo(farm_timezone)
    field_events = list(
        db.execute(
            select(FieldEvent).where(
                FieldEvent.farm_id == farm_id,
                FieldEvent.archived_at.is_(None),
                FieldEvent.parcel_id.in_(target_parcel_ids),
            )
        )
        .scalars()
        .all()
    )
    events_by_season: dict[uuid.UUID, list[FieldEvent]] = defaultdict(list)
    for ev in field_events:
        if ev.season_id is not None:
            target_s = target_season_by_id.get(ev.season_id)
            if target_s is not None and ev.parcel_id == target_s.parcel_id:
                events_by_season[ev.season_id].append(ev)
        else:
            obs_utc = (
                ev.observed_at.replace(tzinfo=UTC)
                if ev.observed_at.tzinfo is None
                else ev.observed_at
            )
            ev_date = obs_utc.astimezone(farm_tz).date()
            assigned_sid = _assign_unlinked_to_season(
                ev_date,
                seasons_by_parcel.get(ev.parcel_id, ()),
                windows_by_season,
            )
            if assigned_sid is not None and assigned_sid in target_season_ids:
                events_by_season[assigned_sid].append(ev)

    # Water balances (status == COMPUTED only)
    wb_rows = list(
        db.execute(
            select(WaterBalance).where(
                WaterBalance.farm_id == farm_id,
                WaterBalance.season_id.in_(target_season_ids),
                WaterBalance.status == WaterBalanceStatus.COMPUTED,
            )
        )
        .scalars()
        .all()
    )
    wb_by_season: dict[uuid.UUID, list[WaterBalance]] = defaultdict(list)
    for wb in wb_rows:
        wb_by_season[wb.season_id].append(wb)

    # Parcel / season calibrations (load all for parcel to validate historical IDs too)
    cal_rows = list(
        db.execute(
            select(ParcelCalibration)
            .where(
                ParcelCalibration.farm_id == farm_id,
                ParcelCalibration.parcel_id.in_(target_parcel_ids),
            )
            .order_by(ParcelCalibration.created_at.desc())
        )
        .scalars()
        .all()
    )
    valid_cal_ids: set[uuid.UUID] = {cal.id for cal in cal_rows}
    season_cal_by_sid: dict[uuid.UUID, ParcelCalibration] = {}
    parcel_cal_by_pid: dict[uuid.UUID, ParcelCalibration] = {}
    for cal in cal_rows:
        if not cal.is_active or cal.archived_at is not None:
            continue
        if cal.season_id is not None:
            if cal.season_id not in season_cal_by_sid:
                season_cal_by_sid[cal.season_id] = cal
        else:
            if cal.parcel_id not in parcel_cal_by_pid:
                parcel_cal_by_pid[cal.parcel_id] = cal

    # Satellite scenes + index summaries (NDVI, NDMI, NDRE)
    sat_scenes = list(
        db.execute(
            select(SatelliteScene)
            .where(
                SatelliteScene.farm_id == farm_id,
                SatelliteScene.parcel_id.in_(target_parcel_ids),
                SatelliteScene.status.in_(
                    [SatelliteSceneStatus.READY, SatelliteSceneStatus.UNAVAILABLE_CLOUDY]
                ),
            )
            .order_by(SatelliteScene.acquired_at.asc())
        )
        .scalars()
        .all()
    )
    ready_scene_ids = [
        sc.id for sc in sat_scenes if sc.status == SatelliteSceneStatus.READY
    ]
    summaries_by_scene: dict[uuid.UUID, dict[SpectralIndexCode, IndexSummary]] = defaultdict(dict)
    if ready_scene_ids:
        all_summaries = list(
            db.execute(
                select(IndexSummary).where(IndexSummary.scene_id.in_(ready_scene_ids))
            )
            .scalars()
            .all()
        )
        for summ in all_summaries:
            summaries_by_scene[summ.scene_id][summ.index_code] = summ

    scenes_by_season: dict[uuid.UUID, list[SatelliteScene]] = defaultdict(list)
    for sc in sat_scenes:
        acq_utc = (
            sc.acquired_at.replace(tzinfo=UTC)
            if sc.acquired_at.tzinfo is None
            else sc.acquired_at
        )
        sc_date = acq_utc.astimezone(farm_tz).date()
        assigned_sid = _assign_unlinked_to_season(
            sc_date,
            seasons_by_parcel.get(sc.parcel_id, ()),
            windows_by_season,
        )
        if assigned_sid is not None and assigned_sid in target_season_ids:
            scenes_by_season[assigned_sid].append(sc)

    # Materialize rows for upsert
    upsert_values: list[dict[str, Any]] = []
    stale_cleared = 0

    for season in target_seasons:
        parcel = parcel_by_id[season.parcel_id]
        parcel_area_ha = quantize_qty(Decimal(str(parcel.area_ha)))
        c_slug = slug_by_season[season.id]
        c_family = family_by_season[season.id]

        # Harvests
        s_harvests = harvests_by_season.get(season.id, [])
        harvest_count = len(s_harvests)
        if s_harvests:
            actual_harvest_date: date | None = max(h.harvested_at for h in s_harvests)
            harv_area_val = quantize_qty(sum((h.harvested_area_ha for h in s_harvests), _ZERO))
            harvested_area_ha: Decimal | None = harv_area_val
            eff_kgs = [
                h.dry_quantity_kg if h.dry_quantity_kg is not None else h.gross_quantity_kg
                for h in s_harvests
            ]
            harv_kg_val = quantize_money(sum(eff_kgs, _ZERO))
            total_harvest_kg: Decimal | None = harv_kg_val
            yield_t_ha: Decimal | None = (
                quantize_qty((harv_kg_val / _THOUSAND) / harv_area_val)
                if harv_area_val > _ZERO
                else None
            )
            phi_warning_count = sum(1 for h in s_harvests if h.phi_warning_flag)
        else:
            actual_harvest_date = None
            harvested_area_ha = None
            total_harvest_kg = None
            yield_t_ha = None
            phi_warning_count = 0

        # Applications & Nutrients
        s_apps = apps_by_season.get(season.id, [])
        application_count = len(s_apps)
        total_n_kg = _ZERO
        total_p_kg = _ZERO
        total_k_kg = _ZERO
        app_irrig_mm = _ZERO
        has_app_irrig = False

        for app_log, catalog_item in s_apps:
            if app_log.operation_type == OperationType.IRRIGATION and app_log.irrigation_mm is not None:
                app_irrig_mm += to_decimal(app_log.irrigation_mm)
                has_app_irrig = True

            if (
                catalog_item is not None
                and app_log.quantity_total is not None
                and app_log.unit in (MeasurementUnit.KG, MeasurementUnit.G)
            ):
                mass_kg = (
                    to_decimal(app_log.quantity_total)
                    if app_log.unit == MeasurementUnit.KG
                    else (to_decimal(app_log.quantity_total) / _THOUSAND)
                )
                if catalog_item.n_pct is not None and catalog_item.n_pct > _ZERO:
                    total_n_kg += mass_kg * (to_decimal(catalog_item.n_pct) / _HUNDRED)
                if catalog_item.p2o5_pct is not None and catalog_item.p2o5_pct > _ZERO:
                    total_p_kg += mass_kg * (to_decimal(catalog_item.p2o5_pct) / _HUNDRED)
                if catalog_item.k2o_pct is not None and catalog_item.k2o_pct > _ZERO:
                    total_k_kg += mass_kg * (to_decimal(catalog_item.k2o_pct) / _HUNDRED)

        applied_n = (
            quantize_money(total_n_kg / parcel_area_ha)
            if parcel_area_ha > _ZERO
            else Decimal("0.00")
        )
        applied_p = (
            quantize_money(total_p_kg / parcel_area_ha)
            if parcel_area_ha > _ZERO
            else Decimal("0.00")
        )
        applied_k = (
            quantize_money(total_k_kg / parcel_area_ha)
            if parcel_area_ha > _ZERO
            else Decimal("0.00")
        )

        # Water balance + Calibration
        s_wb = wb_by_season.get(season.id, [])
        wb_days = len(s_wb)
        if s_wb:
            wb_status = "computed"
            precip_vals = [to_decimal(r.precip_mm) for r in s_wb if r.precip_mm is not None]
            eff_vals = [
                to_decimal(r.effective_precip_mm)
                for r in s_wb
                if r.effective_precip_mm is not None
            ]
            et0_vals = [to_decimal(r.et0_mm) for r in s_wb if r.et0_mm is not None]
            etc_vals = [to_decimal(r.etc_mm) for r in s_wb if r.etc_mm is not None]
            def_vals = [
                to_decimal(r.cumulative_deficit_mm)
                for r in s_wb
                if r.cumulative_deficit_mm is not None
            ]
            gdd_vals = [to_decimal(r.gdd_cumulative) for r in s_wb if r.gdd_cumulative is not None]

            total_precip_mm: Decimal | None = (
                quantize_mm(sum(precip_vals, _ZERO)) if precip_vals else None
            )
            effective_precip_mm: Decimal | None = (
                quantize_mm(sum(eff_vals, _ZERO)) if eff_vals else None
            )
            wb_irrig_mm = quantize_mm(sum((to_decimal(r.irrigation_mm) for r in s_wb), _ZERO))
            irrigation_mm: Decimal | None = (
                max(wb_irrig_mm, quantize_mm(app_irrig_mm)) if has_app_irrig else wb_irrig_mm
            )
            total_et0_mm: Decimal | None = quantize_mm(sum(et0_vals, _ZERO)) if et0_vals else None
            total_etc_mm: Decimal | None = quantize_mm(sum(etc_vals, _ZERO)) if etc_vals else None
            peak_deficit_mm: Decimal | None = quantize_mm(max(def_vals)) if def_vals else None
            total_gdd: Decimal | None = quantize_mm(max(gdd_vals)) if gdd_vals else None
        else:
            wb_status = "insufficient_inputs"
            total_precip_mm = None
            effective_precip_mm = None
            irrigation_mm = quantize_mm(app_irrig_mm) if has_app_irrig else None
            total_et0_mm = None
            total_etc_mm = None
            peak_deficit_mm = None
            total_gdd = None

        wue = compute_water_use_efficiency(
            total_harvest_kg,
            effective_precip_mm,
            irrigation_mm,
            parcel_area_ha,
        )

        cal_status, cal_source, taw_used, active_cal_id, cal_assumption = _resolve_season_calibration(
            season=season,
            s_wb=s_wb,
            season_cal_by_sid=season_cal_by_sid,
            parcel_cal_by_pid=parcel_cal_by_pid,
            valid_cal_ids=valid_cal_ids,
        )

        # Satellite spectral summaries (READY only; cloudy scenes excluded from means)
        s_scenes = scenes_by_season.get(season.id, [])
        ready_scenes = [sc for sc in s_scenes if sc.status == SatelliteSceneStatus.READY]
        cloudy_scenes = [
            sc for sc in s_scenes if sc.status == SatelliteSceneStatus.UNAVAILABLE_CLOUDY
        ]
        ndvi_points: list[tuple[date, float]] = []
        ndmi_points: list[tuple[date, float]] = []
        has_20m_band = False

        for sc in ready_scenes:
            sc_sums = summaries_by_scene.get(sc.id, {})
            ndvi_sum = sc_sums.get(SpectralIndexCode.NDVI)
            if ndvi_sum is not None and ndvi_sum.mean_value is not None:
                ndvi_points.append((sc.acquired_at.date(), float(ndvi_sum.mean_value)))
            ndmi_sum = sc_sums.get(SpectralIndexCode.NDMI)
            if ndmi_sum is not None and ndmi_sum.mean_value is not None:
                ndmi_points.append((sc.acquired_at.date(), float(ndmi_sum.mean_value)))
                has_20m_band = True
            ndre_sum = sc_sums.get(SpectralIndexCode.NDRE)
            if ndre_sum is not None and ndre_sum.mean_value is not None:
                has_20m_band = True

        if ndvi_points:
            best_ndvi_pt = max(ndvi_points, key=lambda pt: (pt[1], -pt[0].toordinal()))
            peak_ndvi: float | None = round(best_ndvi_pt[1], 4)
            peak_ndvi_date: date | None = best_ndvi_pt[0]
            mean_ndvi: float | None = round(
                sum(pt[1] for pt in ndvi_points) / len(ndvi_points), 4
            )
            integrated_ndvi = compute_trapezoidal_integrated_ndvi(ndvi_points)
        else:
            peak_ndvi = None
            peak_ndvi_date = None
            mean_ndvi = None
            integrated_ndvi = None

        if ndmi_points:
            peak_ndmi: float | None = round(max(pt[1] for pt in ndmi_points), 4)
            mean_ndmi: float | None = round(
                sum(pt[1] for pt in ndmi_points) / len(ndmi_points), 4
            )
        else:
            peak_ndmi = None
            mean_ndmi = None

        # Economics (exact Decimal per currency, direct parcel costs only)
        s_costs = costs_by_season.get(season.id, [])
        cost_inputs = [
            CostLedgerInput(
                category=c.category.value,
                amount=c.amount,
                currency_code=c.currency_code,
                is_overhead=False,
            )
            for c in s_costs
        ]
        harvest_inputs = [
            HarvestLedgerInput(
                harvested_area_ha=h.harvested_area_ha,
                effective_quantity_kg=(
                    h.dry_quantity_kg if h.dry_quantity_kg is not None else h.gross_quantity_kg
                ),
                sale_price_per_kg=h.sale_price_per_kg,
                gross_revenue=h.gross_revenue,
                currency_code=h.currency_code,
            )
            for h in s_harvests
        ]
        economics_json = _build_rollup_economics(
            cur_costs=cost_inputs,
            cur_harvests=harvest_inputs,
            parcel_area_ha=parcel_area_ha,
        )

        assumptions = [
            (
                "Crop water productivity (kg/m3) divides total effective harvested kg by "
                "((effective_precip_mm + irrigation_mm) * 10 * parcel_area_ha)."
            ),
            (
                "Trapezoidal integrated NDVI uses SCL-ready Sentinel-2 scenes only; "
                "cloudy scenes are excluded without interpolation."
            ),
            "Direct parcel costs exclude farm-wide overhead and never blend distinct ISO-4217 currencies.",
            cal_assumption,
        ]

        if existing_stale_map.get(season.id):
            stale_cleared += 1

        upsert_values.append(
            {
                "id": uuid.uuid4(),
                "farm_id": farm_id,
                "parcel_id": season.parcel_id,
                "season_id": season.id,
                "season_year": int(season.season_year),
                "crop_name": season.crop_name,
                "crop_slug": c_slug,
                "crop_family": c_family,
                "sowing_date": season.sowing_date,
                "harvest_date": actual_harvest_date,
                "parcel_area_ha": parcel_area_ha,
                "harvest_count": harvest_count,
                "harvested_area_ha": harvested_area_ha,
                "total_harvest_kg": total_harvest_kg,
                "yield_t_ha": yield_t_ha,
                "phi_warning_count": phi_warning_count,
                "water_balance_status": wb_status,
                "water_balance_days_computed": wb_days,
                "total_precip_mm": total_precip_mm,
                "effective_precip_mm": effective_precip_mm,
                "irrigation_mm": irrigation_mm,
                "total_et0_mm": total_et0_mm,
                "total_etc_mm": total_etc_mm,
                "peak_deficit_mm": peak_deficit_mm,
                "total_gdd": total_gdd,
                "water_use_efficiency_kg_m3": wue,
                "calibration_status": cal_status,
                "calibration_source": cal_source,
                "taw_mm_used": taw_used,
                "active_calibration_id": active_cal_id,
                "ready_scene_count": len(ready_scenes),
                "cloudy_scene_count": len(cloudy_scenes),
                "peak_ndvi": peak_ndvi,
                "peak_ndvi_date": peak_ndvi_date,
                "mean_ndvi": mean_ndvi,
                "integrated_ndvi": integrated_ndvi,
                "peak_ndmi": peak_ndmi,
                "mean_ndmi": mean_ndmi,
                "spectral_20m_disclosed": has_20m_band,
                "applied_n_kg_ha": applied_n,
                "applied_p2o5_kg_ha": applied_p,
                "applied_k2o_kg_ha": applied_k,
                "application_count": application_count,
                "scouting_event_count": len(events_by_season.get(season.id, ())),
                "economics_by_currency_json": economics_json,
                "is_stale": False,
                "method_version": MULTI_SEASON_METHOD_VERSION,
                "assumptions_json": assumptions,
                "computed_at": now_utc,
                "created_at": now_utc,
                "updated_at": now_utc,
            }
        )

    insert_fn = sqlite_insert if dialect_name == "sqlite" else pg_insert
    stmt = insert_fn(SeasonRollup).values(upsert_values)
    upsert_stmt = stmt.on_conflict_do_update(
        index_elements=["parcel_id", "season_id"],
        set_={
            "season_year": stmt.excluded.season_year,
            "crop_name": stmt.excluded.crop_name,
            "crop_slug": stmt.excluded.crop_slug,
            "crop_family": stmt.excluded.crop_family,
            "sowing_date": stmt.excluded.sowing_date,
            "harvest_date": stmt.excluded.harvest_date,
            "parcel_area_ha": stmt.excluded.parcel_area_ha,
            "harvest_count": stmt.excluded.harvest_count,
            "harvested_area_ha": stmt.excluded.harvested_area_ha,
            "total_harvest_kg": stmt.excluded.total_harvest_kg,
            "yield_t_ha": stmt.excluded.yield_t_ha,
            "phi_warning_count": stmt.excluded.phi_warning_count,
            "water_balance_status": stmt.excluded.water_balance_status,
            "water_balance_days_computed": stmt.excluded.water_balance_days_computed,
            "total_precip_mm": stmt.excluded.total_precip_mm,
            "effective_precip_mm": stmt.excluded.effective_precip_mm,
            "irrigation_mm": stmt.excluded.irrigation_mm,
            "total_et0_mm": stmt.excluded.total_et0_mm,
            "total_etc_mm": stmt.excluded.total_etc_mm,
            "peak_deficit_mm": stmt.excluded.peak_deficit_mm,
            "total_gdd": stmt.excluded.total_gdd,
            "water_use_efficiency_kg_m3": stmt.excluded.water_use_efficiency_kg_m3,
            "calibration_status": stmt.excluded.calibration_status,
            "calibration_source": stmt.excluded.calibration_source,
            "taw_mm_used": stmt.excluded.taw_mm_used,
            "active_calibration_id": stmt.excluded.active_calibration_id,
            "ready_scene_count": stmt.excluded.ready_scene_count,
            "cloudy_scene_count": stmt.excluded.cloudy_scene_count,
            "peak_ndvi": stmt.excluded.peak_ndvi,
            "peak_ndvi_date": stmt.excluded.peak_ndvi_date,
            "mean_ndvi": stmt.excluded.mean_ndvi,
            "integrated_ndvi": stmt.excluded.integrated_ndvi,
            "peak_ndmi": stmt.excluded.peak_ndmi,
            "mean_ndmi": stmt.excluded.mean_ndmi,
            "spectral_20m_disclosed": stmt.excluded.spectral_20m_disclosed,
            "applied_n_kg_ha": stmt.excluded.applied_n_kg_ha,
            "applied_p2o5_kg_ha": stmt.excluded.applied_p2o5_kg_ha,
            "applied_k2o_kg_ha": stmt.excluded.applied_k2o_kg_ha,
            "application_count": stmt.excluded.application_count,
            "scouting_event_count": stmt.excluded.scouting_event_count,
            "economics_by_currency_json": stmt.excluded.economics_by_currency_json,
            "is_stale": False,
            "method_version": stmt.excluded.method_version,
            "assumptions_json": stmt.excluded.assumptions_json,
            "computed_at": stmt.excluded.computed_at,
            "updated_at": now_utc,
        },
    )
    db.execute(upsert_stmt)

    return RollupRefreshResult(
        farm_id=farm_id,
        seasons_computed=len(upsert_values),
        stale_cleared=stale_cleared,
        orphans_deleted=orphans_deleted,
        computed_at=now_utc,
    )
