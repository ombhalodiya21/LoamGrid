# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from datetime import UTC, datetime

from loamgrid_api.schemas.demo import (
    DemoAdvisoryData,
    DemoComparisonSeries,
    DemoParcel,
    DemoParcelGeometry,
    DemoSatellitePassData,
    DemoScoutingLog,
    DemoSoilBaselineData,
    DemoSoilDepthHorizon,
    DemoSoilLabAssayData,
    DemoWaterBalanceData,
    DemoWaterBalanceDay,
    DemoWeatherDay,
    DemoWeatherSummaryData,
    DemoWorkspaceResponse,
    GeoPoint,
    SvgCoordinate,
)
from loamgrid_core.provenance import (
    DataKind,
    EpistemicBadge,
    ObservedTimeRange,
    ProvenancedResponse,
    ProvenanceEnvelope,
    UncertaintyBounds,
    UncertaintySpec,
)

_SEED_RETRIEVED_AT = datetime(2026, 12, 18, 6, 15, 0, tzinfo=UTC)
_S2_CLEAR_OBSERVED = datetime(2026, 12, 14, 5, 32, 11, tzinfo=UTC)
_S2_CLOUDY_OBSERVED = datetime(2026, 12, 17, 5, 32, 9, tzinfo=UTC)
_S2_CLEAR_SCENE_ID = "S2A_MSIL2A_20261214T053211_N0511_R105_T43QCG_20261214T084112"
_S2_CLOUDY_SCENE_ID = "S2B_MSIL2A_20261217T053209_N0511_R105_T43QCG_20261217T090418"
_S2_CITATION = (
    "Contains modified Copernicus Sentinel data [2026]. "
    "ESA and Copernicus do not endorse derivative outputs."
)
_OPEN_METEO_CITATION = "Weather data by Open-Meteo.com (https://open-meteo.com/), CC BY 4.0."
_NASA_POWER_CITATION = (
    "NASA Langley Research Center (LaRC) POWER Project funded through the "
    "NASA Earth Science/Applied Science Program."
)
_SOILGRIDS_CITATION = (
    "SoilGrids v2.0, ISRIC - World Soil Information (Poggio et al. 2021), CC BY 4.0."
)


def _s2_ndvi_pass(
    *,
    mean: float,
    p10: float,
    p90: float,
) -> ProvenancedResponse[DemoSatellitePassData]:
    return ProvenancedResponse(
        data=DemoSatellitePassData(
            scene_id=_S2_CLEAR_SCENE_ID,
            index_code="NDVI",
            formula="(B08 - B04) / (B08 + B04)",
            status="ready",
            mean=mean,
            p10=p10,
            p90=p90,
            cloud_cover_pct=8.0,
            valid_pixel_fraction=0.92,
            pixel_count_total=1840,
            pixel_count_valid=1693,
            scl_rule_version="scl-v1.0.0",
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.SATELLITE_DERIVED,
            epistemic_badge=EpistemicBadge.ESTIMATED,
            source_name="Copernicus Sentinel-2 L2A (Microsoft Planetary Computer STAC)",
            source_identifier=_S2_CLEAR_SCENE_ID,
            source_citation=_S2_CITATION,
            retrieved_at=_SEED_RETRIEVED_AT,
            observed_at=_S2_CLEAR_OBSERVED,
            method_name="Sentinel-2 L2A NDVI with SCL cloud/shadow masking",
            method_version="ndvi-scl-v1.0.0",
            spatial_resolution_m=10.0,
            resampling_method=None,
            uncertainty=UncertaintySpec(
                metric="iqr",
                value=round(p90 - p10, 3),
                unit="index_units",
                valid_pixel_fraction=0.92,
                missing_days=None,
                notes="Native 10 m NIR (B08) and Red (B04) bands; 8.0% scene cloud/shadow excluded.",
            ),
            assumptions=[
                "Excluded SCL classes: 0 (no data), 1 (saturated), 3 (shadow), 8-10 (cloud/cirrus), 11 (snow/ice).",
                "Minimum valid_pixel_fraction threshold of 0.60 satisfied (0.92).",
            ],
            missing_inputs=[],
            advisory_boundary_note=(
                "Spectral vegetation index is a remote-sensing indicator, not a direct biomass or yield measurement."
            ),
        ),
    )


def _s2_ndmi_pass(
    *,
    mean: float,
    p10: float,
    p90: float,
) -> ProvenancedResponse[DemoSatellitePassData]:
    return ProvenancedResponse(
        data=DemoSatellitePassData(
            scene_id=_S2_CLEAR_SCENE_ID,
            index_code="NDMI",
            formula="(B08 - B11) / (B08 + B11)",
            status="ready",
            mean=mean,
            p10=p10,
            p90=p90,
            cloud_cover_pct=8.0,
            valid_pixel_fraction=0.92,
            pixel_count_total=1840,
            pixel_count_valid=1693,
            scl_rule_version="scl-v1.0.0",
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.SATELLITE_DERIVED,
            epistemic_badge=EpistemicBadge.ESTIMATED,
            source_name="Copernicus Sentinel-2 L2A (Microsoft Planetary Computer STAC)",
            source_identifier=_S2_CLEAR_SCENE_ID,
            source_citation=_S2_CITATION,
            retrieved_at=_SEED_RETRIEVED_AT,
            observed_at=_S2_CLEAR_OBSERVED,
            method_name="Sentinel-2 L2A NDMI canopy moisture with SCL cloud/shadow masking",
            method_version="ndmi-scl-v1.0.0",
            spatial_resolution_m=20.0,
            resampling_method="bilinear",
            uncertainty=UncertaintySpec(
                metric="iqr",
                value=round(p90 - p10, 3),
                unit="index_units",
                valid_pixel_fraction=0.92,
                missing_days=None,
                notes=(
                    "B11 SWIR band has 20 m native resolution resampled bilinearly to the 10 m B08 grid; "
                    "resampling does not create 10 m spatial detail."
                ),
            ),
            assumptions=[
                "Default canopy water index uses NDMI (B08-B11)/(B08+B11); NDWI is reserved strictly for open water.",
                "Excluded SCL classes: 0, 1, 3, 8, 9, 10, 11.",
            ],
            missing_inputs=[],
            advisory_boundary_note=(
                "Canopy water index indicates relative foliar water stress, not direct soil water content."
            ),
        ),
    )


def _s2_cloudy_unavailable_pass() -> ProvenancedResponse[DemoSatellitePassData]:
    return ProvenancedResponse(
        data=DemoSatellitePassData(
            scene_id=_S2_CLOUDY_SCENE_ID,
            index_code="NDVI",
            formula="(B08 - B04) / (B08 + B04)",
            status="unavailable",
            mean=None,
            p10=None,
            p90=None,
            cloud_cover_pct=74.0,
            valid_pixel_fraction=0.26,
            pixel_count_total=1840,
            pixel_count_valid=478,
            scl_rule_version="scl-v1.0.0",
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.SATELLITE_DERIVED,
            epistemic_badge=EpistemicBadge.UNAVAILABLE,
            source_name="Copernicus Sentinel-2 L2A (Microsoft Planetary Computer STAC)",
            source_identifier=_S2_CLOUDY_SCENE_ID,
            source_citation=_S2_CITATION,
            retrieved_at=_SEED_RETRIEVED_AT,
            observed_at=_S2_CLOUDY_OBSERVED,
            method_name="Sentinel-2 L2A NDVI with SCL cloud/shadow masking",
            method_version="ndvi-scl-v1.0.0",
            spatial_resolution_m=10.0,
            resampling_method=None,
            uncertainty=UncertaintySpec(
                metric=None,
                value=None,
                unit=None,
                valid_pixel_fraction=0.26,
                missing_days=None,
                notes=(
                    "Scene rejected: valid_pixel_fraction (0.2600) is below the 0.60 threshold "
                    "due to 74.0% cloud and cloud-shadow coverage under SCL v1.0."
                ),
            ),
            assumptions=[
                "Scenes below valid_pixel_fraction 0.60 are marked UNAVAILABLE without interpolation.",
            ],
            missing_inputs=[],
            advisory_boundary_note=(
                "No spectral mean calculated for this overpass. Inspect earlier clear acquisitions "
                "or field scouting logs."
            ),
        ),
    )


def _weather_summary(parcel_code: str) -> ProvenancedResponse[DemoWeatherSummaryData]:
    days = [
        DemoWeatherDay(
            date="2026-12-12",
            temp_min_c=11.4,
            temp_max_c=23.2,
            precip_mm=0.0,
            wind_max_ms=2.8,
            et0_mm=3.4,
            spray_window="favorable",
        ),
        DemoWeatherDay(
            date="2026-12-13",
            temp_min_c=11.8,
            temp_max_c=24.0,
            precip_mm=0.0,
            wind_max_ms=3.1,
            et0_mm=3.6,
            spray_window="favorable",
        ),
        DemoWeatherDay(
            date="2026-12-14",
            temp_min_c=12.2,
            temp_max_c=24.8,
            precip_mm=0.0,
            wind_max_ms=4.6,
            et0_mm=3.9,
            spray_window="marginal",
        ),
        DemoWeatherDay(
            date="2026-12-15",
            temp_min_c=13.0,
            temp_max_c=25.1,
            precip_mm=1.2,
            wind_max_ms=5.8,
            et0_mm=3.8,
            spray_window="unsuitable",
        ),
        DemoWeatherDay(
            date="2026-12-16",
            temp_min_c=12.4,
            temp_max_c=23.7,
            precip_mm=0.4,
            wind_max_ms=3.4,
            et0_mm=3.5,
            spray_window="favorable",
        ),
        DemoWeatherDay(
            date="2026-12-17",
            temp_min_c=11.9,
            temp_max_c=22.6,
            precip_mm=3.8,
            wind_max_ms=6.2,
            et0_mm=2.9,
            spray_window="unsuitable",
        ),
        DemoWeatherDay(
            date="2026-12-18",
            temp_min_c=10.8,
            temp_max_c=22.1,
            precip_mm=0.0,
            wind_max_ms=2.6,
            et0_mm=3.2,
            spray_window="favorable",
        ),
    ]
    return ProvenancedResponse(
        data=DemoWeatherSummaryData(
            window_label="2026-12-12 to 2026-12-18 (7-day window)",
            total_precip_mm=5.4,
            mean_et0_mm_day=3.47,
            spray_window_note="4 favorable days (wind <= 3.5 m/s, zero active rain); 2 unsuitable days.",
            days=days,
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.FORECAST,
            epistemic_badge=EpistemicBadge.ESTIMATED,
            source_name="Open-Meteo Agro-Weather (Seeded Demo Snapshot)",
            source_identifier=f"open-meteo-demo-{parcel_code}-20261212-20261218",
            source_citation=_OPEN_METEO_CITATION,
            retrieved_at=_SEED_RETRIEVED_AT,
            observed_at=ObservedTimeRange(
                start=datetime(2026, 12, 12, 0, 0, 0, tzinfo=UTC),
                end=datetime(2026, 12, 18, 23, 59, 59, tzinfo=UTC),
            ),
            method_name="Gridded NWP daily reference ET0 and spray workability classification",
            method_version="weather-workability-v1.0.0",
            spatial_resolution_m=11000.0,
            resampling_method="nearest_grid_cell",
            uncertainty=UncertaintySpec(
                metric="missing_days",
                value=0,
                unit="days",
                valid_pixel_fraction=None,
                missing_days=0,
                notes="11 km gridded NWP forecast does not capture local windbreaks or micro-topography.",
            ),
            assumptions=[
                "Favorable spray window requires wind <= 3.5 m/s and 0.0 mm hourly precipitation.",
            ],
            missing_inputs=[],
            advisory_boundary_note=(
                "Verify wind speed, temperature inversion, and label buffer rules on-site prior to spraying."
            ),
        ),
    )


def _soil_baseline(parcel_code: str, offset: float) -> ProvenancedResponse[DemoSoilBaselineData]:
    horizons = [
        DemoSoilDepthHorizon(
            depth_interval_cm="0-5",
            soc_q05_g_kg=round(5.4 + offset, 1),
            soc_q50_g_kg=round(8.9 + offset, 1),
            soc_q95_g_kg=round(14.2 + offset, 1),
            ph_q50=7.4,
            clay_pct_q50=32.5,
        ),
        DemoSoilDepthHorizon(
            depth_interval_cm="5-15",
            soc_q05_g_kg=round(4.8 + offset, 1),
            soc_q50_g_kg=round(7.8 + offset, 1),
            soc_q95_g_kg=round(12.6 + offset, 1),
            ph_q50=7.5,
            clay_pct_q50=34.0,
        ),
        DemoSoilDepthHorizon(
            depth_interval_cm="15-30",
            soc_q05_g_kg=round(3.9 + offset, 1),
            soc_q50_g_kg=round(6.4 + offset, 1),
            soc_q95_g_kg=round(10.5 + offset, 1),
            ph_q50=7.6,
            clay_pct_q50=36.2,
        ),
        DemoSoilDepthHorizon(
            depth_interval_cm="30-60",
            soc_q05_g_kg=round(2.7 + offset, 1),
            soc_q50_g_kg=round(4.6 + offset, 1),
            soc_q95_g_kg=round(8.1 + offset, 1),
            ph_q50=7.7,
            clay_pct_q50=38.8,
        ),
        DemoSoilDepthHorizon(
            depth_interval_cm="60-100",
            soc_q05_g_kg=round(1.9 + offset, 1),
            soc_q50_g_kg=round(3.4 + offset, 1),
            soc_q95_g_kg=round(6.2 + offset, 1),
            ph_q50=7.8,
            clay_pct_q50=40.1,
        ),
        DemoSoilDepthHorizon(
            depth_interval_cm="100-200",
            soc_q05_g_kg=round(1.3 + offset, 1),
            soc_q50_g_kg=round(2.4 + offset, 1),
            soc_q95_g_kg=round(4.8 + offset, 1),
            ph_q50=7.9,
            clay_pct_q50=41.0,
        ),
    ]
    return ProvenancedResponse(
        data=DemoSoilBaselineData(
            source_scale_m=250.0,
            horizons=horizons,
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.GLOBAL_MODEL,
            epistemic_badge=EpistemicBadge.ESTIMATED,
            source_name="ISRIC SoilGrids v2.0",
            source_identifier=f"soilgrids_v2:6-depth:{parcel_code}",
            source_citation=_SOILGRIDS_CITATION,
            retrieved_at=_SEED_RETRIEVED_AT,
            observed_at=datetime(2021, 1, 1, 0, 0, 0, tzinfo=UTC),
            method_name="Quantile Random Forest 250 m spatial soil prediction",
            method_version="soilgrids-v2.0",
            spatial_resolution_m=250.0,
            resampling_method="bilinear",
            uncertainty=UncertaintySpec(
                metric="q05_q95_interval",
                value=UncertaintyBounds(
                    lower=round(5.4 + offset, 1),
                    upper=round(14.2 + offset, 1),
                ),
                unit="g/kg",
                valid_pixel_fraction=None,
                missing_days=None,
                notes="90% prediction interval at 0-5 cm; stored strictly separate from field lab assays.",
            ),
            assumptions=[
                "Static 250 m global baseline; never blended or averaged with lab_measured soil assays.",
                "Does not indicate current soil moisture or recent amendment history.",
            ],
            missing_inputs=[],
            advisory_boundary_note=(
                "Global modeled baseline for initial planning only. Collect physical soil cores "
                "before variable-rate prescriptions."
            ),
        ),
    )


def _soil_lab_assay(
    *,
    sample_code: str,
    sampled_on: str,
    soc_g_kg: float,
    ph_h2o: float,
    available_p_mg_kg: float,
) -> ProvenancedResponse[DemoSoilLabAssayData]:
    return ProvenancedResponse(
        data=DemoSoilLabAssayData(
            sample_code=sample_code,
            sampled_on=sampled_on,
            depth_interval_cm="0-15 cm",
            lab_name="Regional Agronomy & Soil Testing Laboratory",
            analytical_method="Walkley-Black Wet Oxidation (SOC) / 1:2.5 Water (pH)",
            soc_g_kg=soc_g_kg,
            ph_h2o=ph_h2o,
            available_p_mg_kg=available_p_mg_kg,
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.LAB_MEASURED,
            epistemic_badge=EpistemicBadge.MEASURED,
            source_name="Field Soil Laboratory Assay (Verified Demo Record)",
            source_identifier=sample_code,
            source_citation=f"Demonstration soil laboratory certificate {sample_code}.",
            retrieved_at=_SEED_RETRIEVED_AT,
            observed_at=datetime(2026, 11, 24, 8, 30, 0, tzinfo=UTC),
            method_name="Composite 10-core soil sampling + Walkley-Black assay",
            method_version="lab-assay-v1.0.0",
            spatial_resolution_m=None,
            resampling_method=None,
            uncertainty=UncertaintySpec(
                metric="std_dev",
                value=0.35,
                unit="g/kg",
                valid_pixel_fraction=None,
                missing_days=None,
                notes="Laboratory analytical repeatability across duplicate sub-samples.",
            ),
            assumptions=[
                "Stored in separate lab assay table; never averaged with SoilGrids 250 m baseline.",
            ],
            missing_inputs=[],
            advisory_boundary_note=(
                "Measured laboratory sample valid for the sampled composite zone and collection date."
            ),
        ),
    )


def _comparison_series(
    *,
    parcel_code: str,
    modeled: list[float | None],
    measured: list[float | None],
) -> DemoComparisonSeries:
    dates = ["Dec 08", "Dec 10", "Dec 12", "Dec 14", "Dec 16", "Dec 18"]
    modeled_prov: ProvenancedResponse[str] = ProvenancedResponse(
        data="FAO-56 root-zone modeled VWC",
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.REANALYSIS,
            epistemic_badge=EpistemicBadge.ESTIMATED,
            source_name="FAO-56 Water Balance Model (Seeded Demo)",
            source_identifier=f"fao56-vwc-{parcel_code}",
            source_citation=_NASA_POWER_CITATION,
            retrieved_at=_SEED_RETRIEVED_AT,
            observed_at=ObservedTimeRange(
                start=datetime(2026, 12, 8, 0, 0, 0, tzinfo=UTC),
                end=datetime(2026, 12, 18, 23, 59, 59, tzinfo=UTC),
            ),
            method_name="FAO-56 root-zone soil water balance",
            method_version="fao56-wb-v1.0.0",
            spatial_resolution_m=None,
            resampling_method=None,
            uncertainty=UncertaintySpec(
                metric="rmse",
                value=1.8,
                unit="%",
                valid_pixel_fraction=None,
                missing_days=0,
                notes="Modeled VWC derived from ETc and AWC assumptions; plotted with dashed hollow markers.",
            ),
            assumptions=["Modeled baseline series kept distinct from physical probe readings."],
            missing_inputs=[],
            advisory_boundary_note="Modeled water-balance estimate only.",
        ),
    )
    measured_prov: ProvenancedResponse[str] = ProvenancedResponse(
        data="Calibrated gravimetric/probe check",
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.OBSERVED,
            epistemic_badge=EpistemicBadge.MEASURED,
            source_name="Field Soil Probe & Gravimetric Check (Seeded Demo)",
            source_identifier=f"probe-check-{parcel_code}",
            source_citation="Valley View Demonstration Farm field instrumentation check.",
            retrieved_at=_SEED_RETRIEVED_AT,
            observed_at=ObservedTimeRange(
                start=datetime(2026, 12, 8, 0, 0, 0, tzinfo=UTC),
                end=datetime(2026, 12, 18, 23, 59, 59, tzinfo=UTC),
            ),
            method_name="15 cm capacitance probe calibrated to gravimetric core",
            method_version="field-probe-v1.0.0",
            spatial_resolution_m=None,
            resampling_method=None,
            uncertainty=UncertaintySpec(
                metric="sensor_accuracy",
                value=0.9,
                unit="%",
                valid_pixel_fraction=None,
                missing_days=0,
                notes="Direct field measurement plotted with solid filled markers.",
            ),
            assumptions=["Point measurement at representative loam zone."],
            missing_inputs=[],
            advisory_boundary_note="Measured point observation; inspect spatial variability across parcel.",
        ),
    )
    return DemoComparisonSeries(
        dates=dates,
        modeled_vwc_pct=modeled,
        measured_vwc_pct=measured,
        modeled_provenance=modeled_prov,
        measured_provenance=measured_prov,
    )


def build_demo_workspace(request_id: str) -> DemoWorkspaceResponse:
    """Build deterministic, read-only seeded demonstration workspace."""
    north_water_balance: ProvenancedResponse[DemoWaterBalanceData] = ProvenancedResponse(
        data=DemoWaterBalanceData(
            status="ready",
            crop_kc_mid=1.15,
            soil_awc_mm_per_m=150.0,
            latest_et0_mm=3.2,
            latest_etc_mm=3.68,
            latest_depletion_mm=34.2,
            latest_gdd_cumulative=486.5,
            daily_series=[
                DemoWaterBalanceDay(
                    date="2026-12-12",
                    et0_mm=3.4,
                    etc_mm=3.91,
                    root_zone_depletion_mm=24.8,
                    gdd_cumulative=428.0,
                ),
                DemoWaterBalanceDay(
                    date="2026-12-13",
                    et0_mm=3.6,
                    etc_mm=4.14,
                    root_zone_depletion_mm=28.9,
                    gdd_cumulative=438.4,
                ),
                DemoWaterBalanceDay(
                    date="2026-12-14",
                    et0_mm=3.9,
                    etc_mm=4.49,
                    root_zone_depletion_mm=33.4,
                    gdd_cumulative=449.2,
                ),
                DemoWaterBalanceDay(
                    date="2026-12-15",
                    et0_mm=3.8,
                    etc_mm=4.37,
                    root_zone_depletion_mm=36.6,
                    gdd_cumulative=460.1,
                ),
                DemoWaterBalanceDay(
                    date="2026-12-16",
                    et0_mm=3.5,
                    etc_mm=4.03,
                    root_zone_depletion_mm=40.2,
                    gdd_cumulative=469.6,
                ),
                DemoWaterBalanceDay(
                    date="2026-12-17",
                    et0_mm=2.9,
                    etc_mm=3.34,
                    root_zone_depletion_mm=39.7,
                    gdd_cumulative=478.0,
                ),
                DemoWaterBalanceDay(
                    date="2026-12-18",
                    et0_mm=3.2,
                    etc_mm=3.68,
                    root_zone_depletion_mm=34.2,
                    gdd_cumulative=486.5,
                ),
            ],
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.REANALYSIS,
            epistemic_badge=EpistemicBadge.ESTIMATED,
            source_name="NASA POWER + Parcel Agronomy Water Balance",
            source_identifier="fao56-north-block-20261212-20261218",
            source_citation=_NASA_POWER_CITATION,
            retrieved_at=_SEED_RETRIEVED_AT,
            observed_at=ObservedTimeRange(
                start=datetime(2026, 12, 12, 0, 0, 0, tzinfo=UTC),
                end=datetime(2026, 12, 18, 23, 59, 59, tzinfo=UTC),
            ),
            method_name="FAO-56 Single Crop Coefficient Root-Zone Water Balance",
            method_version="fao56-wb-v1.0.0",
            spatial_resolution_m=50000.0,
            resampling_method="nearest_grid_cell",
            uncertainty=UncertaintySpec(
                metric="rmse",
                value=3.2,
                unit="mm",
                valid_pixel_fraction=None,
                missing_days=0,
                notes="Assumes uniform 150 mm/m soil AWC and FAO-56 winter wheat Kc curve.",
            ),
            assumptions=[
                "Sowing date 2026-11-04 and Winter Wheat Kc_mid=1.15 applied.",
                "Effective rainfall computed via USDA SCS simplified fraction.",
            ],
            missing_inputs=[],
            advisory_boundary_note=(
                "Estimated water balance only. Confirm soil moisture tension in the root zone "
                "before scheduling irrigation."
            ),
        ),
    )

    south_water_balance: ProvenancedResponse[DemoWaterBalanceData] = ProvenancedResponse(
        data=DemoWaterBalanceData(
            status="insufficient_inputs",
            crop_kc_mid=None,
            soil_awc_mm_per_m=142.0,
            latest_et0_mm=3.2,
            latest_etc_mm=None,
            latest_depletion_mm=None,
            latest_gdd_cumulative=None,
            daily_series=[],
        ),
        provenance=ProvenanceEnvelope(
            data_kind=DataKind.REANALYSIS,
            epistemic_badge=EpistemicBadge.INSUFFICIENT_INPUTS,
            source_name="NASA POWER Daily Agroclimatology + Parcel Season Agronomy",
            source_identifier="fao56-south-terrace-missing-inputs",
            source_citation=_NASA_POWER_CITATION,
            retrieved_at=_SEED_RETRIEVED_AT,
            observed_at=ObservedTimeRange(
                start=datetime(2026, 12, 12, 0, 0, 0, tzinfo=UTC),
                end=datetime(2026, 12, 18, 23, 59, 59, tzinfo=UTC),
            ),
            method_name="FAO-56 Single Crop Coefficient Root-Zone Water Balance",
            method_version="fao56-wb-v1.0.0",
            spatial_resolution_m=50000.0,
            resampling_method="nearest_grid_cell",
            uncertainty=UncertaintySpec(
                metric=None,
                value=None,
                unit="mm",
                valid_pixel_fraction=None,
                missing_days=0,
                notes=(
                    "Reference ET0 (3.2 mm/day) is available, but crop ETc and root-zone depletion "
                    "are withheld until sowing date and crop Kc preset are provided."
                ),
            ),
            assumptions=[
                "Zero silent substitution rule: missing season parameters block ETc and depletion "
                "rather than defaulting to zero.",
            ],
            missing_inputs=["season.sowing_date", "crop_preset.kc_curve"],
            advisory_boundary_note=(
                "Provide season.sowing_date and crop_preset.kc_curve to calculate estimated crop ETc and depletion."
            ),
        ),
    )

    north_advisories: list[ProvenancedResponse[DemoAdvisoryData]] = [
        ProvenancedResponse(
            data=DemoAdvisoryData(
                advisory_id="adv-north-ndmi-01",
                severity="inspect",
                title="Inspect irrigation line on North Block",
                summary=(
                    "Canopy water index (NDMI, 20 m SWIR) declined by -0.068 along the eastern lateral "
                    "between Dec 04 and Dec 14 while cumulative root-zone depletion reached 40.2 mm."
                ),
                rule_code="ndmi_drop_plus_depletion_v1",
                thresholds=[
                    "NDMI 10-day delta <= -0.050 (observed: -0.068)",
                    "Estimated depletion >= 35.0 mm (observed: 40.2 mm)",
                ],
                linked_scene_id=_S2_CLEAR_SCENE_ID,
                linked_metric_delta="NDMI -0.068 (0.309 -> 0.241)",
            ),
            provenance=ProvenanceEnvelope(
                data_kind=DataKind.SATELLITE_DERIVED,
                epistemic_badge=EpistemicBadge.PROVISIONAL,
                source_name="LoamGrid Uncalibrated Screening Rule Engine",
                source_identifier=f"rule:ndmi_drop_plus_depletion_v1:{_S2_CLEAR_SCENE_ID}",
                source_citation=_S2_CITATION,
                retrieved_at=_SEED_RETRIEVED_AT,
                observed_at=_S2_CLEAR_OBSERVED,
                method_name="Uncalibrated regional NDMI + depletion threshold screening rule",
                method_version="advisory-screen-v1.0.0",
                spatial_resolution_m=20.0,
                resampling_method="bilinear",
                uncertainty=UncertaintySpec(
                    metric="valid_pixel_fraction",
                    value=0.92,
                    unit="fraction",
                    valid_pixel_fraction=0.92,
                    missing_days=0,
                    notes="Rule is uncalibrated for local cultivar pressure and nozzle uniformity.",
                ),
                assumptions=[
                    "Uncalibrated screening threshold only; inspect emitter pressure and soil moisture physically.",
                ],
                missing_inputs=[],
                advisory_boundary_note=(
                    "PROVISIONAL uncalibrated regional screening rule. Use to prioritize field "
                    "inspection, not as an automated diagnosis."
                ),
            ),
        ),
        ProvenancedResponse(
            data=DemoAdvisoryData(
                advisory_id="adv-north-spray-02",
                severity="caution",
                title="Marginal afternoon wind for foliar pass",
                summary=(
                    "Forecast wind speed rises to 5.8 m/s on Dec 15 and 6.2 m/s on Dec 17 with light rain; "
                    "schedule foliar passes within calm morning windows."
                ),
                rule_code="spray_wind_rain_screen_v1",
                thresholds=[
                    "Max wind > 4.5 m/s (forecast peak: 6.2 m/s)",
                    "Precipitation > 0.5 mm (forecast: 3.8 mm on Dec 17)",
                ],
                linked_scene_id=None,
                linked_metric_delta="Wind 6.2 m/s · Rain 3.8 mm",
            ),
            provenance=ProvenanceEnvelope(
                data_kind=DataKind.FORECAST,
                epistemic_badge=EpistemicBadge.PROVISIONAL,
                source_name="Open-Meteo Forecast + Screening Thresholds",
                source_identifier="rule:spray_wind_rain_screen_v1:north-block",
                source_citation=_OPEN_METEO_CITATION,
                retrieved_at=_SEED_RETRIEVED_AT,
                observed_at=_SEED_RETRIEVED_AT,
                method_name="Uncalibrated spray workability wind/rain threshold screening",
                method_version="spray-screen-v1.0.0",
                spatial_resolution_m=11000.0,
                resampling_method="nearest_grid_cell",
                uncertainty=UncertaintySpec(
                    metric="missing_days",
                    value=0,
                    unit="days",
                    valid_pixel_fraction=None,
                    missing_days=0,
                    notes="Check handheld anemometer readings before mixing tank loads.",
                ),
                assumptions=["Screening rule assumes standard medium-droplet boom application."],
                missing_inputs=[],
                advisory_boundary_note=(
                    "PROVISIONAL screening rule. Confirm local wind gusts and label buffer restrictions on-site."
                ),
            ),
        ),
    ]

    south_advisories: list[ProvenancedResponse[DemoAdvisoryData]] = [
        ProvenancedResponse(
            data=DemoAdvisoryData(
                advisory_id="adv-south-inputs-01",
                severity="info",
                title="Complete South Terrace season inputs to unlock ETc",
                summary=(
                    "South Terrace is missing sowing date and crop Kc preset, so crop water demand (ETc) "
                    "is intentionally withheld rather than substituted."
                ),
                rule_code="missing_agronomy_inputs_check_v1",
                thresholds=[
                    "Required fields: season.sowing_date, crop_preset.kc_curve",
                ],
                linked_scene_id=None,
                linked_metric_delta="2 missing inputs",
            ),
            provenance=ProvenanceEnvelope(
                data_kind=DataKind.REANALYSIS,
                epistemic_badge=EpistemicBadge.PROVISIONAL,
                source_name="LoamGrid Agronomy Completeness Check",
                source_identifier="rule:missing_agronomy_inputs_check_v1:south-terrace",
                source_citation="LoamGrid FAO-56 input validation policy.",
                retrieved_at=_SEED_RETRIEVED_AT,
                observed_at=_SEED_RETRIEVED_AT,
                method_name="Mandatory parameter completeness screening",
                method_version="input-gate-v1.0.0",
                spatial_resolution_m=None,
                resampling_method=None,
                uncertainty=UncertaintySpec(
                    metric=None,
                    value=None,
                    unit=None,
                    valid_pixel_fraction=None,
                    missing_days=None,
                    notes="Blocks silent defaults when mandatory crop parameters are absent.",
                ),
                assumptions=["Missing inputs remain explicit until operator entry."],
                missing_inputs=["season.sowing_date", "crop_preset.kc_curve"],
                advisory_boundary_note=(
                    "PROVISIONAL workflow prompt. Add verified field records to enable water balance calculations."
                ),
            ),
        ),
    ]

    north_block = DemoParcel(
        parcel_id="demo-north-block",
        name="North Block",
        code="VV-NB-01",
        area_ha=18.4,
        perimeter_m=1742.0,
        crop_name="Winter Wheat",
        growth_stage="Heading (Zadoks 55)",
        previous_crop="Soybean",
        crop_color_hex="#D9A441",
        status_tone="inspect",
        centroid=GeoPoint(lat=22.3048, lon=70.8024),
        geometry=DemoParcelGeometry(
            coordinates=[
                [
                    [70.8002, 22.3065],
                    [70.8048, 22.3068],
                    [70.8051, 22.3031],
                    [70.7999, 22.3029],
                    [70.8002, 22.3065],
                ]
            ],
            svg_preview_points=[
                SvgCoordinate(x=24, y=28),
                SvgCoordinate(x=184, y=20),
                SvgCoordinate(x=196, y=132),
                SvgCoordinate(x=16, y=140),
            ],
        ),
        satellite_passes=[
            _s2_ndvi_pass(mean=0.682, p10=0.584, p90=0.761),
            _s2_ndmi_pass(mean=0.241, p10=0.149, p90=0.338),
            _s2_cloudy_unavailable_pass(),
        ],
        weather_summary=_weather_summary("north-block"),
        water_balance=north_water_balance,
        soil_baseline=_soil_baseline("north-block", offset=0.0),
        soil_lab_assay=_soil_lab_assay(
            sample_code="VV-LAB-2026-014",
            sampled_on="2026-11-24",
            soc_g_kg=11.8,
            ph_h2o=7.2,
            available_p_mg_kg=24.6,
        ),
        soil_moisture_comparison=_comparison_series(
            parcel_code="north-block",
            modeled=[27.5, 26.2, 25.0, 23.8, 22.4, 24.9],
            measured=[28.1, 26.9, 25.4, 23.2, 21.8, 26.4],
        ),
        advisories=north_advisories,
        scouting_logs=[
            DemoScoutingLog(
                log_id="scout-nb-101",
                occurred_at=datetime(2026, 12, 15, 7, 45, 0, tzinfo=UTC),
                event_type="scouting",
                title="Checked eastern drip manifold pressure",
                notes="Observed slight pressure drop at riser #4; scheduled valve screen flush.",
                observer_role="Farm Manager (Demo Record)",
            ),
            DemoScoutingLog(
                log_id="scout-nb-102",
                occurred_at=datetime(2026, 12, 17, 16, 10, 0, tzinfo=UTC),
                event_type="irrigation",
                title="Applied 18 mm supplemental irrigation",
                notes="Post-flush manifold pressure stabilized at 1.8 bar across eastern zone.",
                observer_role="Field Operator (Demo Record)",
            ),
        ],
    )

    south_terrace = DemoParcel(
        parcel_id="demo-south-terrace",
        name="South Terrace",
        code="VV-ST-02",
        area_ha=12.1,
        perimeter_m=1418.0,
        crop_name="Soybean",
        growth_stage="Vegetative (V4)",
        previous_crop="Winter Wheat",
        crop_color_hex="#789E7A",
        status_tone="nominal",
        centroid=GeoPoint(lat=22.3012, lon=70.8065),
        geometry=DemoParcelGeometry(
            coordinates=[
                [
                    [70.8044, 22.3026],
                    [70.8087, 22.3024],
                    [70.8084, 22.2996],
                    [70.8042, 22.2998],
                    [70.8044, 22.3026],
                ]
            ],
            svg_preview_points=[
                SvgCoordinate(x=32, y=34),
                SvgCoordinate(x=188, y=42),
                SvgCoordinate(x=176, y=136),
                SvgCoordinate(x=24, y=126),
            ],
        ),
        satellite_passes=[
            _s2_ndvi_pass(mean=0.614, p10=0.522, p90=0.695),
            _s2_ndmi_pass(mean=0.312, p10=0.228, p90=0.389),
            _s2_cloudy_unavailable_pass(),
        ],
        weather_summary=_weather_summary("south-terrace"),
        water_balance=south_water_balance,
        soil_baseline=_soil_baseline("south-terrace", offset=0.6),
        soil_lab_assay=_soil_lab_assay(
            sample_code="VV-LAB-2026-019",
            sampled_on="2026-11-24",
            soc_g_kg=12.4,
            ph_h2o=7.1,
            available_p_mg_kg=28.2,
        ),
        soil_moisture_comparison=_comparison_series(
            parcel_code="south-terrace",
            modeled=[25.8, 25.0, 24.1, 23.5, 22.9, 24.2],
            measured=[26.2, 25.6, 24.7, 24.0, 23.6, 25.1],
        ),
        advisories=south_advisories,
        scouting_logs=[
            DemoScoutingLog(
                log_id="scout-st-201",
                occurred_at=datetime(2026, 12, 13, 9, 15, 0, tzinfo=UTC),
                event_type="observation",
                title="Uniform emergence across terrace contours",
                notes="Stand count averaged 32 plants/m2 with zero standing water in lower terrace.",
                observer_role="Cooperative Agronomist (Demo Record)",
            ),
        ],
    )

    return DemoWorkspaceResponse(
        workspace_id="demo-valley-view-001",
        farm_name="Valley View Demonstration Farm",
        region_label="Semi-Arid Loam Bench · 22.30° N, 70.80° E",
        is_read_only=True,
        seed_notice=(
            "Seeded read-only demonstration dataset. All satellite, weather, soil baseline, "
            "and lab records include full provenance without external API calls or database writes."
        ),
        generated_at=_SEED_RETRIEVED_AT,
        request_id=request_id,
        parcels=[north_block, south_terrace],
    )
