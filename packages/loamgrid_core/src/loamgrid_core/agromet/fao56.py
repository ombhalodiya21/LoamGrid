# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import math
from collections.abc import Sequence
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
    status: str  # "computed" | "insufficient_inputs"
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
    """Compute daily grass reference ET0 (mm/day) via Allen et al. (1998) FAO-56 Eq. 6."""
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

    if tmax_c < tmin_c:
        raise ValueError(f"tmax_c ({tmax_c}) must be >= tmin_c ({tmin_c}).")
    if wind_2m_ms < 0.0:
        raise ValueError(f"wind_2m_ms ({wind_2m_ms}) must be >= 0.")
    if solar_rad_mj_m2 < 0.0:
        raise ValueError(f"solar_rad_mj_m2 ({solar_rad_mj_m2}) must be >= 0.")
    if not (1 <= day_of_year <= 366):
        raise ValueError(f"day_of_year ({day_of_year}) must be in [1, 366].")
    if not (-90.0 <= latitude_deg <= 90.0):
        raise ValueError(f"latitude_deg ({latitude_deg}) must be in [-90, 90].")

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

    # Eq. 17 or Eq. 19: Actual vapor pressure
    assumptions: list[str] = ["Daily soil heat flux density G assumed 0 MJ/m2/day (FAO-56 Eq. 42)."]
    if rh_min_pct is not None and rh_max_pct is not None:
        e_a = ((e0_tmin * (rh_max_pct / 100.0)) + (e0_tmax * (rh_min_pct / 100.0))) / 2.0
        assumptions.append("Actual vapor pressure ea computed via FAO-56 Eq. 17 using RHmin and RHmax.")
    else:
        assert rh_mean_pct is not None
        e_a = (rh_mean_pct / 100.0) * e_s
        assumptions.append("Actual vapor pressure ea computed via FAO-56 Eq. 19 using RHmean.")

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
) -> WaterBalanceSeriesResult:
    """Compute daily ET0, Kc, ETc, effective rain, net balance, and cumulative deficit."""
    if default_taw_mm <= 0.0:
        raise ValueError("default_taw_mm must be positive.")

    global_missing: list[str] = []
    if season_sowing_date is None:
        global_missing.append("season.sowing_date")
    if crop_preset is None:
        global_missing.append("season.crop_preset")

    taw_label = int(default_taw_mm) if default_taw_mm.is_integer() else default_taw_mm
    base_assumptions = [
        (
            f"Uncalibrated default root-zone TAW = {taw_label} mm; "
            "calibrate with soil lab/sensor data in Phases 9/15."
        ),
        "Effective precipitation estimated as P_eff = 0.8 * P when P > 0 (0.0 when P == 0).",
    ]

    sorted_inputs = sorted(daily_inputs, key=lambda item: item.local_date)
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

    for day in sorted_inputs:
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

        if day.precip_mm is not None:
            p_eff = round(0.8 * day.precip_mm, 3) if day.precip_mm > 0.0 else 0.0
            total_precip += day.precip_mm
            precip_count += 1
            total_eff_precip += p_eff
            eff_precip_count += 1
        else:
            p_eff = None

        row_missing: list[str] = list(global_missing)
        for field_name in et0_res.missing_inputs:
            if field_name not in row_missing:
                row_missing.append(field_name)
        if day.precip_mm is None and "precip_mm" not in row_missing:
            row_missing.append("precip_mm")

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
                    irrigation_mm=day.irrigation_mm,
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
        days_since = (day.local_date - season_sowing_date).days
        kc, crop_stage = compute_crop_kc(
            days_since,
            crop_preset.kc_ini,
            crop_preset.kc_mid,
            crop_preset.kc_end,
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
                    irrigation_mm=day.irrigation_mm,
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
                    irrigation_mm=day.irrigation_mm,
                    daily_balance_mm=None,
                    cumulative_deficit_mm=None,
                    status="insufficient_inputs",
                    missing_inputs=row_missing,
                    assumptions=row_assumptions,
                )
            )
            continue

        daily_bal = round(p_eff + day.irrigation_mm - etc_mm, 3)
        running_deficit_mm = min(default_taw_mm, max(0.0, running_deficit_mm - daily_bal))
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
                irrigation_mm=day.irrigation_mm,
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
    if not sorted_inputs and not global_missing:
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
