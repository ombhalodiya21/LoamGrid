# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from geoalchemy2 import WKTElement
from sqlalchemy import event
from sqlalchemy.orm import Session, sessionmaker

from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import FarmMembership, FarmRole, MembershipStatus
from loamgrid_core.models.operations import CostCategory, CostEntry, HarvestRecord
from loamgrid_core.models.parcels import CropPreset, Season, SeasonStatus
from loamgrid_core.models.satellite import (
    IndexSummary,
    SatelliteScene,
    SatelliteSceneStatus,
    SpectralIndexCode,
)
from loamgrid_core.models.soil import (
    SoilAnalyteCode,
    SoilDepthInterval,
    SoilEstimate,
    SoilEstimateStatus,
    SoilLabResult,
    SoilPropertyCode,
    SoilSample,
)
from loamgrid_core.models.telemetry import (
    Device,
    DeviceStatus,
    DeviceType,
    SensorDataKind,
    SensorMetricCode,
    SensorReading,
)
from loamgrid_core.models.weather import (
    WaterBalance,
    WaterBalanceStatus,
    WeatherDataKind,
)
from loamgrid_core.security import create_access_token, hash_password

POLYGON_1 = {
    "type": "Polygon",
    "coordinates": [
        [
            [70.800, 22.300],
            [70.810, 22.300],
            [70.810, 22.310],
            [70.800, 22.310],
            [70.800, 22.300],
        ]
    ],
}

POLYGON_2 = {
    "type": "Polygon",
    "coordinates": [
        [
            [70.820, 22.300],
            [70.830, 22.300],
            [70.830, 22.310],
            [70.820, 22.310],
            [70.820, 22.300],
        ]
    ],
}

POLYGON_FOREIGN = {
    "type": "Polygon",
    "coordinates": [
        [
            [71.800, 23.300],
            [71.810, 23.300],
            [71.810, 23.310],
            [71.800, 23.310],
            [71.800, 23.300],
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
            password_hash=hash_password("CompareApi2026!"),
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


def test_multi_parcel_comparison_epistemic_separation_currencies_bola_and_experiments(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context

    _admin_id, admin_token = _create_user(
        session_factory, settings, email="cmp-admin@example.org", display_name="Admin"
    )
    researcher_id, researcher_token = _create_user(
        session_factory, settings, email="cmp-res@example.org", display_name="Researcher"
    )
    _outsider_id, outsider_token = _create_user(
        session_factory, settings, email="cmp-out@example.org", display_name="Outsider"
    )

    farm_a_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Comparison Farm A", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]

    farm_b_id = client.post(
        "/api/v1/farms",
        headers=_headers(outsider_token),
        json={"name": "Foreign Farm B", "country_code": "US", "timezone": "UTC"},
    ).json()["id"]

    with session_factory() as db:
        db.add(
            FarmMembership(
                farm_id=uuid.UUID(farm_a_id),
                user_id=researcher_id,
                role=FarmRole.RESEARCHER,
                status=MembershipStatus.ACTIVE,
            )
        )
        db.commit()

    p1_id = client.post(
        f"/api/v1/farms/{farm_a_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "Plot One", "boundary": POLYGON_1},
    ).json()["id"]

    p2_id = client.post(
        f"/api/v1/farms/{farm_a_id}/parcels",
        headers=_headers(admin_token),
        json={"name": "Plot Two", "boundary": POLYGON_2},
    ).json()["id"]

    foreign_p_id = client.post(
        f"/api/v1/farms/{farm_b_id}/parcels",
        headers=_headers(outsider_token),
        json={"name": "Foreign Plot", "boundary": POLYGON_FOREIGN},
    ).json()["id"]

    now = datetime(2026, 12, 20, 6, 0, tzinfo=UTC)
    with session_factory() as db:
        preset = CropPreset(
            slug="cmp_wheat",
            name="Winter Wheat",
            color_key="wheat",
            base_temp_c=4.0,
            upper_temp_c=30.0,
            kc_ini=0.40,
            kc_mid=1.15,
            kc_end=0.25,
            stage_days_json={"ini": 20, "dev": 30, "mid": 40, "late": 30},
            source_citation="FAO-56 Table 12",
            version="fao56-t12-v1.0.0",
            region="global",
        )
        db.add(preset)
        db.flush()

        # Plot One has season + water balance + ready + cloudy S2 + SoilGrids + Lab + USD & INR costs + virtual sensor
        s1 = Season(
            parcel_id=uuid.UUID(p1_id),
            farm_id=uuid.UUID(farm_a_id),
            season_year=2026,
            crop_name="Winter Wheat",
            crop_preset_id=preset.id,
            sowing_date=date(2026, 11, 15),
            status=SeasonStatus.ACTIVE,
        )
        db.add(s1)
        db.flush()

        db.add(
            WaterBalance(
                parcel_id=uuid.UUID(p1_id),
                farm_id=uuid.UUID(farm_a_id),
                season_id=s1.id,
                balance_date=date(2026, 12, 18),
                weather_data_kind=WeatherDataKind.REANALYSIS,
                weather_provider="open_meteo",
                et0_mm=4.0,
                kc=1.15,
                etc_mm=4.6,
                crop_stage="mid_season",
                precip_mm=0.0,
                effective_precip_mm=0.0,
                irrigation_mm=0.0,
                daily_balance_mm=-4.6,
                cumulative_deficit_mm=22.5,
                gdd_daily=14.0,
                gdd_cumulative=340.0,
                status=WaterBalanceStatus.COMPUTED,
                missing_inputs=[],
                method_version="fao56-water-balance-v1.0",
                assumptions_json=[],
                computed_at=now,
            )
        )

        sc_ready = SatelliteScene(
            parcel_id=uuid.UUID(p1_id),
            farm_id=uuid.UUID(farm_a_id),
            stac_item_id="S2_P1_READY",
            acquired_at=now - timedelta(days=2),
            valid_pixel_fraction=0.92,
            cloud_shadow_fraction=0.08,
            nodata_fraction=0.0,
            status=SatelliteSceneStatus.READY,
            retrieved_at=now,
        )
        sc_cloudy = SatelliteScene(
            parcel_id=uuid.UUID(p1_id),
            farm_id=uuid.UUID(farm_a_id),
            stac_item_id="S2_P1_CLOUDY",
            acquired_at=now - timedelta(days=1),
            valid_pixel_fraction=0.10,
            cloud_shadow_fraction=0.90,
            nodata_fraction=0.0,
            status=SatelliteSceneStatus.UNAVAILABLE_CLOUDY,
            unavailable_reason="Cloud cover",
            retrieved_at=now,
        )
        db.add_all([sc_ready, sc_cloudy])
        db.flush()
        db.add(
            IndexSummary(
                scene_id=sc_ready.id,
                parcel_id=uuid.UUID(p1_id),
                farm_id=uuid.UUID(farm_a_id),
                index_code=SpectralIndexCode.NDMI,
                native_resolution_m=20,
                resampling_method="bilinear",
                method_version="ndmi-scl-v1.0.0",
                valid_pixel_count=200,
                valid_pixel_fraction=0.92,
                mean_value=0.312,
                median_value=0.315,
                std_value=0.03,
                min_value=0.20,
                max_value=0.40,
                p10_value=0.25,
                p25_value=0.28,
                p75_value=0.34,
                p90_value=0.37,
            )
        )

        # SoilGrids (ESTIMATED) vs Lab (MEASURED) strictly distinct values
        db.add(
            SoilEstimate(
                parcel_id=uuid.UUID(p1_id),
                farm_id=uuid.UUID(farm_a_id),
                spatial_cell_key="c1",
                query_lon=70.805,
                query_lat=22.305,
                property_code=SoilPropertyCode.PHH2O,
                depth_label=SoilDepthInterval.D0_5,
                depth_top_cm=0,
                depth_bottom_cm=5,
                mean_value=7.9,
                q05_value=7.1,
                q50_value=7.9,
                q95_value=8.5,
                uncertainty_value=1.4,
                unit="pH",
                mapped_unit="pH*10",
                conversion_factor=10.0,
                status=SoilEstimateStatus.AVAILABLE,
                source_identifier="sg_ph",
                retrieved_at=now,
            )
        )
        smp = SoilSample(
            parcel_id=uuid.UUID(p1_id),
            farm_id=uuid.UUID(farm_a_id),
            sample_code="CMP-LAB-1",
            location=WKTElement("POINT(70.805 22.305)", srid=4326),
            sampled_at=date(2026, 12, 10),
            depth_top_cm=0,
            depth_bottom_cm=15,
            within_parcel_boundary=True,
        )
        db.add(smp)
        db.flush()
        db.add(
            SoilLabResult(
                sample_id=smp.id,
                analyte_code=SoilAnalyteCode.PH,
                measured_value=6.8,
                unit="pH",
            )
        )

        # Multi-currency costs & harvest on Plot One (USD + INR must NEVER be summed)
        db.add_all(
            [
                CostEntry(
                    farm_id=uuid.UUID(farm_a_id),
                    parcel_id=uuid.UUID(p1_id),
                    category=CostCategory.SEED,
                    description="Seed USD",
                    incurred_on=date(2026, 11, 15),
                    amount=Decimal("100.00"),
                    currency_code="USD",
                ),
                CostEntry(
                    farm_id=uuid.UUID(farm_a_id),
                    parcel_id=uuid.UUID(p1_id),
                    category=CostCategory.LABOR,
                    description="Labor INR",
                    incurred_on=date(2026, 11, 20),
                    amount=Decimal("5000.00"),
                    currency_code="INR",
                ),
                HarvestRecord(
                    farm_id=uuid.UUID(farm_a_id),
                    parcel_id=uuid.UUID(p1_id),
                    harvested_at=date(2026, 12, 19),
                    crop_name="Winter Wheat",
                    harvested_area_ha=Decimal("10.0000"),
                    gross_quantity_kg=Decimal("42000.00"),
                    yield_t_ha=Decimal("4.2000"),
                    sale_price_per_kg=Decimal("0.3000"),
                    gross_revenue=Decimal("12600.00"),
                    currency_code="USD",
                ),
            ]
        )

        sim_dev = Device(
            farm_id=uuid.UUID(farm_a_id),
            parcel_id=uuid.UUID(p1_id),
            device_code="VSIM-CMP",
            name="Virtual Node",
            device_type=DeviceType.VIRTUAL_NODE,
            location=WKTElement("POINT(70.805 22.305)", srid=4326),
            is_virtual=True,
            status=DeviceStatus.ACTIVE,
        )
        db.add(sim_dev)
        db.flush()
        db.add(
            SensorReading(
                device_id=sim_dev.id,
                farm_id=uuid.UUID(farm_a_id),
                parcel_id=uuid.UUID(p1_id),
                data_kind=SensorDataKind.SIMULATED,
                metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
                value=19.4,
                unit="%",
                observed_at=now,
                ingested_at=now,
                source_tag="virtual_simulator",
                scenario_name="drought",
            )
        )
        db.commit()

    # 1. Validation: < 2 or > 6 parcels rejected with 422
    too_few = client.post(
        f"/api/v1/farms/{farm_a_id}/research/compare",
        headers=_headers(researcher_token),
        json={"parcel_ids": [p1_id], "index_code": "ndmi"},
    )
    assert too_few.status_code == 422

    too_many = client.post(
        f"/api/v1/farms/{farm_a_id}/research/compare",
        headers=_headers(researcher_token),
        json={"parcel_ids": [str(uuid.uuid4()) for _ in range(7)], "index_code": "ndmi"},
    )
    assert too_many.status_code == 422

    # 2. BOLA: Foreign parcel_id from Farm B rejected with 403
    foreign_resp = client.post(
        f"/api/v1/farms/{farm_a_id}/research/compare",
        headers=_headers(researcher_token),
        json={"parcel_ids": [p1_id, foreign_p_id], "index_code": "ndmi"},
    )
    assert foreign_resp.status_code == 403

    # 3. Researcher succeeds comparing Plot One + Plot Two with NDMI (20m native)
    cmp_resp = client.post(
        f"/api/v1/farms/{farm_a_id}/research/compare",
        headers=_headers(researcher_token),
        json={
            "parcel_ids": [p1_id, p2_id],
            "index_code": "ndmi",
            "include_simulated_telemetry": False,
        },
    )
    assert cmp_resp.status_code == 200, cmp_resp.text
    cmp_body = cmp_resp.json()
    assert cmp_body["provenance"]["method_version"] == "research-compare-v1.0"
    assert cmp_body["data"]["native_resolution_m"] == 20

    s_p1, s_p2 = cmp_body["data"]["parcels"]
    assert s_p1["native_resolution_m"] == 20
    assert s_p1["ready_scene_count"] == 1
    assert s_p1["cloudy_scene_count"] == 1
    assert s_p1["satellite_series"][0]["mean_value"] == 0.312
    assert s_p1["satellite_series"][1]["mean_value"] is None  # cloudy scene stays null
    assert s_p1["soilgrids_topsoil_ph"] == 7.9
    assert s_p1["lab_mean_ph"] == 6.8  # NEVER blended with SoilGrids
    assert s_p1["latest_simulated_moisture_pct"] is None  # excluded by default

    # Multi-currency isolation: USD and INR stay separate entries
    currencies = {e["currency_code"]: e for e in s_p1["economics_by_currency"]}
    assert set(currencies.keys()) == {"USD", "INR"}
    assert Decimal(str(currencies["USD"]["total_cost"])) == Decimal("100.00")
    assert Decimal(str(currencies["USD"]["gross_revenue"])) == Decimal("12600.00")
    assert Decimal(str(currencies["INR"]["total_cost"])) == Decimal("5000.00")
    assert currencies["INR"]["gross_revenue"] is None

    # Plot Two without season returns honest insufficient_inputs
    assert s_p2["water_balance_status"] == "insufficient_inputs"

    # Opt-in include_simulated_telemetry=True exposes SYNTHETIC reading
    sim_cmp = client.post(
        f"/api/v1/farms/{farm_a_id}/research/compare",
        headers=_headers(researcher_token),
        json={
            "parcel_ids": [p1_id, p2_id],
            "index_code": "ndmi",
            "include_simulated_telemetry": True,
        },
    )
    assert sim_cmp.status_code == 200
    assert sim_cmp.json()["data"]["parcels"][0]["latest_simulated_moisture_pct"] == 19.4

    # 4. Researcher creates, lists, and deletes their own saved research_experiment
    exp_create = client.post(
        f"/api/v1/farms/{farm_a_id}/research/experiments",
        headers=_headers(researcher_token),
        json={
            "title": "Plot 1 vs Plot 2 NDMI Benchmark",
            "hypothesis_notes": "Verify canopy moisture separation across irrigation blocks.",
            "parcel_ids": [p1_id, p2_id],
            "metrics": ["water_balance", "satellite_ndmi", "soil", "operations_economics"],
            "include_simulated_telemetry": False,
        },
    )
    assert exp_create.status_code == 201, exp_create.text
    exp_id = exp_create.json()["id"]

    exp_list = client.get(
        f"/api/v1/farms/{farm_a_id}/research/experiments",
        headers=_headers(researcher_token),
    )
    assert exp_list.status_code == 200
    assert exp_list.json()["total"] == 1

    # Outsider cannot delete
    exp_del_out = client.delete(
        f"/api/v1/research/experiments/{exp_id}",
        headers=_headers(outsider_token),
    )
    assert exp_del_out.status_code == 403

    # Researcher deletes their own experiment
    exp_del_ok = client.delete(
        f"/api/v1/research/experiments/{exp_id}",
        headers=_headers(researcher_token),
    )
    assert exp_del_ok.status_code == 200
    assert exp_del_ok.json()["status"] == "deleted"

    exp_list_after = client.get(
        f"/api/v1/farms/{farm_a_id}/research/experiments",
        headers=_headers(researcher_token),
    )
    assert exp_list_after.status_code == 200
    assert exp_list_after.json()["total"] == 0


def test_comparison_constant_query_count_bounded_dates_and_archived_parcel_resilience(
    test_context: tuple[TestClient, sessionmaker[Session], object, Settings],
) -> None:
    client, session_factory, _email, settings = test_context

    _admin_id, admin_token = _create_user(
        session_factory, settings, email="cmp-batch@example.org", display_name="Batch Admin"
    )
    farm_id = client.post(
        "/api/v1/farms",
        headers=_headers(admin_token),
        json={"name": "Batched Compare Farm", "country_code": "IN", "timezone": "Asia/Kolkata"},
    ).json()["id"]

    parcel_ids: list[str] = []
    for idx in range(6):
        lon_base = 70.800 + idx * 0.020
        poly = {
            "type": "Polygon",
            "coordinates": [
                [
                    [lon_base, 22.300],
                    [lon_base + 0.010, 22.300],
                    [lon_base + 0.010, 22.310],
                    [lon_base, 22.310],
                    [lon_base, 22.300],
                ]
            ],
        }
        p_resp = client.post(
            f"/api/v1/farms/{farm_id}/parcels",
            headers=_headers(admin_token),
            json={"name": f"Plot {idx + 1}", "boundary": poly},
        )
        assert p_resp.status_code == 201, p_resp.text
        parcel_ids.append(p_resp.json()["id"])

    # Bounded date window validation (> 730 days rejected with 422; omitted defaults to 180d)
    too_wide = client.post(
        f"/api/v1/farms/{farm_id}/research/compare",
        headers=_headers(admin_token),
        json={
            "parcel_ids": parcel_ids[:2],
            "start_date": "2023-01-01",
            "end_date": "2026-01-01",
            "index_code": "ndvi",
        },
    )
    assert too_wide.status_code == 422

    # SQL query-count assertion: comparing 6 parcels executes constant query count (<= 14)
    engine = session_factory.kw["bind"]
    query_counts: list[int] = []

    def _run_and_count(selected_ids: list[str]) -> tuple[int, dict[str, object]]:
        counter = [0]

        def _before_cursor(*_args: object) -> None:
            counter[0] += 1

        event.listen(engine, "before_cursor_execute", _before_cursor)
        try:
            resp = client.post(
                f"/api/v1/farms/{farm_id}/research/compare",
                headers=_headers(admin_token),
                json={
                    "parcel_ids": selected_ids,
                    "index_code": "ndmi",
                    "include_simulated_telemetry": True,
                },
            )
        finally:
            event.remove(engine, "before_cursor_execute", _before_cursor)
        assert resp.status_code == 200, resp.text
        query_counts.append(counter[0])
        return counter[0], resp.json()

    count_2, body_2 = _run_and_count(parcel_ids[:2])
    count_6, body_6 = _run_and_count(parcel_ids)

    assert count_2 <= 14
    assert count_6 <= 14
    assert count_6 == count_2
    assert len(body_6["data"]["parcels"]) == 6  # type: ignore[arg-type]
    # Default 180-day window populated when omitted
    assert body_2["data"]["start_date"] is not None  # type: ignore[index]
    assert body_2["data"]["end_date"] is not None  # type: ignore[index]

    # Archived-parcel resilience on saved experiments
    exp_resp = client.post(
        f"/api/v1/farms/{farm_id}/research/experiments",
        headers=_headers(admin_token),
        json={
            "title": "Archive Resilience Trial",
            "parcel_ids": parcel_ids[:3],
            "metrics": ["water_balance", "satellite_ndvi"],
        },
    )
    assert exp_resp.status_code == 201, exp_resp.text

    arch_resp = client.delete(
        f"/api/v1/parcels/{parcel_ids[1]}",
        headers=_headers(admin_token),
    )
    assert arch_resp.status_code == 200

    list_resp = client.get(
        f"/api/v1/farms/{farm_id}/research/experiments",
        headers=_headers(admin_token),
    )
    assert list_resp.status_code == 200, list_resp.text
    exp_item = list_resp.json()["items"][0]
    assert exp_item["active_parcel_ids"] == [parcel_ids[0], parcel_ids[2]]
    assert exp_item["archived_parcel_ids"] == [parcel_ids[1]]
