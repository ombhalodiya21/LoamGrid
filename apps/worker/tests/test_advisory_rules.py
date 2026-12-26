# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from geoalchemy2 import Geometry
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause

from loamgrid_core.advisories.evaluator import evaluate_and_persist_farm_advisories
from loamgrid_core.advisories.rules import (
    InventoryLotInput,
    ObservedMoistureInput,
    ParcelAdvisoryInputs,
    PhiApplicationInput,
    WaterBalanceInput,
    evaluate_inventory_stock_alerts,
    evaluate_parcel_advisory_rules,
)
from loamgrid_core.agromet.spray_windows import HourlySprayInput
from loamgrid_core.models.advisories import (
    Advisory,
    AdvisoryStatus,
    DigestDelivery,
    FieldTask,
    NotificationPreference,
)
from loamgrid_core.models.auth import AuditEvent, User
from loamgrid_core.models.farms import Farm, FarmMembership
from loamgrid_core.models.operations import (
    ApplicationLog,
    InputCatalogItem,
    InventoryLot,
)
from loamgrid_core.models.parcels import CropPreset, Parcel, ParcelStatus, Season, SeasonStatus
from loamgrid_core.models.satellite import (
    IndexSummary,
    SatelliteScene,
    SatelliteSceneStatus,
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
    WeatherRecord,
)
from loamgrid_core.satellite.anomalies import SpectralPassSnapshot
from loamgrid_core.security import hash_password


@compiles(CITEXT, "sqlite")
def _compile_citext_sqlite(_type: object, _compiler: object, **_kw: object) -> str:
    return "TEXT COLLATE NOCASE"


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_type: object, _compiler: object, **_kw: object) -> str:
    return "JSON"


@compiles(UUID, "sqlite")
def _compile_uuid_sqlite(_type: object, _compiler: object, **_kw: object) -> str:
    return "CHAR(36)"


@compiles(Geometry, "sqlite")
def _compile_geometry_sqlite(_type: object, _compiler: object, **_kw: object) -> str:
    return "TEXT"


@compiles(TextClause, "sqlite")
def _compile_textclause_sqlite(
    element: TextClause,
    compiler: object,
    **kw: object,
) -> str:
    if element.text == "'{}'::jsonb":
        return "'{}'"
    if element.text == "'[]'::jsonb":
        return "'[]'"
    return str(compiler.visit_textclause(element, **kw))  # type: ignore[attr-defined]


@pytest.fixture()
def eval_db() -> Generator[sessionmaker[Session], None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _register_funcs(dbapi_conn: object, _record: object) -> None:
        dbapi_conn.create_function("gen_random_uuid", 0, lambda: uuid.uuid4().hex)  # type: ignore[attr-defined]
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "now", 0, lambda: datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S.%f")
        )
        dbapi_conn.create_function("RecoverGeometryColumn", 5, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("DiscardGeometryColumn", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("CreateSpatialIndex", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("DisableSpatialIndex", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("GeomFromEWKT", 1, lambda val: val)  # type: ignore[attr-defined]
        dbapi_conn.create_function("AsEWKB", 1, lambda val: val)  # type: ignore[attr-defined]

    for table in (
        User.__table__,
        AuditEvent.__table__,
        Farm.__table__,
        FarmMembership.__table__,
        CropPreset.__table__,
        Parcel.__table__,
        Season.__table__,
        WeatherRecord.__table__,
        WaterBalance.__table__,
        SatelliteScene.__table__,
        IndexSummary.__table__,
        Device.__table__,
        SensorReading.__table__,
        InputCatalogItem.__table__,
        InventoryLot.__table__,
        ApplicationLog.__table__,
        Advisory.__table__,
        FieldTask.__table__,
        NotificationPreference.__table__,
        DigestDelivery.__table__,
    ):
        table.create(engine)

    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    yield factory
    engine.dispose()


def test_water_deficit_exact_threshold_boundaries() -> None:
    parcel_id = uuid.uuid4()
    season_id = uuid.uuid4()
    today = date(2026, 7, 15)

    below = evaluate_parcel_advisory_rules(
        ParcelAdvisoryInputs(
            parcel_id=parcel_id,
            parcel_name="North Block",
            farm_today=today,
            water_balance=WaterBalanceInput(
                season_id=season_id,
                crop_name="Winter Wheat",
                balance_date=today,
                status="computed",
                weather_data_kind="reanalysis",
                cumulative_deficit_mm=49.9,
            ),
        )
    )
    assert below == []

    moderate = evaluate_parcel_advisory_rules(
        ParcelAdvisoryInputs(
            parcel_id=parcel_id,
            parcel_name="North Block",
            farm_today=today,
            water_balance=WaterBalanceInput(
                season_id=season_id,
                crop_name="Winter Wheat",
                balance_date=today,
                status="computed",
                weather_data_kind="reanalysis",
                cumulative_deficit_mm=50.0,
            ),
        )
    )
    assert len(moderate) == 1
    assert moderate[0].rule_code == "water_deficit_inspect"
    assert moderate[0].severity == "moderate"
    assert moderate[0].epistemic_badge == "ESTIMATED"
    assert moderate[0].fingerprint == f"water_deficit:{parcel_id}:{season_id}"

    high = evaluate_parcel_advisory_rules(
        ParcelAdvisoryInputs(
            parcel_id=parcel_id,
            parcel_name="North Block",
            farm_today=today,
            water_balance=WaterBalanceInput(
                season_id=season_id,
                crop_name="Winter Wheat",
                balance_date=today,
                status="computed",
                weather_data_kind="reanalysis",
                cumulative_deficit_mm=75.0,
            ),
        )
    )
    assert len(high) == 1
    assert high[0].severity == "high"


def test_spectral_ndmi_ndvi_rules_and_cloudy_scene_exclusion() -> None:
    parcel_id = uuid.uuid4()
    t1 = datetime(2026, 7, 1, 5, 30, tzinfo=UTC)
    t2 = datetime(2026, 7, 6, 5, 30, tzinfo=UTC)
    t3 = datetime(2026, 7, 11, 5, 30, tzinfo=UTC)

    passes = [
        SpectralPassSnapshot(
            scene_id=uuid.uuid4(),
            stac_item_id="S2A_PASS_01",
            acquired_at=t1,
            status="ready",
            valid_pixel_fraction=0.95,
            means_by_index={"ndmi": 0.34, "ndvi": 0.65},
            native_resolution_by_index={"ndmi": 20, "ndvi": 10},
        ),
        # Cloudy pass between ready passes MUST be ignored cleanly
        SpectralPassSnapshot(
            scene_id=uuid.uuid4(),
            stac_item_id="S2B_CLOUDY_02",
            acquired_at=t2,
            status="unavailable_cloudy",
            valid_pixel_fraction=0.10,
            means_by_index={"ndmi": -0.20, "ndvi": 0.05},
            native_resolution_by_index={"ndmi": 20, "ndvi": 10},
        ),
        SpectralPassSnapshot(
            scene_id=uuid.uuid4(),
            stac_item_id="S2A_PASS_03",
            acquired_at=t3,
            status="ready",
            valid_pixel_fraction=0.91,
            means_by_index={"ndmi": 0.26, "ndvi": 0.55},  # -0.08 NDMI, -0.10 NDVI
            native_resolution_by_index={"ndmi": 20, "ndvi": 10},
        ),
    ]

    alerts = evaluate_parcel_advisory_rules(
        ParcelAdvisoryInputs(
            parcel_id=parcel_id,
            parcel_name="East Ridge",
            farm_today=date(2026, 7, 12),
            satellite_passes=passes,
        )
    )
    by_code = {a.rule_code: a for a in alerts}
    assert set(by_code.keys()) == {"spectral_ndmi_drop", "spectral_ndvi_drop"}

    ndmi_alert = by_code["spectral_ndmi_drop"]
    assert ndmi_alert.fingerprint == f"spectral:ndmi:{parcel_id}:S2A_PASS_03"
    assert ndmi_alert.evidence_json["native_resolution_m"] == 20
    assert ndmi_alert.evidence_json["previous_stac_item_id"] == "S2A_PASS_01"
    assert ndmi_alert.evidence_json["current_stac_item_id"] == "S2A_PASS_03"
    assert ndmi_alert.epistemic_badge == "ESTIMATED"

    ndvi_alert = by_code["spectral_ndvi_drop"]
    assert ndvi_alert.fingerprint == f"spectral:ndvi:{parcel_id}:S2A_PASS_03"
    assert ndvi_alert.evidence_json["native_resolution_m"] == 10

    # If only 1 ready scene and 1 cloudy scene exist, zero alerts should fire
    only_one_ready = evaluate_parcel_advisory_rules(
        ParcelAdvisoryInputs(
            parcel_id=parcel_id,
            parcel_name="East Ridge",
            farm_today=date(2026, 7, 12),
            satellite_passes=passes[:2],
        )
    )
    assert only_one_ready == []


def test_disease_screening_and_spray_window_rules() -> None:
    parcel_id = uuid.uuid4()
    base_dt = datetime(2026, 7, 10, 0, 0, tzinfo=UTC)

    # 16 hours of 22C + 90% RH -> elevated disease screen, and strong wind -> 0 go hours
    hourly = [
        HourlySprayInput(
            observed_at=base_dt + timedelta(hours=idx),
            local_time_label=f"2026-07-10 {idx:02d}:00",
            temp_c=22.0,
            rh_pct=90.0,
            wind_10m_ms=7.5,  # 27 km/h -> avoid
            wind_gust_10m_ms=9.0,
            precip_mm=0.0,
            precip_prob_pct=10.0,
        )
        for idx in range(16)
    ]

    alerts = evaluate_parcel_advisory_rules(
        ParcelAdvisoryInputs(
            parcel_id=parcel_id,
            parcel_name="South Loam",
            farm_today=date(2026, 7, 11),
            recent_hourly_weather_72h=hourly,
            forecast_hourly_48h=hourly,
        )
    )
    by_code = {a.rule_code: a for a in alerts}
    assert "disease_screen_elevated" in by_code
    assert by_code["disease_screen_elevated"].epistemic_badge == "PROVISIONAL"
    assert (
        "not a validated disease forecast or diagnosis"
        in by_code["disease_screen_elevated"].advisory_boundary_note.lower()
    )

    assert "spray_window_constrained" in by_code
    assert by_code["spray_window_constrained"].evidence_json["go_hours"] == 0
    assert by_code["spray_window_constrained"].evidence_json["total_valid_hours"] == 16


def test_observed_moisture_excludes_simulated_virtual_sensors() -> None:
    parcel_id = uuid.uuid4()
    virtual_device_id = uuid.uuid4()
    physical_device_id = uuid.uuid4()
    now_utc = datetime(2026, 7, 15, 10, 0, tzinfo=UTC)

    # Pure simulated virtual sensor node reading 9.0% MUST NOT trigger any advisory
    sim_only = evaluate_parcel_advisory_rules(
        ParcelAdvisoryInputs(
            parcel_id=parcel_id,
            parcel_name="North Block",
            farm_today=date(2026, 7, 15),
            sensor_readings_24h=[
                ObservedMoistureInput(
                    device_id=virtual_device_id,
                    device_code="VIRT-01",
                    device_name="Virtual Sensor Node",
                    data_kind="simulated",
                    metric_code="soil_moisture_pct",
                    value=9.0,
                    observed_at=now_utc,
                )
            ],
        )
    )
    assert sim_only == []

    # Physical observed reading at 11.5% triggers high observed_moisture_low
    obs = evaluate_parcel_advisory_rules(
        ParcelAdvisoryInputs(
            parcel_id=parcel_id,
            parcel_name="North Block",
            farm_today=date(2026, 7, 15),
            sensor_readings_24h=[
                ObservedMoistureInput(
                    device_id=physical_device_id,
                    device_code="PROBE-01",
                    device_name="Physical Probe 1",
                    data_kind="observed",
                    metric_code="soil_moisture_pct",
                    value=11.5,
                    observed_at=now_utc,
                )
            ],
        )
    )
    assert len(obs) == 1
    assert obs[0].rule_code == "observed_moisture_low"
    assert obs[0].severity == "high"
    assert obs[0].epistemic_badge == "MEASURED"
    assert obs[0].data_kind == "observed"


def test_phi_guard_and_inventory_stock_rules() -> None:
    parcel_id = uuid.uuid4()
    today = date(2026, 7, 15)

    phi_alerts = evaluate_parcel_advisory_rules(
        ParcelAdvisoryInputs(
            parcel_id=parcel_id,
            parcel_name="Orchard A",
            farm_today=today,
            phi_applications=[
                PhiApplicationInput(
                    application_log_id=uuid.uuid4(),
                    input_item_name="Fungicide X",
                    applied_local_date=date(2026, 7, 5),
                    earliest_safe_harvest_date=date(2026, 7, 18),  # +3 days -> high
                ),
                PhiApplicationInput(
                    application_log_id=uuid.uuid4(),
                    input_item_name="Expired PHI",
                    applied_local_date=date(2026, 6, 1),
                    earliest_safe_harvest_date=date(2026, 7, 14),  # past -> ignored
                ),
            ],
        )
    )
    assert len(phi_alerts) == 1
    assert phi_alerts[0].rule_code == "phi_active_guard"
    assert phi_alerts[0].severity == "high"
    assert phi_alerts[0].epistemic_badge == "MEASURED"

    lots = [
        InventoryLotInput(
            inventory_lot_id=uuid.uuid4(),
            input_item_name="Urea 46-0-0",
            batch_code="UR-15PCT",
            unit="kg",
            quantity_initial=Decimal("100.0"),
            quantity_remaining=Decimal("15.0"),  # exact 15% boundary -> triggers
            expires_at=None,
        ),
        InventoryLotInput(
            inventory_lot_id=uuid.uuid4(),
            input_item_name="Bio Stimulant",
            batch_code="BIO-EXP",
            unit="l",
            quantity_initial=Decimal("20.0"),
            quantity_remaining=Decimal("18.0"),
            expires_at=date(2026, 7, 29),  # exact +14d boundary -> triggers
        ),
        InventoryLotInput(
            inventory_lot_id=uuid.uuid4(),
            input_item_name="Healthy Stock",
            batch_code="OK-01",
            unit="kg",
            quantity_initial=Decimal("100.0"),
            quantity_remaining=Decimal("16.0"),
            expires_at=date(2026, 7, 30),  # +15d -> does not trigger
        ),
    ]
    lot_alerts = evaluate_inventory_stock_alerts(lots, farm_today=today)
    assert len(lot_alerts) == 2
    assert all(a.rule_code == "inventory_stock_alert" for a in lot_alerts)
    assert all(a.parcel_id is None for a in lot_alerts)


def test_evaluator_db_dedupe_auto_resolve_dismissed_and_simulated_exclusion(
    eval_db: sessionmaker[Session],
) -> None:
    now_utc = datetime(2026, 7, 15, 12, 0, tzinfo=UTC)
    today = now_utc.date()

    with eval_db() as db:
        user = User(
            email="eval@example.org",
            password_hash=hash_password("EvalPassword2026!"),
            display_name="Eval Farmer",
            is_active=True,
            email_verified_at=now_utc,
        )
        db.add(user)
        db.flush()

        farm = Farm(
            name="Rule Eval Farm",
            country_code="US",
            timezone="UTC",
            owner_user_id=user.id,
        )
        db.add(farm)
        db.flush()

        parcel = Parcel(
            farm_id=farm.id,
            parcel_code="P-01",
            name="South Field",
            boundary="SRID=4326;POLYGON((0 0,0.01 0,0.01 0.01,0 0.01,0 0))",
            area_ha=10.0,
            perimeter_m=1000.0,
            perimeter_crs_epsg=32631,
            centroid="SRID=4326;POINT(0.005 0.005)",
            status=ParcelStatus.ACTIVE,
            created_by_user_id=user.id,
        )
        db.add(parcel)
        db.flush()

        season = Season(
            parcel_id=parcel.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name="Winter Wheat",
            status=SeasonStatus.ACTIVE,
        )
        db.add(season)
        db.flush()

        wb = WaterBalance(
            parcel_id=parcel.id,
            farm_id=farm.id,
            season_id=season.id,
            balance_date=today,
            weather_data_kind=WeatherDataKind.REANALYSIS,
            weather_provider="nasa_power",
            et0_mm=5.2,
            kc=1.15,
            etc_mm=5.98,
            cumulative_deficit_mm=62.0,
            status=WaterBalanceStatus.COMPUTED,
            missing_inputs=[],
            method_version="fao56-water-balance-v1.0",
            assumptions_json=[],
            computed_at=now_utc,
        )
        db.add(wb)

        # Add a Virtual Sensor Node with 9.0% simulated moisture -> MUST NOT trigger
        virt_dev = Device(
            farm_id=farm.id,
            parcel_id=parcel.id,
            device_code="VIRT-99",
            name="Virtual Sensor Node",
            device_type=DeviceType.VIRTUAL_NODE,
            location="SRID=4326;POINT(0.005 0.005)",
            is_virtual=True,
            status=DeviceStatus.ACTIVE,
        )
        db.add(virt_dev)
        db.flush()
        db.add(
            SensorReading(
                device_id=virt_dev.id,
                farm_id=farm.id,
                parcel_id=parcel.id,
                data_kind=SensorDataKind.SIMULATED,
                metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
                value=9.0,
                unit="%",
                observed_at=now_utc - timedelta(hours=1),
                ingested_at=now_utc,
                source_tag="virtual-sensor-sim-v1.0",
            )
        )

        # Add an unavailable_cloudy scene -> MUST NOT trigger
        db.add(
            SatelliteScene(
                parcel_id=parcel.id,
                farm_id=farm.id,
                stac_item_id="S2_CLOUDY_SKIP",
                acquired_at=now_utc - timedelta(days=2),
                valid_pixel_fraction=0.05,
                cloud_shadow_fraction=0.80,
                nodata_fraction=0.15,
                status=SatelliteSceneStatus.UNAVAILABLE_CLOUDY,
                retrieved_at=now_utc,
            )
        )
        db.commit()

        # First evaluation: creates strictly 1 advisory (water_deficit_inspect)
        res1 = evaluate_and_persist_farm_advisories(db, farm_id=farm.id, now_utc=now_utc)
        db.commit()
        assert res1.created == 1
        assert res1.updated == 0
        assert res1.resolved == 0
        assert res1.open_total == 1

        adv = db.execute(select(Advisory).where(Advisory.farm_id == farm.id)).scalar_one()
        assert adv.rule_code == "water_deficit_inspect"

        # Acknowledge and snooze, then evaluate again -> dedupes & preserves acknowledged/snoozed!
        adv.status = AdvisoryStatus.ACKNOWLEDGED
        adv.snoozed_until = now_utc + timedelta(days=5)
        db.commit()

        res2 = evaluate_and_persist_farm_advisories(
            db, farm_id=farm.id, now_utc=now_utc + timedelta(hours=1)
        )
        db.commit()
        assert res2.created == 0
        assert res2.updated == 1
        assert res2.resolved == 0

        adv_reloaded = db.execute(select(Advisory).where(Advisory.farm_id == farm.id)).scalar_one()
        assert adv_reloaded.status == AdvisoryStatus.ACKNOWLEDGED
        assert adv_reloaded.snoozed_until is not None

        # Clear water deficit -> auto-resolves!
        wb.cumulative_deficit_mm = 12.0
        db.commit()

        res3 = evaluate_and_persist_farm_advisories(
            db, farm_id=farm.id, now_utc=now_utc + timedelta(hours=2)
        )
        db.commit()
        assert res3.created == 0
        assert res3.resolved == 1
        assert res3.open_total == 0

        adv_resolved = db.execute(select(Advisory).where(Advisory.farm_id == farm.id)).scalar_one()
        assert adv_resolved.status == AdvisoryStatus.RESOLVED
        assert adv_resolved.resolved_at is not None

        # Trigger again, dismiss it, and re-evaluate -> remains dismissed (not resurrected)
        wb.cumulative_deficit_mm = 65.0
        db.commit()
        res4 = evaluate_and_persist_farm_advisories(
            db, farm_id=farm.id, now_utc=now_utc + timedelta(hours=3)
        )
        db.commit()
        assert res4.created == 1

        active_adv = db.execute(
            select(Advisory).where(
                Advisory.farm_id == farm.id,
                Advisory.status == AdvisoryStatus.OPEN,
            )
        ).scalar_one()
        active_adv.status = AdvisoryStatus.DISMISSED
        active_adv.dismissed_reason = "Checked in field"
        db.commit()

        res5 = evaluate_and_persist_farm_advisories(
            db, farm_id=farm.id, now_utc=now_utc + timedelta(hours=4)
        )
        db.commit()
        assert res5.created == 0
        assert res5.open_total == 0


def test_single_parcel_auto_resolve_isolation_and_dismissal_cooldown_expiry(
    eval_db: sessionmaker[Session],
) -> None:
    now_utc = datetime(2026, 7, 15, 12, 0, tzinfo=UTC)
    today = now_utc.date()

    with eval_db() as db:
        user = User(
            email="isolation@example.org",
            password_hash=hash_password("IsolationPass2026!"),
            display_name="Isolation Farmer",
            is_active=True,
            email_verified_at=now_utc,
        )
        db.add(user)
        db.flush()

        farm = Farm(
            name="Isolation Farm",
            country_code="US",
            timezone="UTC",
            owner_user_id=user.id,
        )
        db.add(farm)
        db.flush()

        parcel_a = Parcel(
            farm_id=farm.id,
            parcel_code="PA-01",
            name="Parcel A",
            boundary="SRID=4326;POLYGON((0 0,0.01 0,0.01 0.01,0 0.01,0 0))",
            area_ha=10.0,
            perimeter_m=1000.0,
            perimeter_crs_epsg=32631,
            centroid="SRID=4326;POINT(0.005 0.005)",
            status=ParcelStatus.ACTIVE,
            created_by_user_id=user.id,
        )
        parcel_b = Parcel(
            farm_id=farm.id,
            parcel_code="PB-01",
            name="Parcel B",
            boundary="SRID=4326;POLYGON((0.02 0,0.03 0,0.03 0.01,0.02 0.01,0.02 0))",
            area_ha=10.0,
            perimeter_m=1000.0,
            perimeter_crs_epsg=32631,
            centroid="SRID=4326;POINT(0.025 0.005)",
            status=ParcelStatus.ACTIVE,
            created_by_user_id=user.id,
        )
        db.add_all([parcel_a, parcel_b])
        db.flush()

        season_a = Season(
            parcel_id=parcel_a.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name="Winter Wheat",
            status=SeasonStatus.ACTIVE,
        )
        season_b = Season(
            parcel_id=parcel_b.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name="Soybean",
            status=SeasonStatus.ACTIVE,
        )
        db.add_all([season_a, season_b])
        db.flush()

        wb_a = WaterBalance(
            parcel_id=parcel_a.id,
            farm_id=farm.id,
            season_id=season_a.id,
            balance_date=today,
            weather_data_kind=WeatherDataKind.REANALYSIS,
            weather_provider="nasa_power",
            et0_mm=5.0,
            kc=1.15,
            etc_mm=5.75,
            cumulative_deficit_mm=80.0,
            status=WaterBalanceStatus.COMPUTED,
            missing_inputs=[],
            method_version="fao56-water-balance-v1.0",
            assumptions_json=[],
            computed_at=now_utc,
        )
        wb_b = WaterBalance(
            parcel_id=parcel_b.id,
            farm_id=farm.id,
            season_id=season_b.id,
            balance_date=today,
            weather_data_kind=WeatherDataKind.REANALYSIS,
            weather_provider="nasa_power",
            et0_mm=5.0,
            kc=1.15,
            etc_mm=5.75,
            cumulative_deficit_mm=78.0,
            status=WaterBalanceStatus.COMPUTED,
            missing_inputs=[],
            method_version="fao56-water-balance-v1.0",
            assumptions_json=[],
            computed_at=now_utc,
        )
        db.add_all([wb_a, wb_b])

        from loamgrid_core.models.operations import InputCategory, MeasurementUnit

        cat_item = InputCatalogItem(
            farm_id=farm.id,
            name="Urea 46-0-0",
            category=InputCategory.FERTILIZER,
            unit=MeasurementUnit.KG,
            created_by_user_id=user.id,
        )
        db.add(cat_item)
        db.flush()
        lot = InventoryLot(
            farm_id=farm.id,
            input_item_id=cat_item.id,
            batch_code="LOW-LOT-1",
            quantity_initial=Decimal("100.0"),
            quantity_remaining=Decimal("10.0"),
            purchased_at=today - timedelta(days=10),
            created_by_user_id=user.id,
        )
        db.add(lot)
        db.commit()

        # Full-farm eval creates 3 open advisories: Parcel A, Parcel B, and farm-wide Inventory Lot
        res_full = evaluate_and_persist_farm_advisories(db, farm_id=farm.id, now_utc=now_utc)
        db.commit()
        assert res_full.created == 3
        assert res_full.open_total == 3

        # Clear Parcel A's water deficit ONLY, then run single-parcel eval for Parcel A
        wb_a.cumulative_deficit_mm = 10.0
        db.commit()

        res_parcel_a = evaluate_and_persist_farm_advisories(
            db,
            farm_id=farm.id,
            parcel_id=parcel_a.id,
            now_utc=now_utc + timedelta(hours=1),
        )
        db.commit()
        assert res_parcel_a.resolved == 1
        assert res_parcel_a.open_total == 2

        adv_a = db.execute(
            select(Advisory).where(Advisory.parcel_id == parcel_a.id)
        ).scalar_one()
        adv_b = db.execute(
            select(Advisory).where(Advisory.parcel_id == parcel_b.id)
        ).scalar_one()
        adv_inv = db.execute(
            select(Advisory).where(Advisory.parcel_id.is_(None))
        ).scalar_one()

        assert adv_a.status == AdvisoryStatus.RESOLVED
        assert adv_b.status == AdvisoryStatus.OPEN
        assert adv_inv.status == AdvisoryStatus.OPEN

        # Dismissal cooldown test: even if last_evaluated_at was 20 days earlier, dismissing today
        # updates updated_at -> stays suppressed for 14 days, then re-activates after day 14!
        adv_b.last_evaluated_at = now_utc - timedelta(days=20)
        adv_b.status = AdvisoryStatus.DISMISSED
        adv_b.updated_at = now_utc
        db.commit()

        res_suppressed = evaluate_and_persist_farm_advisories(
            db, farm_id=farm.id, now_utc=now_utc + timedelta(days=5)
        )
        db.commit()
        assert res_suppressed.created == 0

        res_after_cooldown = evaluate_and_persist_farm_advisories(
            db, farm_id=farm.id, now_utc=now_utc + timedelta(days=15)
        )
        db.commit()
        assert res_after_cooldown.created == 1


def test_archived_entities_strictly_excluded_from_rules(
    eval_db: sessionmaker[Session],
) -> None:
    now_utc = datetime(2026, 7, 15, 12, 0, tzinfo=UTC)
    today = now_utc.date()

    with eval_db() as db:
        user = User(
            email="archived@example.org",
            password_hash=hash_password("ArchivedPass2026!"),
            display_name="Archived Farmer",
            is_active=True,
            email_verified_at=now_utc,
        )
        db.add(user)
        db.flush()

        farm = Farm(
            name="Archived Entities Farm",
            country_code="US",
            timezone="UTC",
            owner_user_id=user.id,
        )
        db.add(farm)
        db.flush()

        active_parcel = Parcel(
            farm_id=farm.id,
            parcel_code="ACT-1",
            name="Active Parcel",
            boundary="SRID=4326;POLYGON((0 0,0.01 0,0.01 0.01,0 0.01,0 0))",
            area_ha=10.0,
            perimeter_m=1000.0,
            perimeter_crs_epsg=32631,
            centroid="SRID=4326;POINT(0.005 0.005)",
            status=ParcelStatus.ACTIVE,
            created_by_user_id=user.id,
        )
        archived_parcel = Parcel(
            farm_id=farm.id,
            parcel_code="ARC-1",
            name="Archived Parcel",
            boundary="SRID=4326;POLYGON((0.02 0,0.03 0,0.03 0.01,0.02 0.01,0.02 0))",
            area_ha=10.0,
            perimeter_m=1000.0,
            perimeter_crs_epsg=32631,
            centroid="SRID=4326;POINT(0.025 0.005)",
            status=ParcelStatus.ARCHIVED,
            archived_at=now_utc,
            created_by_user_id=user.id,
        )
        db.add_all([active_parcel, archived_parcel])
        db.flush()

        # Archived season on active parcel + active season on archived parcel -> both excluded
        arch_season = Season(
            parcel_id=active_parcel.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name="Wheat",
            status=SeasonStatus.ARCHIVED,
            archived_at=now_utc,
        )
        dead_parcel_season = Season(
            parcel_id=archived_parcel.id,
            farm_id=farm.id,
            season_year=2026,
            crop_name="Wheat",
            status=SeasonStatus.ACTIVE,
        )
        db.add_all([arch_season, dead_parcel_season])
        db.flush()
        db.add_all(
            [
                WaterBalance(
                    parcel_id=active_parcel.id,
                    farm_id=farm.id,
                    season_id=arch_season.id,
                    balance_date=today,
                    weather_data_kind=WeatherDataKind.REANALYSIS,
                    weather_provider="nasa_power",
                    et0_mm=5.0,
                    kc=1.15,
                    etc_mm=5.75,
                    cumulative_deficit_mm=95.0,
                    status=WaterBalanceStatus.COMPUTED,
                    missing_inputs=[],
                    method_version="fao56-water-balance-v1.0",
                    assumptions_json=[],
                    computed_at=now_utc,
                ),
                WaterBalance(
                    parcel_id=archived_parcel.id,
                    farm_id=farm.id,
                    season_id=dead_parcel_season.id,
                    balance_date=today,
                    weather_data_kind=WeatherDataKind.REANALYSIS,
                    weather_provider="nasa_power",
                    et0_mm=5.0,
                    kc=1.15,
                    etc_mm=5.75,
                    cumulative_deficit_mm=95.0,
                    status=WaterBalanceStatus.COMPUTED,
                    missing_inputs=[],
                    method_version="fao56-water-balance-v1.0",
                    assumptions_json=[],
                    computed_at=now_utc,
                ),
            ]
        )

        # Archived physical probe with low reading -> excluded
        arch_dev = Device(
            farm_id=farm.id,
            parcel_id=active_parcel.id,
            device_code="ARCH-PROBE",
            name="Archived Probe",
            device_type=DeviceType.SOIL_PROBE,
            location="SRID=4326;POINT(0.005 0.005)",
            is_virtual=False,
            status=DeviceStatus.ACTIVE,
            archived_at=now_utc,
        )
        db.add(arch_dev)
        db.flush()
        db.add(
            SensorReading(
                device_id=arch_dev.id,
                farm_id=farm.id,
                parcel_id=active_parcel.id,
                data_kind=SensorDataKind.OBSERVED,
                metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
                value=5.0,
                unit="%",
                observed_at=now_utc - timedelta(hours=1),
                ingested_at=now_utc,
                source_tag="probe",
            )
        )

        # Archived application log with active PHI + archived inventory lot -> excluded
        from loamgrid_core.models.operations import InputCategory, MeasurementUnit, OperationType

        cat = InputCatalogItem(
            farm_id=farm.id,
            name="Spray X",
            category=InputCategory.CROP_PROTECTION,
            unit=MeasurementUnit.L,
            phi_days=14,
            created_by_user_id=user.id,
        )
        db.add(cat)
        db.flush()
        db.add(
            ApplicationLog(
                farm_id=farm.id,
                parcel_id=active_parcel.id,
                operation_type=OperationType.SPRAYING,
                input_item_id=cat.id,
                applied_at=now_utc,
                applied_local_date=today,
                area_treated_ha=Decimal("10.0"),
                earliest_safe_harvest_date=today + timedelta(days=14),
                archived_at=now_utc,
                created_by_user_id=user.id,
            )
        )
        db.add(
            InventoryLot(
                farm_id=farm.id,
                input_item_id=cat.id,
                batch_code="ARCH-LOT",
                quantity_initial=Decimal("100.0"),
                quantity_remaining=Decimal("5.0"),
                purchased_at=today,
                archived_at=now_utc,
                created_by_user_id=user.id,
            )
        )
        db.commit()

        res = evaluate_and_persist_farm_advisories(db, farm_id=farm.id, now_utc=now_utc)
        db.commit()
        assert res.created == 0
        assert res.open_total == 0
