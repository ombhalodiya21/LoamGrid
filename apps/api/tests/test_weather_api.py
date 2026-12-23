# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.weather import (
    WaterBalance,
    WaterBalanceStatus,
    WeatherDataKind,
    WeatherGranularity,
    WeatherRecord,
)
from loamgrid_core.security import create_access_token, hash_password

SAMPLE_POLYGON = {
    "type": "Polygon",
    "coordinates": [
        [
            [70.80, 22.30],
            [70.81, 22.30],
            [70.81, 22.31],
            [70.80, 22.31],
            [70.80, 22.30],
        ]
    ],
}


def _create_user(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    email: str,
    display_name: str,
) -> tuple[uuid.UUID, str]:
    now = datetime.now(UTC)
    with session_factory() as db:
        user = User(
            email=email.lower(),
            password_hash=hash_password("WeatherApi2026!"),
            display_name=display_name,
            is_active=True,
            email_verified_at=now,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token, _ = create_access_token(user_id=user.id, email=user.email, settings=settings, now=now)
        return user.id, token


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _assert_provenance_envelope(prov: dict[str, object]) -> None:
    required_keys = {
        "data_kind",
        "epistemic_badge",
        "source_name",
        "source_identifier",
        "source_citation",
        "retrieved_at",
        "observed_at",
        "method_name",
        "method_version",
        "uncertainty",
        "assumptions",
        "missing_inputs",
        "advisory_boundary_note",
    }
    assert required_keys.issubset(prov.keys())


def test_weather_endpoints_unconfigured_unavailable_and_bola_denied(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, owner_token = _create_user(
        session_factory, settings, email="weather-owner@example.org", display_name="Owner"
    )
    _, outsider_token = _create_user(
        session_factory, settings, email="weather-outsider@example.org", display_name="Outsider"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(owner_token),
        json={"name": "Rajkot Weather Bench", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]

    parcel_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(owner_token),
        json={"name": "Unconfigured Block", "boundary": SAMPLE_POLYGON},
    ).json()["id"]

    # 1. Empty / unconfigured parcel returns UNAVAILABLE or INSUFFICIENT_INPUTS cleanly with ProvenanceEnvelope
    w_resp = client.get(f"/api/v1/parcels/{parcel_id}/weather", headers=_headers(owner_token))
    assert w_resp.status_code == 200
    w_body = w_resp.json()
    _assert_provenance_envelope(w_body["provenance"])
    assert w_body["provenance"]["epistemic_badge"] == "UNAVAILABLE"

    s_resp = client.get(f"/api/v1/parcels/{parcel_id}/spray-windows", headers=_headers(owner_token))
    assert s_resp.status_code == 200
    s_body = s_resp.json()
    _assert_provenance_envelope(s_body["provenance"])
    assert s_body["data"]["status"] == "unavailable"
    assert s_body["provenance"]["epistemic_badge"] == "UNAVAILABLE"

    wb_resp = client.get(f"/api/v1/parcels/{parcel_id}/water-balance", headers=_headers(owner_token))
    assert wb_resp.status_code == 200
    wb_body = wb_resp.json()
    _assert_provenance_envelope(wb_body["provenance"])
    assert wb_body["data"]["status"] == "insufficient_inputs"
    assert wb_body["provenance"]["epistemic_badge"] == "INSUFFICIENT_INPUTS"
    assert "season.sowing_date" in wb_body["data"]["missing_inputs"]

    gdd_resp = client.get(f"/api/v1/parcels/{parcel_id}/gdd", headers=_headers(owner_token))
    assert gdd_resp.status_code == 200
    gdd_body = gdd_resp.json()
    _assert_provenance_envelope(gdd_body["provenance"])
    assert gdd_body["data"]["status"] == "insufficient_inputs"
    assert gdd_body["provenance"]["epistemic_badge"] == "INSUFFICIENT_INPUTS"

    d_resp = client.get(
        f"/api/v1/parcels/{parcel_id}/disease-screening", headers=_headers(owner_token)
    )
    assert d_resp.status_code == 200
    d_body = d_resp.json()
    _assert_provenance_envelope(d_body["provenance"])
    assert d_body["provenance"]["epistemic_badge"] == "PROVISIONAL"
    assert d_body["data"]["risk_level"] == "insufficient_inputs"

    # 2. BOLA 403 enforcement across all 5 endpoints for non-member
    for suffix in ("weather", "spray-windows", "water-balance", "gdd", "disease-screening"):
        denied = client.get(
            f"/api/v1/parcels/{parcel_id}/{suffix}",
            headers=_headers(outsider_token),
        )
        assert denied.status_code == 403, f"Expected 403 on {suffix}, got {denied.status_code}"


def test_weather_endpoints_with_seeded_records_and_methodology_versions(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context
    _, owner_token = _create_user(
        session_factory, settings, email="weather-ready@example.org", display_name="Agronomist"
    )

    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(owner_token),
        json={"name": "Gujarat Wheat Farm", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]

    presets = client.get("/api/v1/crop-presets", headers=_headers(owner_token)).json()["items"]
    wheat_id = next(p["id"] for p in presets if p["slug"] == "winter_wheat")

    now_utc = datetime.now(UTC)
    today = now_utc.date()
    sowing_date = today - timedelta(days=10)

    parcel_resp = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(owner_token),
        json={
            "name": "Wheat Block 1",
            "boundary": SAMPLE_POLYGON,
            "initial_season": {
                "crop_name": "Winter Wheat",
                "crop_preset_id": wheat_id,
                "sowing_date": sowing_date.isoformat(),
                "season_year": today.year,
            },
        },
    )
    assert parcel_resp.status_code == 201
    parcel_id = parcel_resp.json()["id"]
    season_id = parcel_resp.json()["active_season"]["id"]

    # Seed daily reanalysis + forecast, 24h hourly forecast, and computed water_balances
    with session_factory() as db:
        p_uuid = uuid.UUID(parcel_id)
        f_uuid = uuid.UUID(farm_id)
        s_uuid = uuid.UUID(season_id)

        for offset in range(-5, 3):
            d = today + timedelta(days=offset)
            kind = WeatherDataKind.REANALYSIS if offset < 0 else WeatherDataKind.FORECAST
            db.add(
                WeatherRecord(
                    parcel_id=p_uuid,
                    farm_id=f_uuid,
                    provider="open_meteo",
                    data_kind=kind,
                    granularity=WeatherGranularity.DAILY,
                    observed_at=datetime(d.year, d.month, d.day, 0, 0, tzinfo=UTC),
                    local_date=d,
                    timezone_name="Asia/Kolkata",
                    elevation_m=138.0,
                    temp_c=19.0,
                    tmin_c=12.0,
                    tmax_c=26.0,
                    rh_pct=55.0,
                    rh_min_pct=35.0,
                    rh_max_pct=75.0,
                    precip_mm=2.0 if offset == 0 else 0.0,
                    precip_prob_pct=15.0,
                    wind_10m_ms=2.4,
                    wind_gust_10m_ms=4.0,
                    wind_2m_ms=1.8,
                    solar_rad_mj_m2=16.5,
                    source_identifier="open-meteo-test",
                    retrieved_at=now_utc,
                    is_stale_cache=False,
                )
            )
            db.add(
                WaterBalance(
                    parcel_id=p_uuid,
                    farm_id=f_uuid,
                    season_id=s_uuid,
                    balance_date=d,
                    weather_data_kind=kind,
                    weather_provider="open_meteo",
                    et0_mm=3.5,
                    kc=0.4,
                    etc_mm=1.4,
                    crop_stage="initial",
                    precip_mm=2.0 if offset == 0 else 0.0,
                    effective_precip_mm=1.6 if offset == 0 else 0.0,
                    irrigation_mm=0.0,
                    daily_balance_mm=0.2 if offset == 0 else -1.4,
                    cumulative_deficit_mm=max(0.0, float(offset + 5)),
                    gdd_daily=15.0,
                    gdd_cumulative=15.0 * float(offset + 6),
                    status=WaterBalanceStatus.COMPUTED,
                    missing_inputs=[],
                    method_version="fao56-water-balance-v1.0",
                    assumptions_json=["Uncalibrated default root-zone TAW = 100 mm."],
                    computed_at=now_utc,
                )
            )

        for h in range(1, 25):
            ts = now_utc + timedelta(hours=h)
            db.add(
                WeatherRecord(
                    parcel_id=p_uuid,
                    farm_id=f_uuid,
                    provider="open_meteo",
                    data_kind=WeatherDataKind.FORECAST,
                    granularity=WeatherGranularity.HOURLY,
                    observed_at=ts,
                    local_date=ts.date(),
                    timezone_name="Asia/Kolkata",
                    elevation_m=138.0,
                    temp_c=22.0,
                    rh_pct=88.0 if h <= 8 else 58.0,
                    precip_mm=0.0,
                    precip_prob_pct=5.0,
                    wind_10m_ms=2.5,
                    wind_gust_10m_ms=4.0,
                    wind_2m_ms=1.87,
                    solar_rad_mj_m2=1.2,
                    source_identifier="open-meteo-test",
                    retrieved_at=now_utc,
                    is_stale_cache=False,
                )
            )
        db.commit()

    w_res = client.get(f"/api/v1/parcels/{parcel_id}/weather", headers=_headers(owner_token))
    assert w_res.status_code == 200
    w_data = w_res.json()
    _assert_provenance_envelope(w_data["provenance"])
    assert len(w_data["data"]["reanalysis_days"]) == 5
    assert len(w_data["data"]["forecast_days"]) == 3
    assert "Open-Meteo" in w_data["provenance"]["source_citation"]

    sw_res = client.get(f"/api/v1/parcels/{parcel_id}/spray-windows", headers=_headers(owner_token))
    assert sw_res.status_code == 200
    sw_data = sw_res.json()
    _assert_provenance_envelope(sw_data["provenance"])
    assert sw_data["data"]["status"] == "ready"
    assert len(sw_data["data"]["hours"]) == 24
    assert sw_data["provenance"]["method_version"] == "spray-delta-t-v1.0"

    wb_res = client.get(f"/api/v1/parcels/{parcel_id}/water-balance", headers=_headers(owner_token))
    assert wb_res.status_code == 200
    wb_data = wb_res.json()
    _assert_provenance_envelope(wb_data["provenance"])
    assert wb_data["data"]["status"] == "computed"
    assert wb_data["provenance"]["epistemic_badge"] == "ESTIMATED"
    assert len(wb_data["data"]["days"]) == 8

    gdd_res = client.get(f"/api/v1/parcels/{parcel_id}/gdd", headers=_headers(owner_token))
    assert gdd_res.status_code == 200
    gdd_data = gdd_res.json()
    _assert_provenance_envelope(gdd_data["provenance"])
    assert gdd_data["data"]["status"] == "computed"
    assert gdd_data["data"]["total_gdd"] > 0

    ds_res = client.get(
        f"/api/v1/parcels/{parcel_id}/disease-screening", headers=_headers(owner_token)
    )
    assert ds_res.status_code == 200
    ds_data = ds_res.json()
    _assert_provenance_envelope(ds_data["provenance"])
    assert ds_data["provenance"]["epistemic_badge"] == "PROVISIONAL"
    assert ds_data["data"]["risk_level"] == "moderate"
    assert ds_data["data"]["matched_hours"] == 8

    meth_res = client.get("/api/v1/methodology")
    assert meth_res.status_code == 200
    versions = {f["id"]: f["method_version"] for f in meth_res.json()["formulas"]}
    assert versions["fao56_pm"] == "fao56-pm-v1.0"
    assert versions["fao56_water_balance"] == "fao56-water-balance-v1.0"
    assert versions["gdd"] == "gdd-capped-v1.0"
    assert versions["spray_windows"] == "spray-delta-t-v1.0"
    assert versions["disease_screening"] == "disease-screen-v1.0"


def test_weather_endpoint_canonical_precedence_and_include_all_sources(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    """Overlapping reanalysis + forecast + nasa_power rows produce 1 row/date unless include_all_sources=true."""
    client, session_factory, _email, settings = test_context
    _, owner_token = _create_user(
        session_factory, settings, email="weather-dedupe@example.org", display_name="DedupeTester"
    )
    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(owner_token),
        json={"name": "Dedupe Farm", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]
    parcel_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(owner_token),
        json={"name": "Dedupe Block", "boundary": SAMPLE_POLYGON},
    ).json()["id"]

    now_utc = datetime.now(UTC)
    target_d = now_utc.date() - timedelta(days=1)
    obs_ts = datetime(target_d.year, target_d.month, target_d.day, 0, 0, tzinfo=UTC)

    with session_factory() as db:
        p_uuid = uuid.UUID(parcel_id)
        f_uuid = uuid.UUID(farm_id)
        # Seed 3 overlapping records on the exact same local_date:
        # forecast (open_meteo), reanalysis (nasa_power), reanalysis (open_meteo)
        for provider, kind, precip in (
            ("open_meteo", WeatherDataKind.FORECAST, 5.0),
            ("nasa_power", WeatherDataKind.REANALYSIS, 4.0),
            ("open_meteo", WeatherDataKind.REANALYSIS, 3.0),
        ):
            db.add(
                WeatherRecord(
                    parcel_id=p_uuid,
                    farm_id=f_uuid,
                    provider=provider,
                    data_kind=kind,
                    granularity=WeatherGranularity.DAILY,
                    observed_at=obs_ts,
                    local_date=target_d,
                    timezone_name="Asia/Kolkata",
                    elevation_m=138.0,
                    temp_c=20.0,
                    tmin_c=14.0,
                    tmax_c=26.0,
                    rh_pct=55.0,
                    precip_mm=precip,
                    wind_2m_ms=2.0,
                    solar_rad_mj_m2=16.5,
                    source_identifier=f"test-{provider}-{kind.value}",
                    retrieved_at=now_utc,
                    is_stale_cache=False,
                )
            )
        db.commit()

    # Default merged response returns strictly 1 row for target_d (reanalysis open_meteo)
    merged = client.get(f"/api/v1/parcels/{parcel_id}/weather", headers=_headers(owner_token))
    assert merged.status_code == 200
    m_data = merged.json()["data"]
    assert len(m_data["reanalysis_days"]) == 1
    assert len(m_data["forecast_days"]) == 0
    assert m_data["reanalysis_days"][0]["provider"] == "open_meteo"
    assert m_data["reanalysis_days"][0]["precip_mm"] == 3.0

    # Raw researcher mode include_all_sources=true returns all 3 overlapping records
    raw = client.get(
        f"/api/v1/parcels/{parcel_id}/weather?include_all_sources=true",
        headers=_headers(owner_token),
    )
    assert raw.status_code == 200
    r_data = raw.json()["data"]
    assert len(r_data["reanalysis_days"]) == 2
    assert len(r_data["forecast_days"]) == 1


def test_season_save_instant_water_balance_recompute_and_future_pre_sowing(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    """Safeguard 1: PATCH/POST season with sowing_date + crop_preset immediately recomputes WB."""
    client, session_factory, _email, settings = test_context
    _, owner_token = _create_user(
        session_factory, settings, email="weather-recompute@example.org", display_name="RecomputeUser"
    )
    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(owner_token),
        json={"name": "Recompute Farm", "country_code": "IN", "timezone": "UTC"},
    ).json()["id"]
    presets = client.get("/api/v1/crop-presets", headers=_headers(owner_token)).json()["items"]
    wheat_id = next(p["id"] for p in presets if p["slug"] == "winter_wheat")

    now_utc = datetime.now(UTC)
    today = now_utc.date()
    sowing_date = today - timedelta(days=5)

    parcel_id = client.post(
        f"/api/v1/farms/{farm_id}/parcels",
        headers=_headers(owner_token),
        json={
            "name": "Instant Recompute Block",
            "boundary": SAMPLE_POLYGON,
            "initial_season": {
                "crop_name": "Wheat (Pending Date)",
                "season_year": today.year,
            },
        },
    ).json()["id"]

    # Fetch the created initial season ID
    seasons = client.get(
        f"/api/v1/parcels/{parcel_id}/seasons", headers=_headers(owner_token)
    ).json()["items"]
    season_id = seasons[0]["id"]

    # Seed synced weather_records (6 days: sowing_date .. today)
    with session_factory() as db:
        p_uuid = uuid.UUID(parcel_id)
        f_uuid = uuid.UUID(farm_id)
        for offset in range(-5, 1):
            d = today + timedelta(days=offset)
            db.add(
                WeatherRecord(
                    parcel_id=p_uuid,
                    farm_id=f_uuid,
                    provider="open_meteo",
                    data_kind=WeatherDataKind.REANALYSIS if offset < 0 else WeatherDataKind.FORECAST,
                    granularity=WeatherGranularity.DAILY,
                    observed_at=datetime(d.year, d.month, d.day, 0, 0, tzinfo=UTC),
                    local_date=d,
                    timezone_name="UTC",
                    elevation_m=138.0,
                    temp_c=19.0,
                    tmin_c=12.0,
                    tmax_c=26.0,
                    rh_pct=55.0,
                    rh_min_pct=35.0,
                    rh_max_pct=75.0,
                    precip_mm=0.0,
                    wind_2m_ms=2.0,
                    solar_rad_mj_m2=17.0,
                    source_identifier="open-meteo-recompute",
                    retrieved_at=now_utc,
                    is_stale_cache=False,
                )
            )
        db.commit()

    # 1. Before sowing_date is added -> INSUFFICIENT_INPUTS
    wb_before = client.get(
        f"/api/v1/parcels/{parcel_id}/water-balance", headers=_headers(owner_token)
    )
    assert wb_before.status_code == 200
    assert wb_before.json()["data"]["status"] == "insufficient_inputs"
    assert wb_before.json()["provenance"]["epistemic_badge"] == "INSUFFICIENT_INPUTS"

    # 2. PATCH /seasons/{id} adding sowing_date + crop_preset_id -> instant recompute!
    patch_resp = client.patch(
        f"/api/v1/seasons/{season_id}",
        headers=_headers(owner_token),
        json={
            "crop_preset_id": wheat_id,
            "sowing_date": sowing_date.isoformat(),
        },
    )
    assert patch_resp.status_code == 200

    wb_after = client.get(
        f"/api/v1/parcels/{parcel_id}/water-balance", headers=_headers(owner_token)
    )
    assert wb_after.status_code == 200
    wb_body = wb_after.json()
    assert wb_body["data"]["status"] == "computed"
    assert wb_body["provenance"]["epistemic_badge"] == "ESTIMATED"
    assert len(wb_body["data"]["days"]) == 6
    assert wb_body["data"]["total_et0_mm"] > 0

    gdd_after = client.get(f"/api/v1/parcels/{parcel_id}/gdd", headers=_headers(owner_token))
    assert gdd_after.status_code == 200
    assert gdd_after.json()["data"]["status"] == "computed"
    assert gdd_after.json()["data"]["missing_days"] == 0

    # 3. Update sowing_date into the future -> calm pre_sowing state without crash or negative counts
    future_sowing = today + timedelta(days=20)
    patch_future = client.patch(
        f"/api/v1/seasons/{season_id}",
        headers=_headers(owner_token),
        json={"sowing_date": future_sowing.isoformat()},
    )
    assert patch_future.status_code == 200

    wb_pre = client.get(
        f"/api/v1/parcels/{parcel_id}/water-balance", headers=_headers(owner_token)
    )
    assert wb_pre.status_code == 200
    assert wb_pre.json()["data"]["status"] == "pre_sowing"
    assert wb_pre.json()["data"]["current_crop_stage"] == "pre_sowing"

    gdd_pre = client.get(f"/api/v1/parcels/{parcel_id}/gdd", headers=_headers(owner_token))
    assert gdd_pre.status_code == 200
    assert gdd_pre.json()["data"]["status"] == "pre_sowing"
    assert gdd_pre.json()["data"]["observed_days"] == 0
    assert gdd_pre.json()["data"]["missing_days"] == 0
