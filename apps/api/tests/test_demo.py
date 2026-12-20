# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.config import Settings
from loamgrid_core.provenance import DataKind, EpistemicBadge, ProvenanceEnvelope


def test_demo_workspace_public_provenance_and_epistemic_separation(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, _sf, _ea, _settings = test_context

    resp = client.get("/api/v1/demo/workspace")
    assert resp.status_code == 200
    body = resp.json()

    assert body["is_read_only"] is True
    assert body["farm_name"] == "Valley View Demonstration Farm"
    assert len(body["parcels"]) == 2

    north = body["parcels"][0]
    south = body["parcels"][1]
    assert north["name"] == "North Block"
    assert south["name"] == "South Terrace"

    # Validate every ProvenanceEnvelope explicitly against canonical schema
    envelopes: list[dict[str, object]] = []
    for parcel in body["parcels"]:
        for sat in parcel["satellite_passes"]:
            envelopes.append(sat["provenance"])
        envelopes.append(parcel["weather_summary"]["provenance"])
        envelopes.append(parcel["water_balance"]["provenance"])
        envelopes.append(parcel["soil_baseline"]["provenance"])
        envelopes.append(parcel["soil_lab_assay"]["provenance"])
        envelopes.append(parcel["soil_moisture_comparison"]["modeled_provenance"]["provenance"])
        envelopes.append(parcel["soil_moisture_comparison"]["measured_provenance"]["provenance"])
        for adv in parcel["advisories"]:
            envelopes.append(adv["provenance"])

    parsed = [ProvenanceEnvelope.model_validate(env) for env in envelopes]
    badges = {p.epistemic_badge for p in parsed}

    # Confirms UNAVAILABLE (cloud-masked), INSUFFICIENT_INPUTS, ESTIMATED, MEASURED, and PROVISIONAL exist
    assert EpistemicBadge.ESTIMATED in badges
    assert EpistemicBadge.MEASURED in badges
    assert EpistemicBadge.PROVISIONAL in badges
    assert EpistemicBadge.UNAVAILABLE in badges
    assert EpistemicBadge.INSUFFICIENT_INPUTS in badges

    # Confirms NDMI 20 m native SWIR disclosure & UNAVAILABLE null metrics
    north_ndmi = next(p for p in north["satellite_passes"] if p["data"]["index_code"] == "NDMI")
    assert north_ndmi["provenance"]["spatial_resolution_m"] == 20.0
    assert north_ndmi["provenance"]["resampling_method"] == "bilinear"

    north_cloudy = next(p for p in north["satellite_passes"] if p["data"]["status"] == "unavailable")
    assert north_cloudy["data"]["mean"] is None
    assert north_cloudy["provenance"]["epistemic_badge"] == "UNAVAILABLE"

    # Confirms South Terrace INSUFFICIENT_INPUTS lists missing_inputs without silent zeros
    assert south["water_balance"]["data"]["status"] == "insufficient_inputs"
    assert south["water_balance"]["data"]["latest_etc_mm"] is None
    assert south["water_balance"]["data"]["latest_depletion_mm"] is None
    assert set(south["water_balance"]["provenance"]["missing_inputs"]) == {
        "season.sowing_date",
        "crop_preset.kc_curve",
    }

    # Confirms SoilGrids (global_model, 6 depths, 250 m) is strictly separated from lab_measured
    assert north["soil_baseline"]["provenance"]["data_kind"] == DataKind.GLOBAL_MODEL.value
    assert north["soil_baseline"]["provenance"]["spatial_resolution_m"] == 250.0
    assert len(north["soil_baseline"]["data"]["horizons"]) == 6
    assert north["soil_lab_assay"]["provenance"]["data_kind"] == DataKind.LAB_MEASURED.value

    # Confirms 6-point Modeled vs Measured comparison dataset exists
    assert len(north["soil_moisture_comparison"]["dates"]) == 6
    assert len(north["soil_moisture_comparison"]["modeled_vwc_pct"]) == 6
    assert len(north["soil_moisture_comparison"]["measured_vwc_pct"]) == 6

    # Confirms advisory links directly to NDMI drop and scene ID
    assert north["advisories"][0]["data"]["title"] == "Inspect irrigation line on North Block"
    assert north["advisories"][0]["data"]["linked_scene_id"] is not None
