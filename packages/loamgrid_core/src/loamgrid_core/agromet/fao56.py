# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

FAO56_PM_METHOD_VERSION = "fao56-pm-v1.0"
FAO56_WB_METHOD_VERSION = "fao56-water-balance-v1.0"
DEFAULT_ROOT_ZONE_TAW_MM = 100.0
_STEFAN_BOLTZMANN_MJ_K4_M2_DAY = 4.903e-9
_SOLAR_CONSTANT_MJ_M2_MIN = 0.0820


@dataclass(frozen=True, slots=True)
class Et0Result:
    """Daily FAO-56 Penman-Monteith reference evapotranspiration outcome."""

    et0_mm: float | None
    status: str  # "computed" | "insufficient_inputs"
    missing_inputs: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    method_version: str = FAO56_PM_METHOD_VERSION


@dataclass(frozen=True, slots=True)
class CropPresetParams:
    """Minimal pure-Python crop coefficient and thermal threshold inputs."""

    slug: str
    name: str
    base_temp_c: float
    upper_temp_c: float
    kc_ini: float
    kc_mid: float
    kc_end: float
    stage_days_json: dict[str, int]


@dataclass(frozen=True, slots=True)
class DailyWeatherInput:
    """Daily meteorological record aligned to parcel local agronomic date."""

    local_date: date
    tmin_c: float | None
    tmax_c: float | None
    rh_mean_pct: float | None
    rh_min_pct: float | None
    rh_max_pct: float | None
    wind_2m_ms: float | None
    solar_rad_mj_m2: float | None
    precip_mm: float | None
    latitude_deg: float | None
    elevation_m: float | None
    irrigation_mm: float = 0.0
    provider: str = "open_meteo"
    data_kind: str = "forecast"


@dataclass(frozen=True, slots=True)
class DailyWaterBalanceRow:
    """Daily FAO-56 water balance record."""

    balance_date: date
    weather_provider: str
    weather_data_kind: str
    et0_mm: float | None
    kc: float | None
    etc_mm: float | None
    crop_stage: str | None
    precip_mm: float | None
    effective_precip_mm: float | None
    irrigation_mm: float
    daily_balance_mm: float | None
    cumulative_deficit_mm: float | None
    status: str  # "computed" | "insufficient_inputs"
    missing_inputs: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class WaterBalanceSeriesResult:
    """Multi-day FAO-56 water balance output with summary totals and provenance notes."""

    rows: list[DailyWaterBalanceRow]
    status: str  # "computed" | "insufficient_inputs" | "pre_sowing"
    missing_inputs: list[str]
    assumptions: list[str]
    method_version: str
    total_et0_mm: float | None
    total_etc_mm: float | None
    total_precip_mm: float | None
    total_effective_precip_mm: float | None
    latest_cumulative_deficit_mm: float | None
    missing_days: int


def wind_10m_to_2m(u10_ms: float) -> float:
    """Convert 10 m wind speed (m/s) to 2 m reference height using FAO-56 Eq. 47."""
    if u10_ms < 0.0:
        raise ValueError("Wind speed u10_ms must be non-negative.")
    return u10_ms * 4.87 / math.log(67.8 * 10.0 - 5.42)


def _saturation_vapor_pressure(temp_c: float) -> float:
    """FAO-56 Eq. 11 saturation vapor pressure e0(T) in kPa."""
    return 0.6108 * math.exp((17.27 * temp_c) / (temp_c + 237.3))


def compute_daily_et0(
    *,
    tmin_c: float | None,
    tmax_c: float | None,
    rh_mean_pct: float | None,
    rh_min_pct: float | None,
    rh_max_pct: float | None,
    wind_2m_ms: float | None,
    solar_rad_mj_m2: float | None,
    latitude_deg: float | None,
    elevation_m: float | None,
    day_of_year: int | None,
) -> Et0Result:
    """Compute daily grass reference ET0 (mm/day) via Allen et al. (1998) FAO-56 Eq. 6.

    Note: ``solar_rad_mj_m2`` must be daily total shortwave solar radiation in MJ/m2/day
    (Open-Meteo ``shortwave_radiation_sum`` or NASA POWER ``ALLSKY_SFC_SW_DWN``), never hourly W/m2.
    """
    missing: list[str] = []
    if tmin_c is None:
        missing.append("tmin_c")
    if tmax_c is None:
        missing.append("tmax_c")
    if (rh_min_pct is None or rh_max_pct is None) and rh_mean_pct is None:
        if rh_min_pct is not None and rh_max_pct is None:
            missing.append("rh_max_pct")
        elif rh_max_pct is not None and rh_min_pct is None:
            missing.append("rh_min_pct")
        else:
            missing.append("rh_mean_pct")
    if wind_2m_ms is None:
        missing.append("wind_2m_ms")
    if solar_rad_mj_m2 is None:
        missing.append("solar_rad_mj_m2")
    if latitude_deg is None:
        missing.append("latitude_deg")
    if elevation_m is None:
        missing.append("elevation_m")
    if day_of_year is None:
        missing.append("day_of_year")

    if missing:
        return Et0Result(
            et0_mm=None,
            status="insufficient_inputs",
            missing_inputs=missing,
            assumptions=[
                "Zero silent substitution rule: missing meteorological inputs block ET0 computation."
            ],
            method_version=FAO56_PM_METHOD_VERSION,
        )

    assert tmin_c is not None
    assert tmax_c is not None
    assert wind_2m_ms is not None
    assert solar_rad_mj_m2 is not None
    assert latitude_deg is not None
    assert elevation_m is not None
    assert day_of_year is not None

    invalid_reasons: list[str] = []
    if tmax_c < tmin_c:
        invalid_reasons.append("invalid_temp_range:tmax_lt_tmin")
    if wind_2m_ms < 0.0:
        invalid_reasons.append("invalid_wind_2m_ms:negative")
    if solar_rad_mj_m2 < 0.0:
        invalid_reasons.append("invalid_solar_rad_mj_m2:negative")
    if not (1 <= day_of_year <= 366):
        invalid_reasons.append("invalid_day_of_year")
    if not (-90.0 <= latitude_deg <= 90.0):
        invalid_reasons.append("invalid_latitude_deg")

    for rh_name, rh_val in (
        ("rh_min_pct", rh_min_pct),
        ("rh_max_pct", rh_max_pct),
        ("rh_mean_pct", rh_mean_pct),
    ):
        if rh_val is not None and (rh_val < -5.0 or rh_val > 105.0):
            invalid_reasons.append(f"invalid_{rh_name}:out_of_range")

    if invalid_reasons:
        return Et0Result(
            et0_mm=None,
            status="insufficient_inputs",
            missing_inputs=invalid_reasons,
            assumptions=[
                "Invalid meteorological values (e.g., Tmax < Tmin or negative wind/radiation) "
                "rejected without silent math corruption."
            ],
            method_version=FAO56_PM_METHOD_VERSION,
        )

    # Eq. 9: Daily mean temperature
    t_mean = (tmax_c + tmin_c) / 2.0

    # Eq. 7 & Eq. 8: Atmospheric pressure and psychrometric constant
    pressure_kpa = 101.3 * (((293.0 - 0.0065 * elevation_m) / 293.0) ** 5.26)
    gamma = 0.000665 * pressure_kpa

    # Eq. 11, 12, 13: Saturation vapor pressure and slope
    e0_tmax = _saturation_vapor_pressure(tmax_c)
    e0_tmin = _saturation_vapor_pressure(tmin_c)
    e_s = (e0_tmax + e0_tmin) / 2.0
    e0_tmean = _saturation_vapor_pressure(t_mean)
    delta = (4098.0 * e0_tmean) / ((t_mean + 237.3) ** 2)

    # Eq. 17 or Eq. 19: Actual vapor pressure (clamp minor sensor/model RH drift to [0, 100])
    assumptions: list[str] = ["Daily soil heat flux density G assumed 0 MJ/m2/day (FAO-56 Eq. 42)."]
    rh_clamped = False
    if rh_min_pct is not None and rh_max_pct is not None:
        clamped_min = max(0.0, min(100.0, rh_min_pct))
        clamped_max = max(0.0, min(100.0, rh_max_pct))
        rh_clamped = (clamped_min != rh_min_pct) or (clamped_max != rh_max_pct)
        e_a = ((e0_tmin * (clamped_max / 100.0)) + (e0_tmax * (clamped_min / 100.0))) / 2.0
        assumptions.append("Actual vapor pressure ea computed via FAO-56 Eq. 17 using RHmin and RHmax.")
    else:
        assert rh_mean_pct is not None
        clamped_mean = max(0.0, min(100.0, rh_mean_pct))
        rh_clamped = clamped_mean != rh_mean_pct
        e_a = (clamped_mean / 100.0) * e_s
        assumptions.append("Actual vapor pressure ea computed via FAO-56 Eq. 19 using RHmean.")
    if rh_clamped:
        assumptions.append("Minor relative humidity rounding drift clamped to [0.0, 100.0]%.")

    # Eqs. 21-25: Extraterrestrial radiation Ra
    phi_rad = math.radians(latitude_deg)
    d_r = 1.0 + 0.033 * math.cos((2.0 * math.pi / 365.0) * day_of_year)
    solar_decl = 0.409 * math.sin((2.0 * math.pi / 365.0) * day_of_year - 1.39)
    sunset_arg = max(-1.0, min(1.0, -math.tan(phi_rad) * math.tan(solar_decl)))
    omega_s = math.acos(sunset_arg)
    r_a = (
        (24.0 * 60.0 / math.pi)
        * _SOLAR_CONSTANT_MJ_M2_MIN
        * d_r
        * (
            omega_s * math.sin(phi_rad) * math.sin(solar_decl)
            + math.cos(phi_rad) * math.cos(solar_decl) * math.sin(omega_s)
        )
    )
    r_a = max(0.0, r_a)

    # Eqs. 37-40: Clear-sky, net shortwave, net longwave, and net radiation
    r_so = (0.75 + 2.0e-5 * elevation_m) * r_a
    r_ns = 0.77 * solar_rad_mj_m2
    rs_rso = min(1.0, max(0.3, solar_rad_mj_m2 / r_so)) if r_so > 0.0 else 0.3

    tmax_k4 = (tmax_c + 273.16) ** 4
    tmin_k4 = (tmin_c + 273.16) ** 4
    r_nl = (
        _STEFAN_BOLTZMANN_MJ_K4_M2_DAY
        * ((tmax_k4 + tmin_k4) / 2.0)
        * (0.34 - 0.14 * math.sqrt(max(0.0, e_a)))
        * (1.35 * rs_rso - 0.35)
    )
    r_n = r_ns - r_nl

    # Eq. 6: FAO-56 Penman-Monteith daily ET0
    numerator = (
        0.408 * delta * r_n
        + gamma * (900.0 / (t_mean + 273.0)) * wind_2m_ms * (e_s - e_a)
    )
    denominator = delta + gamma * (1.0 + 0.34 * wind_2m_ms)
    et0 = max(0.0, numerator / denominator)

    return Et0Result(
        et0_mm=round(et0, 3),
        status="computed",
        missing_inputs=[],
        assumptions=assumptions,
        method_version=FAO56_PM_METHOD_VERSION,
    )


def compute_crop_kc(
    days_since_sowing: int,
    kc_ini: float,
    kc_mid: float,
    kc_end: float,
    stage_days_json: dict[str, int],
) -> tuple[float | None, str]:
    """Evaluate FAO-56 piecewise-linear single crop coefficient curve and growth stage."""
    if days_since_sowing < 0:
        return None, "pre_sowing"

    l_ini = max(0, int(stage_days_json.get("ini", 0)))
    l_dev = max(0, int(stage_days_json.get("dev", 0)))
    l_mid = max(0, int(stage_days_json.get("mid", 0)))
    l_late = max(0, int(stage_days_json.get("late", 0)))

    if days_since_sowing < l_ini:
        return round(kc_ini, 4), "initial"

    dev_end = l_ini + l_dev
    if days_since_sowing < dev_end:
        frac = (days_since_sowing - l_ini) / l_dev if l_dev > 0 else 1.0
        kc_val = kc_ini + frac * (kc_mid - kc_ini)
        return round(kc_val, 4), "development"

    mid_end = dev_end + l_mid
    if days_since_sowing < mid_end:
        return round(kc_mid, 4), "mid_season"

    late_end = mid_end + l_late
    if days_since_sowing < late_end:
        frac = (days_since_sowing - mid_end) / l_late if l_late > 0 else 1.0
        kc_val = kc_mid + frac * (kc_end - kc_mid)
        return round(kc_val, 4), "late_season"

    return round(kc_end, 4), "post_harvest"


def compute_water_balance_series(
    daily_inputs: Sequence[DailyWeatherInput],
    season_sowing_date: date | None,
    crop_preset: CropPresetParams | None,
    *,
    default_taw_mm: float = DEFAULT_ROOT_ZONE_TAW_MM,
    taw_mm: float | None = None,
    taw_source: str = "default_uncalibrated",
    kc_overrides: Mapping[str, float | None] | None = None,
    calibration_id: str | None = None,
    as_of_date: date | None = None,
    expected_harvest_date: date | None = None,
    irrigation_by_date: Mapping[date, float] | None = None,
) -> WaterBalanceSeriesResult:
    """Compute daily ET0, Kc, ETc, effective rain, net balance, and cumulative deficit."""
    active_taw_mm = taw_mm if taw_mm is not None else default_taw_mm
    if active_taw_mm <= 0.0:
        raise ValueError("taw_mm must be positive.")

    taw_label = int(active_taw_mm) if float(active_taw_mm).is_integer() else round(float(active_taw_mm), 2)
    if taw_mm is None and taw_source == "default_uncalibrated":
        taw_note = (
            f"Uncalibrated default root-zone TAW = {taw_label} mm (source: {taw_source}); "
            "calibrate with soil lab/sensor data in Phases 9/15."
        )
    elif calibration_id is not None:
        taw_note = f"Calibrated TAW = {taw_label} mm ({taw_source}, calibration_id={calibration_id})."
    else:
        taw_note = f"Root-zone TAW = {taw_label} mm (source: {taw_source})."

    effective_kc_ini = crop_preset.kc_ini if crop_preset is not None else None
    effective_kc_mid = crop_preset.kc_mid if crop_preset is not None else None
    effective_kc_end = crop_preset.kc_end if crop_preset is not None else None
    applied_kc_notes: list[str] = []
    if kc_overrides:
        if kc_overrides.get("kc_ini") is not None:
            val = float(kc_overrides["kc_ini"])  # type: ignore[arg-type]
            effective_kc_ini = val
            applied_kc_notes.append(f"kc_ini={round(val, 4)}")
        if kc_overrides.get("kc_mid") is not None:
            val = float(kc_overrides["kc_mid"])  # type: ignore[arg-type]
            effective_kc_mid = val
            applied_kc_notes.append(f"kc_mid={round(val, 4)}")
        if kc_overrides.get("kc_end") is not None:
            val = float(kc_overrides["kc_end"])  # type: ignore[arg-type]
            effective_kc_end = val
            applied_kc_notes.append(f"kc_end={round(val, 4)}")

    base_assumptions = [
        taw_note,
        "Effective precipitation estimated as P_eff = 0.8 * P when P > 0 (0.0 when P == 0).",
    ]
    if applied_kc_notes:
        cal_suffix = f" (calibration_id={calibration_id})" if calibration_id is not None else ""
        base_assumptions.append(
            f"Calibrated Kc overrides applied: {', '.join(applied_kc_notes)}{cal_suffix}."
        )

    if (
        as_of_date is not None
        and season_sowing_date is not None
        and season_sowing_date > as_of_date
    ):
        return WaterBalanceSeriesResult(
            rows=[],
            status="pre_sowing",
            missing_inputs=[],
            assumptions=[
                *base_assumptions,
                (
                    f"Planned season sowing_date ({season_sowing_date.isoformat()}) is after "
                    f"farm local date ({as_of_date.isoformat()}); water balance starts on sowing_date."
                ),
            ],
            method_version=FAO56_WB_METHOD_VERSION,
            total_et0_mm=None,
            total_etc_mm=None,
            total_precip_mm=None,
            total_effective_precip_mm=None,
            latest_cumulative_deficit_mm=None,
            missing_days=0,
        )

    global_missing: list[str] = []
    if season_sowing_date is None:
        global_missing.append("season.sowing_date")
    if crop_preset is None:
        global_missing.append("season.crop_preset")

    sorted_inputs = sorted(daily_inputs, key=lambda item: item.local_date)
    inputs_by_date: dict[date, DailyWeatherInput] = {
        item.local_date: item for item in sorted_inputs
    }

    # Build calendar timeline: when as_of_date & sowing_date exist, include every calendar day
    # from sowing_date through min(as_of_date, expected_harvest_date or as_of_date) so absent
    # weather dates are explicitly counted in missing_days, plus any synced forecast days after.
    timeline_items: list[tuple[date, DailyWeatherInput | None]] = []
    if as_of_date is not None and season_sowing_date is not None:
        from datetime import timedelta

        window_end = (
            min(as_of_date, expected_harvest_date)
            if expected_harvest_date is not None
            else as_of_date
        )
        seen_dates: set[date] = set()
        cursor = season_sowing_date
        while cursor <= window_end:
            seen_dates.add(cursor)
            timeline_items.append((cursor, inputs_by_date.get(cursor)))
            cursor += timedelta(days=1)
        for item in sorted_inputs:
            if (
                item.local_date > window_end
                and item.local_date not in seen_dates
                and (expected_harvest_date is None or item.local_date <= expected_harvest_date)
            ):
                seen_dates.add(item.local_date)
                timeline_items.append((item.local_date, item))
    else:
        timeline_items = [(item.local_date, item) for item in sorted_inputs]

    rows: list[DailyWaterBalanceRow] = []
    running_deficit_mm = 0.0
    missing_days = 0
    total_et0 = 0.0
    et0_count = 0
    total_etc = 0.0
    etc_count = 0
    total_precip = 0.0
    precip_count = 0
    total_eff_precip = 0.0
    eff_precip_count = 0
    latest_deficit: float | None = None
    all_missing_inputs: list[str] = list(global_missing)

    for target_date, day in timeline_items:
        if day is None:
            missing_days += 1
            if "weather_records" not in all_missing_inputs:
                all_missing_inputs.append("weather_records")
            row_missing = [*global_missing, "weather_records"]
            kc_missing: float | None = None
            stage_missing: str | None = None
            if season_sowing_date is not None and crop_preset is not None:
                assert effective_kc_ini is not None
                assert effective_kc_mid is not None
                assert effective_kc_end is not None
                kc_missing, stage_missing = compute_crop_kc(
                    (target_date - season_sowing_date).days,
                    effective_kc_ini,
                    effective_kc_mid,
                    effective_kc_end,
                    crop_preset.stage_days_json,
                )
            logged_irr_missing = (
                round(float(irrigation_by_date.get(target_date, 0.0)), 2)
                if irrigation_by_date is not None
                else 0.0
            )
            rows.append(
                DailyWaterBalanceRow(
                    balance_date=target_date,
                    weather_provider="open_meteo",
                    weather_data_kind="reanalysis",
                    et0_mm=None,
                    kc=kc_missing,
                    etc_mm=None,
                    crop_stage=stage_missing,
                    precip_mm=None,
                    effective_precip_mm=None,
                    irrigation_mm=logged_irr_missing,
                    daily_balance_mm=None,
                    cumulative_deficit_mm=None,
                    status="insufficient_inputs",
                    missing_inputs=row_missing,
                    assumptions=list(base_assumptions),
                )
            )
            continue

        day_irrigation_mm = round(
            float(day.irrigation_mm or 0.0)
            + (float(irrigation_by_date.get(day.local_date, 0.0)) if irrigation_by_date is not None else 0.0),
            2,
        )

        doy = day.local_date.timetuple().tm_yday
        et0_res = compute_daily_et0(
            tmin_c=day.tmin_c,
            tmax_c=day.tmax_c,
            rh_mean_pct=day.rh_mean_pct,
            rh_min_pct=day.rh_min_pct,
            rh_max_pct=day.rh_max_pct,
            wind_2m_ms=day.wind_2m_ms,
            solar_rad_mj_m2=day.solar_rad_mj_m2,
            latitude_deg=day.latitude_deg,
            elevation_m=day.elevation_m,
            day_of_year=doy,
        )

        if et0_res.et0_mm is not None:
            total_et0 += et0_res.et0_mm
            et0_count += 1

        if day.precip_mm is not None and day.precip_mm >= 0.0:
            p_eff = round(0.8 * day.precip_mm, 3) if day.precip_mm > 0.0 else 0.0
            total_precip += day.precip_mm
            precip_count += 1
            total_eff_precip += p_eff
            eff_precip_count += 1
        else:
            p_eff = None

        row_missing = list(global_missing)
        for field_name in et0_res.missing_inputs:
            if field_name not in row_missing:
                row_missing.append(field_name)
        if day.precip_mm is None and "precip_mm" not in row_missing:
            row_missing.append("precip_mm")
        elif day.precip_mm is not None and day.precip_mm < 0.0 and "invalid_precip_mm:negative" not in row_missing:
            row_missing.append("invalid_precip_mm:negative")

        for m in row_missing:
            if m not in all_missing_inputs:
                all_missing_inputs.append(m)

        row_assumptions = list(dict.fromkeys([*base_assumptions, *et0_res.assumptions]))

        if global_missing:
            rows.append(
                DailyWaterBalanceRow(
                    balance_date=day.local_date,
                    weather_provider=day.provider,
                    weather_data_kind=day.data_kind,
                    et0_mm=et0_res.et0_mm,
                    kc=None,
                    etc_mm=None,
                    crop_stage=None,
                    precip_mm=day.precip_mm,
                    effective_precip_mm=p_eff,
                    irrigation_mm=day_irrigation_mm,
                    daily_balance_mm=None,
                    cumulative_deficit_mm=None,
                    status="insufficient_inputs",
                    missing_inputs=row_missing,
                    assumptions=row_assumptions,
                )
            )
            missing_days += 1
            continue

        assert season_sowing_date is not None
        assert crop_preset is not None
        assert effective_kc_ini is not None
        assert effective_kc_mid is not None
        assert effective_kc_end is not None
        days_since = (day.local_date - season_sowing_date).days
        kc, crop_stage = compute_crop_kc(
            days_since,
            effective_kc_ini,
            effective_kc_mid,
            effective_kc_end,
            crop_preset.stage_days_json,
        )

        if kc is None:
            rows.append(
                DailyWaterBalanceRow(
                    balance_date=day.local_date,
                    weather_provider=day.provider,
                    weather_data_kind=day.data_kind,
                    et0_mm=et0_res.et0_mm,
                    kc=None,
                    etc_mm=None,
                    crop_stage=crop_stage,
                    precip_mm=day.precip_mm,
                    effective_precip_mm=p_eff,
                    irrigation_mm=day_irrigation_mm,
                    daily_balance_mm=None,
                    cumulative_deficit_mm=None,
                    status="insufficient_inputs",
                    missing_inputs=row_missing,
                    assumptions=row_assumptions,
                )
            )
            continue

        etc_mm = round(kc * et0_res.et0_mm, 3) if et0_res.et0_mm is not None else None
        if etc_mm is not None:
            total_etc += etc_mm
            etc_count += 1

        if row_missing or etc_mm is None or p_eff is None:
            missing_days += 1
            rows.append(
                DailyWaterBalanceRow(
                    balance_date=day.local_date,
                    weather_provider=day.provider,
                    weather_data_kind=day.data_kind,
                    et0_mm=et0_res.et0_mm,
                    kc=kc,
                    etc_mm=etc_mm,
                    crop_stage=crop_stage,
                    precip_mm=day.precip_mm,
                    effective_precip_mm=p_eff,
                    irrigation_mm=day_irrigation_mm,
                    daily_balance_mm=None,
                    cumulative_deficit_mm=None,
                    status="insufficient_inputs",
                    missing_inputs=row_missing,
                    assumptions=row_assumptions,
                )
            )
            continue

        daily_bal = round(p_eff + day_irrigation_mm - etc_mm, 3)
        running_deficit_mm = min(active_taw_mm, max(0.0, running_deficit_mm - daily_bal))
        cum_def = round(running_deficit_mm, 3)
        latest_deficit = cum_def

        rows.append(
            DailyWaterBalanceRow(
                balance_date=day.local_date,
                weather_provider=day.provider,
                weather_data_kind=day.data_kind,
                et0_mm=et0_res.et0_mm,
                kc=kc,
                etc_mm=etc_mm,
                crop_stage=crop_stage,
                precip_mm=day.precip_mm,
                effective_precip_mm=p_eff,
                irrigation_mm=day_irrigation_mm,
                daily_balance_mm=daily_bal,
                cumulative_deficit_mm=cum_def,
                status="computed",
                missing_inputs=[],
                assumptions=row_assumptions,
            )
        )

    computed_rows = [r for r in rows if r.status == "computed"]
    overall_status = (
        "computed"
        if not global_missing and len(computed_rows) > 0
        else "insufficient_inputs"
    )
    if not sorted_inputs and not global_missing and "weather_records" not in all_missing_inputs:
        all_missing_inputs.append("weather_records")

    return WaterBalanceSeriesResult(
        rows=rows,
        status=overall_status,
        missing_inputs=all_missing_inputs,
        assumptions=base_assumptions,
        method_version=FAO56_WB_METHOD_VERSION,
        total_et0_mm=round(total_et0, 3) if et0_count > 0 else None,
        total_etc_mm=round(total_etc, 3) if etc_count > 0 else None,
        total_precip_mm=round(total_precip, 3) if precip_count > 0 else None,
        total_effective_precip_mm=round(total_eff_precip, 3) if eff_precip_count > 0 else None,
        latest_cumulative_deficit_mm=latest_deficit,
        missing_days=missing_days,
    )
