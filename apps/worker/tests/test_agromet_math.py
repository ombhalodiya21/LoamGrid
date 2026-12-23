# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import csv
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from loamgrid_core.agromet.disease_screening import (
    DISEASE_SCREENING_DISCLAIMER,
    evaluate_disease_screening,
)
from loamgrid_core.agromet.fao56 import (
    CropPresetParams,
    DailyWeatherInput,
    compute_crop_kc,
    compute_daily_et0,
    compute_water_balance_series,
    wind_10m_to_2m,
)
from loamgrid_core.agromet.gdd import compute_gdd_series
from loamgrid_core.agromet.series import select_best_daily_series
from loamgrid_core.agromet.spray_windows import (
    HourlySprayInput,
    classify_hourly_spray_windows,
    compute_wet_bulb_stull_c,
)

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "fao56_cabinda_and_gujarat.csv"


def _load_fixture_rows() -> list[dict[str, str]]:
    with FIXTURE_PATH.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_wind_10m_to_2m_matches_fao56_eq47() -> None:
    # FAO-56 Eq. 47: u2 = u10 * 4.87 / ln(67.8 * 10 - 5.42)
    converted = wind_10m_to_2m(4.0)
    assert converted == pytest.approx(2.9918, abs=0.001)
    with pytest.raises(ValueError, match="non-negative"):
        wind_10m_to_2m(-0.5)


def test_fao56_reference_et0_and_gujarat_csv_fixtures() -> None:
    rows = _load_fixture_rows()
    by_site: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        by_site.setdefault(row["site"], []).append(row)

    # 1. Exact Allen et al. (1998) FAO-56 Example 18 (Uccle, Brussels, July 6) -> 3.88 mm/day
    uccle = by_site["uccle_ex18"][0]
    uccle_res = compute_daily_et0(
        tmin_c=float(uccle["tmin_c"]),
        tmax_c=float(uccle["tmax_c"]),
        rh_mean_pct=None,
        rh_min_pct=float(uccle["rh_min_pct"]),
        rh_max_pct=float(uccle["rh_max_pct"]),
        wind_2m_ms=float(uccle["wind_2m_ms"]),
        solar_rad_mj_m2=float(uccle["solar_rad_mj_m2"]),
        latitude_deg=float(uccle["latitude_deg"]),
        elevation_m=float(uccle["elevation_m"]),
        day_of_year=int(uccle["day_of_year"]),
    )
    assert uccle_res.status == "computed"
    assert uccle_res.et0_mm is not None
    assert uccle_res.et0_mm == pytest.approx(float(uccle["expected_et0_mm"]), abs=0.05)

    # 2. Cabinda parameter set (lat -5.55, elev 20m, DOY 135) -> exact Allen et al. 1998 math = 5.295 mm/day
    cabinda = by_site["cabinda_params"][0]
    cabinda_res = compute_daily_et0(
        tmin_c=float(cabinda["tmin_c"]),
        tmax_c=float(cabinda["tmax_c"]),
        rh_mean_pct=None,
        rh_min_pct=float(cabinda["rh_min_pct"]),
        rh_max_pct=float(cabinda["rh_max_pct"]),
        wind_2m_ms=float(cabinda["wind_2m_ms"]),
        solar_rad_mj_m2=float(cabinda["solar_rad_mj_m2"]),
        latitude_deg=float(cabinda["latitude_deg"]),
        elevation_m=float(cabinda["elevation_m"]),
        day_of_year=int(cabinda["day_of_year"]),
    )
    assert cabinda_res.status == "computed"
    assert cabinda_res.et0_mm is not None
    assert cabinda_res.et0_mm == pytest.approx(float(cabinda["expected_et0_mm"]), abs=0.01)

    # 3. Eq. 19 fallback using rh_mean_pct when rh_min/rh_max omitted
    eq19_res = compute_daily_et0(
        tmin_c=25.6,
        tmax_c=34.8,
        rh_mean_pct=73.5,
        rh_min_pct=None,
        rh_max_pct=None,
        wind_2m_ms=2.078,
        solar_rad_mj_m2=22.07,
        latitude_deg=-5.55,
        elevation_m=20.0,
        day_of_year=135,
    )
    assert eq19_res.status == "computed"
    assert any("Eq. 19" in a for a in eq19_res.assumptions)

    # 4. Gujarat Winter Wheat multi-day water balance & GDD CSV fixture
    gujarat_rows = by_site["gujarat_wheat"]
    wheat_preset = CropPresetParams(
        slug="winter_wheat",
        name="Winter Wheat",
        base_temp_c=4.0,
        upper_temp_c=30.0,
        kc_ini=0.40,
        kc_mid=1.15,
        kc_end=0.25,
        stage_days_json={"ini": 30, "dev": 140, "mid": 40, "late": 30},
    )
    sowing_date = date(2025, 11, 15)
    daily_inputs = [
        DailyWeatherInput(
            local_date=date.fromisoformat(r["local_date"]),
            tmin_c=float(r["tmin_c"]),
            tmax_c=float(r["tmax_c"]),
            rh_mean_pct=None,
            rh_min_pct=float(r["rh_min_pct"]),
            rh_max_pct=float(r["rh_max_pct"]),
            wind_2m_ms=float(r["wind_2m_ms"]),
            solar_rad_mj_m2=float(r["solar_rad_mj_m2"]),
            precip_mm=float(r["precip_mm"]),
            latitude_deg=float(r["latitude_deg"]),
            elevation_m=float(r["elevation_m"]),
        )
        for r in gujarat_rows
    ]

    wb = compute_water_balance_series(daily_inputs, sowing_date, wheat_preset)
    gdd = compute_gdd_series(
        daily_inputs,
        sowing_date=sowing_date,
        base_temp_c=wheat_preset.base_temp_c,
        upper_temp_c=wheat_preset.upper_temp_c,
    )
    assert wb.status == "computed"
    assert gdd.status == "computed"
    assert gdd.missing_days == 0
    assert gdd.observed_days == 5
    assert any("TAW = 100 mm" in a for a in wb.assumptions)

    for expected, wb_row, gdd_row in zip(gujarat_rows, wb.rows, gdd.rows, strict=True):
        assert wb_row.et0_mm == pytest.approx(float(expected["expected_et0_mm"]), abs=0.01)
        assert wb_row.kc == pytest.approx(float(expected["expected_kc"]), abs=0.001)
        assert wb_row.etc_mm == pytest.approx(float(expected["expected_etc_mm"]), abs=0.01)
        assert wb_row.effective_precip_mm == pytest.approx(
            float(expected["expected_eff_precip_mm"]), abs=0.01
        )
        assert wb_row.cumulative_deficit_mm == pytest.approx(
            float(expected["expected_cum_deficit_mm"]), abs=0.01
        )
        assert gdd_row.gdd_daily == pytest.approx(float(expected["expected_gdd_daily"]), abs=0.02)
        assert gdd_row.gdd_cumulative == pytest.approx(
            float(expected["expected_gdd_cumulative"]), abs=0.02
        )


def test_missing_weather_or_season_inputs_return_insufficient_inputs_never_zero() -> None:
    missing_rad = compute_daily_et0(
        tmin_c=12.0,
        tmax_c=24.0,
        rh_mean_pct=60.0,
        rh_min_pct=None,
        rh_max_pct=None,
        wind_2m_ms=2.0,
        solar_rad_mj_m2=None,
        latitude_deg=22.3,
        elevation_m=138.0,
        day_of_year=348,
    )
    assert missing_rad.status == "insufficient_inputs"
    assert missing_rad.et0_mm is None
    assert "solar_rad_mj_m2" in missing_rad.missing_inputs

    missing_temp = compute_daily_et0(
        tmin_c=None,
        tmax_c=24.0,
        rh_mean_pct=60.0,
        rh_min_pct=None,
        rh_max_pct=None,
        wind_2m_ms=2.0,
        solar_rad_mj_m2=16.0,
        latitude_deg=22.3,
        elevation_m=138.0,
        day_of_year=348,
    )
    assert missing_temp.status == "insufficient_inputs"
    assert missing_temp.et0_mm is None
    assert "tmin_c" in missing_temp.missing_inputs

    # Water balance without sowing_date / crop_preset computes reference ET0 where possible
    # and marks etc_mm/water_balance insufficient_inputs naming exact missing fields.
    wb_no_season = compute_water_balance_series(
        [
            DailyWeatherInput(
                local_date=date(2025, 12, 14),
                tmin_c=11.0,
                tmax_c=26.0,
                rh_mean_pct=55.0,
                rh_min_pct=None,
                rh_max_pct=None,
                wind_2m_ms=1.8,
                solar_rad_mj_m2=16.5,
                precip_mm=0.0,
                latitude_deg=22.3,
                elevation_m=138.0,
            )
        ],
        season_sowing_date=None,
        crop_preset=None,
    )
    assert wb_no_season.status == "insufficient_inputs"
    assert wb_no_season.missing_inputs == ["season.sowing_date", "season.crop_preset"]
    assert wb_no_season.rows[0].et0_mm is not None
    assert wb_no_season.rows[0].etc_mm is None
    assert wb_no_season.rows[0].cumulative_deficit_mm is None


def test_crop_kc_stages() -> None:
    stages = {"ini": 20, "dev": 30, "mid": 40, "late": 20}
    assert compute_crop_kc(-1, 0.4, 1.15, 0.3, stages) == (None, "pre_sowing")
    assert compute_crop_kc(0, 0.4, 1.15, 0.3, stages) == (0.4, "initial")
    assert compute_crop_kc(35, 0.4, 1.15, 0.3, stages) == (0.775, "development")
    assert compute_crop_kc(60, 0.4, 1.15, 0.3, stages) == (1.15, "mid_season")
    assert compute_crop_kc(100, 0.4, 1.15, 0.3, stages) == (0.725, "late_season")
    assert compute_crop_kc(120, 0.4, 1.15, 0.3, stages) == (0.3, "post_harvest")


def test_gdd_explicitly_tracks_missing_days_without_zero_fill() -> None:
    sowing = date(2025, 11, 1)
    series: list[DailyWeatherInput] = []
    for idx in range(10):
        d = sowing + timedelta(days=idx)
        is_gap = idx in (3, 7)
        series.append(
            DailyWeatherInput(
                local_date=d,
                tmin_c=None if is_gap else 10.0,
                tmax_c=None if is_gap else 26.0,
                rh_mean_pct=60.0,
                rh_min_pct=None,
                rh_max_pct=None,
                wind_2m_ms=2.0,
                solar_rad_mj_m2=15.0,
                precip_mm=0.0,
                latitude_deg=22.3,
                elevation_m=138.0,
            )
        )

    res = compute_gdd_series(series, sowing_date=sowing, base_temp_c=8.0, upper_temp_c=30.0)
    assert res.status == "computed"
    assert res.observed_days == 8
    assert res.missing_days == 2
    # Each observed day contributes ((26 + 10)/2) - 8 = 10.0 GDD -> 80.0 total
    assert res.total_gdd == pytest.approx(80.0, abs=0.01)
    assert res.rows[3].is_missing is True
    assert res.rows[3].gdd_daily is None
    assert res.rows[3].gdd_cumulative is None


def test_spray_window_classifier_tags_go_caution_and_avoid_accurately() -> None:
    t0 = datetime(2026, 5, 1, 6, 0, tzinfo=UTC)
    hourly = [
        # 1. Ideal GO window: T=22C, RH=60% (Delta-T ~ 5.3C), wind 3 m/s (10.8 km/h), gust 5 m/s (18 km/h), 0% rain
        HourlySprayInput(t0, "06:00", 22.0, 60.0, 3.0, 5.0, 0.0, 5.0),
        # 2. High gust AVOID: gust 9.0 m/s = 32.4 km/h (> 28 km/h)
        HourlySprayInput(t0 + timedelta(hours=1), "07:00", 22.0, 60.0, 3.0, 9.0, 0.0, 5.0),
        # 3. Low Delta-T AVOID (< 1C): T=18C, RH=98%
        HourlySprayInput(t0 + timedelta(hours=2), "08:00", 18.0, 98.0, 2.0, 3.5, 0.0, 10.0),
        # 4. High Delta-T AVOID (> 10C): T=35C, RH=22%
        HourlySprayInput(t0 + timedelta(hours=3), "09:00", 35.0, 22.0, 2.0, 3.5, 0.0, 0.0),
        # 5. Rain probability > 35% AVOID
        HourlySprayInput(t0 + timedelta(hours=4), "10:00", 22.0, 65.0, 2.5, 4.0, 0.0, 45.0),
        # 6. Marginal wind CAUTION: 4.7 m/s = 16.9 km/h (>15 and <=22)
        HourlySprayInput(t0 + timedelta(hours=5), "11:00", 22.0, 60.0, 4.7, 5.5, 0.0, 10.0),
    ]

    result = classify_hourly_spray_windows(hourly)
    assert result.go_hours == 1
    assert result.caution_hours == 1
    assert result.avoid_hours == 4
    assert result.hours[0].status == "go"
    assert result.hours[1].status == "avoid"
    assert "wind_gust_exceeds_28_kmh" in result.hours[1].reasons
    assert result.hours[2].status == "avoid"
    assert "delta_t_below_1c_inversion_or_runoff_risk" in result.hours[2].reasons
    assert result.hours[3].status == "avoid"
    assert "delta_t_above_10c_evaporation_risk" in result.hours[3].reasons
    assert result.hours[4].status == "avoid"
    assert "precip_probability_exceeds_35_pct" in result.hours[4].reasons
    assert result.hours[5].status == "caution"


def test_disease_screening_is_always_provisional_with_disclaimer() -> None:
    t0 = datetime(2026, 5, 1, 0, 0, tzinfo=UTC)
    hourly = [
        HourlySprayInput(
            observed_at=t0 + timedelta(hours=i),
            local_time_label=f"{i % 24:02d}:00",
            temp_c=21.0,
            rh_pct=90.0 if i < 16 else 65.0,
            wind_10m_ms=2.0,
            wind_gust_10m_ms=3.5,
            precip_mm=0.8 if i < 16 else 0.0,
            precip_prob_pct=40.0 if i < 16 else 10.0,
        )
        for i in range(48)
    ]

    res = evaluate_disease_screening(hourly)
    assert res.epistemic_badge == "PROVISIONAL"
    assert res.disclaimer == DISEASE_SCREENING_DISCLAIMER
    assert "not a validated disease forecast or diagnosis" in res.disclaimer
    assert res.risk_level == "elevated"
    assert res.matched_hours == 16
    assert res.precip_48h_mm == pytest.approx(12.8, abs=0.01)

    insufficient = evaluate_disease_screening(hourly[:5])
    assert insufficient.epistemic_badge == "PROVISIONAL"
    assert insufficient.risk_level == "insufficient_inputs"
    assert insufficient.missing_inputs == ["hourly_weather_72h"]


def test_fao56_polar_winter_rso_zero_rh_clamping_and_invalid_record_rejection() -> None:
    # 1. Polar winter where R_a = 0 and R_so = 0 -> must not raise ZeroDivisionError
    polar = compute_daily_et0(
        tmin_c=-18.0,
        tmax_c=-12.0,
        rh_mean_pct=82.0,
        rh_min_pct=None,
        rh_max_pct=None,
        wind_2m_ms=3.0,
        solar_rad_mj_m2=0.0,
        latitude_deg=75.0,
        elevation_m=50.0,
        day_of_year=355,
    )
    assert polar.status == "computed"
    assert polar.et0_mm is not None and polar.et0_mm >= 0.0

    # 2. Minor sensor/model rounding drift on RH clamped cleanly into [0.0, 100.0]
    clamped = compute_daily_et0(
        tmin_c=15.0,
        tmax_c=25.0,
        rh_mean_pct=None,
        rh_min_pct=-0.3,
        rh_max_pct=100.4,
        wind_2m_ms=2.0,
        solar_rad_mj_m2=18.0,
        latitude_deg=22.3,
        elevation_m=138.0,
        day_of_year=120,
    )
    assert clamped.status == "computed"
    assert any("clamped to [0.0, 100.0]%" in a for a in clamped.assumptions)

    # 3. Invalid records (tmax < tmin, negative wind, negative radiation) -> insufficient_inputs
    bad_temp = compute_daily_et0(
        tmin_c=28.0,
        tmax_c=22.0,
        rh_mean_pct=50.0,
        rh_min_pct=None,
        rh_max_pct=None,
        wind_2m_ms=2.0,
        solar_rad_mj_m2=15.0,
        latitude_deg=22.3,
        elevation_m=138.0,
        day_of_year=120,
    )
    assert bad_temp.status == "insufficient_inputs"
    assert bad_temp.et0_mm is None
    assert "invalid_temp_range:tmax_lt_tmin" in bad_temp.missing_inputs

    bad_wind_rad = compute_daily_et0(
        tmin_c=12.0,
        tmax_c=22.0,
        rh_mean_pct=50.0,
        rh_min_pct=None,
        rh_max_pct=None,
        wind_2m_ms=-1.2,
        solar_rad_mj_m2=-0.5,
        latitude_deg=22.3,
        elevation_m=138.0,
        day_of_year=120,
    )
    assert bad_wind_rad.status == "insufficient_inputs"
    assert "invalid_wind_2m_ms:negative" in bad_wind_rad.missing_inputs
    assert "invalid_solar_rad_mj_m2:negative" in bad_wind_rad.missing_inputs


def test_water_balance_taw_calibration_hook_and_pre_sowing() -> None:
    wheat_preset = CropPresetParams(
        slug="winter_wheat",
        name="Winter Wheat",
        base_temp_c=4.0,
        upper_temp_c=30.0,
        kc_ini=0.40,
        kc_mid=1.15,
        kc_end=0.25,
        stage_days_json={"ini": 30, "dev": 140, "mid": 40, "late": 30},
    )
    sowing = date(2026, 11, 1)
    daily = [
        DailyWeatherInput(
            local_date=sowing,
            tmin_c=12.0,
            tmax_c=28.0,
            rh_mean_pct=50.0,
            rh_min_pct=None,
            rh_max_pct=None,
            wind_2m_ms=2.0,
            solar_rad_mj_m2=18.0,
            precip_mm=0.0,
            latitude_deg=22.3,
            elevation_m=138.0,
        )
    ]

    calibrated = compute_water_balance_series(
        daily,
        sowing,
        wheat_preset,
        taw_mm=145.0,
        taw_source="soilgrids_v2",
        as_of_date=sowing,
    )
    assert calibrated.status == "computed"
    assert any("TAW = 145 mm (source: soilgrids_v2)" in a for a in calibrated.assumptions)

    # Future sowing_date -> calm pre_sowing status
    pre = compute_water_balance_series(
        daily,
        date(2027, 2, 1),
        wheat_preset,
        as_of_date=date(2026, 12, 23),
    )
    assert pre.status == "pre_sowing"
    assert pre.missing_days == 0
    assert pre.missing_inputs == []
    assert pre.rows == []


def test_gdd_exact_calendar_missing_days_and_future_pre_sowing() -> None:
    sowing = date(2026, 12, 1)
    farm_today = date(2026, 12, 6)  # 6 calendar days: Dec 1..6
    # Provide only Dec 1, Dec 2, Dec 5 -> Dec 3, Dec 4, Dec 6 completely absent from weather_records!
    sparse = [
        DailyWeatherInput(
            local_date=d,
            tmin_c=10.0,
            tmax_c=26.0,
            rh_mean_pct=60.0,
            rh_min_pct=None,
            rh_max_pct=None,
            wind_2m_ms=2.0,
            solar_rad_mj_m2=15.0,
            precip_mm=0.0,
            latitude_deg=22.3,
            elevation_m=138.0,
        )
        for d in (date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 5))
    ]
    res = compute_gdd_series(
        sparse,
        sowing_date=sowing,
        base_temp_c=8.0,
        upper_temp_c=30.0,
        as_of_date=farm_today,
    )
    assert res.status == "computed"
    assert res.observed_days == 3
    assert res.missing_days == 3
    assert len(res.rows) == 6
    assert res.total_gdd == pytest.approx(30.0, abs=0.01)

    # Capped at expected_harvest_date when expected_harvest_date < farm_today
    harvested = compute_gdd_series(
        sparse,
        sowing_date=sowing,
        base_temp_c=8.0,
        upper_temp_c=30.0,
        as_of_date=farm_today,
        expected_harvest_date=date(2026, 12, 4),
    )
    assert harvested.observed_days == 2
    assert harvested.missing_days == 2  # Dec 3 and Dec 4
    assert len(harvested.rows) == 4

    # Future sowing_date -> pre_sowing
    pre = compute_gdd_series(
        sparse,
        sowing_date=date(2027, 1, 15),
        base_temp_c=8.0,
        upper_temp_c=30.0,
        as_of_date=farm_today,
    )
    assert pre.status == "pre_sowing"
    assert pre.observed_days == 0
    assert pre.missing_days == 0
    assert pre.missing_inputs == []
    assert any("pre-sowing" in a or "sowing_date" in a for a in pre.assumptions)


def test_spray_window_stull_bounds_and_exact_edges() -> None:
    # 1. Stull direct bounds validation
    with pytest.raises(ValueError, match="rh_pct"):
        compute_wet_bulb_stull_c(20.0, 4.9)
    with pytest.raises(ValueError, match="rh_pct"):
        compute_wet_bulb_stull_c(20.0, 100.1)
    with pytest.raises(ValueError, match="temp_c"):
        compute_wet_bulb_stull_c(-20.1, 60.0)
    with pytest.raises(ValueError, match="temp_c"):
        compute_wet_bulb_stull_c(50.1, 60.0)

    # RH = 5% and 100% are valid endpoints
    assert isinstance(compute_wet_bulb_stull_c(20.0, 5.0), float)
    assert isinstance(compute_wet_bulb_stull_c(20.0, 100.0), float)

    # 2. Boundary checks: wind 15.0 vs 15.1 km/h, gust 20.0 vs 28.1 km/h, delta-T ~ 2.0 vs 8.0 vs > 10.0, out-of-range
    t0 = datetime(2026, 5, 1, 6, 0, tzinfo=UTC)
    hourly = [
        # wind = 15.0 km/h (4.167 m/s), gust = 20.0 km/h (5.556 m/s), T=22, RH=60 -> GO
        HourlySprayInput(t0, "06:00", 22.0, 60.0, 15.0 / 3.6, 20.0 / 3.6, 0.0, 0.0),
        # wind = 15.1 km/h (4.195 m/s) -> CAUTION
        HourlySprayInput(t0 + timedelta(hours=1), "07:00", 22.0, 60.0, 15.1 / 3.6, 20.0 / 3.6, 0.0, 0.0),
        # gust = 28.1 km/h -> AVOID
        HourlySprayInput(t0 + timedelta(hours=2), "08:00", 22.0, 60.0, 3.0, 28.1 / 3.6, 0.0, 0.0),
        # delta_t ~ 1.9 C (T=20, RH=84 -> Tw=18.08 -> delta_t=1.92) -> CAUTION
        HourlySprayInput(t0 + timedelta(hours=3), "09:00", 20.0, 84.0, 2.0, 3.0, 0.0, 0.0),
        # delta_t ~ 2.05 C (T=20, RH=83 -> Tw=17.95 -> delta_t=2.05) -> GO
        HourlySprayInput(t0 + timedelta(hours=4), "10:00", 20.0, 83.0, 2.0, 3.0, 0.0, 0.0),
        # delta_t ~ 7.98 C (T=25, RH=45 -> Tw=17.02 -> delta_t=7.98) -> GO
        HourlySprayInput(t0 + timedelta(hours=5), "11:00", 25.0, 45.0, 2.0, 3.0, 0.0, 0.0),
        # delta_t > 10.0 C (T=30, RH=33 -> Tw=19.22 -> delta_t=10.78) -> AVOID
        HourlySprayInput(t0 + timedelta(hours=6), "12:00", 30.0, 33.0, 2.0, 3.0, 0.0, 0.0),
        # RH = 4% (< 5%) -> UNAVAILABLE
        HourlySprayInput(t0 + timedelta(hours=7), "13:00", 25.0, 4.0, 2.0, 3.0, 0.0, 0.0),
        # Missing wind -> UNAVAILABLE
        HourlySprayInput(t0 + timedelta(hours=8), "14:00", 22.0, 60.0, None, None, 0.0, 0.0),
    ]
    res = classify_hourly_spray_windows(hourly)
    assert any("Stull (2011)" in a for a in res.assumptions)
    assert res.hours[0].status == "go"
    assert res.hours[0].wind_10m_kmh == 15.0
    assert res.hours[1].status == "caution"
    assert res.hours[1].wind_10m_kmh == 15.1
    assert res.hours[2].status == "avoid"
    assert "wind_gust_exceeds_28_kmh" in res.hours[2].reasons
    assert res.hours[3].status == "caution"
    assert "delta_t_below_2c_slow_drying" in res.hours[3].reasons
    assert res.hours[4].status == "go"
    assert res.hours[5].status == "go"
    assert res.hours[6].status == "avoid"
    assert res.hours[7].status == "unavailable"
    assert res.hours[7].reasons == ["stull_wet_bulb_out_of_valid_range"]
    assert res.hours[8].status == "unavailable"


def test_select_best_daily_series_precedence() -> None:
    from dataclasses import dataclass

    @dataclass
    class _StubRec:
        local_date: date
        provider: str
        data_kind: str
        retrieved_at: datetime
        tmin_c: float | None = 10.0
        tmax_c: float | None = 25.0
        rh_pct: float | None = 60.0
        rh_min_pct: float | None = None
        rh_max_pct: float | None = None
        wind_2m_ms: float | None = 2.0
        solar_rad_mj_m2: float | None = 16.0
        precip_mm: float | None = 1.5

    d1 = date(2026, 12, 10)
    d2 = date(2026, 12, 11)
    d3 = date(2026, 12, 12)
    t_old = datetime(2026, 12, 12, 1, 0, tzinfo=UTC)
    t_new = datetime(2026, 12, 12, 6, 0, tzinfo=UTC)

    records = [
        # d1: forecast vs reanalysis (open_meteo) vs reanalysis (nasa_power) vs observed -> observed wins
        _StubRec(d1, "open_meteo", "forecast", t_new, precip_mm=5.0),
        _StubRec(d1, "nasa_power", "reanalysis", t_new, precip_mm=4.0),
        _StubRec(d1, "open_meteo", "reanalysis", t_old, precip_mm=3.0),
        _StubRec(d1, "manual", "observed", t_old, precip_mm=2.0),
        # d2: partial open_meteo reanalysis (missing solar+tmin) vs complete nasa_power reanalysis -> nasa_power wins
        _StubRec(d2, "open_meteo", "reanalysis", t_new, tmin_c=None, solar_rad_mj_m2=None, precip_mm=1.0),
        _StubRec(d2, "nasa_power", "reanalysis", t_old, precip_mm=2.5),
        # d3: both complete -> open_meteo beats nasa_power, newer retrieved_at wins ties
        _StubRec(d3, "nasa_power", "reanalysis", t_new, precip_mm=9.0),
        _StubRec(d3, "open_meteo", "reanalysis", t_old, precip_mm=1.0),
        _StubRec(d3, "open_meteo", "reanalysis", t_new, precip_mm=3.0),
    ]

    merged = select_best_daily_series(records)
    assert [r.local_date for r in merged] == [d1, d2, d3]
    assert merged[0].data_kind == "observed"
    assert merged[0].precip_mm == 2.0
    assert merged[1].provider == "nasa_power"
    assert merged[1].precip_mm == 2.5
    assert merged[2].provider == "open_meteo"
    assert merged[2].precip_mm == 3.0
