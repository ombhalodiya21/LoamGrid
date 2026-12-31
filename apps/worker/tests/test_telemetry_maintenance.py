# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from geoalchemy2 import Geometry, WKTElement
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause

from loamgrid_core.models.auth import User
from loamgrid_core.models.farms import Farm
from loamgrid_core.models.telemetry import (
    Device,
    DeviceStatus,
    DeviceType,
    MqttIngestLog,
    MqttIngestStatus,
    SensorDataKind,
    SensorMetricCode,
    SensorReading,
)
from loamgrid_core.providers.maintenance import (
    prune_old_mqtt_ingest_logs,
    prune_old_simulated_readings,
)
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
def _compile_textclause_sqlite(element: TextClause, compiler: object, **kw: object) -> str:
    if element.text == "'{}'::jsonb":
        return "'{}'"
    if element.text == "'[]'::jsonb":
        return "'[]'"
    return str(compiler.visit_textclause(element, **kw))  # type: ignore[attr-defined]


def test_prune_old_simulated_readings_preserves_observed_and_recent_simulated() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _register_sqlite_funcs(dbapi_conn: object, _record: object) -> None:
        dbapi_conn.create_function("gen_random_uuid", 0, lambda: uuid.uuid4().hex)  # type: ignore[attr-defined]
        dbapi_conn.create_function("now", 0, lambda: datetime.now(UTC).isoformat())  # type: ignore[attr-defined]
        dbapi_conn.create_function("RecoverGeometryColumn", 5, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("DiscardGeometryColumn", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("CreateSpatialIndex", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("DisableSpatialIndex", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("GeomFromEWKT", 1, lambda val: val)  # type: ignore[attr-defined]
        dbapi_conn.create_function("AsEWKB", 1, lambda val: val)  # type: ignore[attr-defined]

    for table in (User.__table__, Farm.__table__, Device.__table__, SensorReading.__table__):
        table.create(engine)

    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    now = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)

    with session_factory() as db:
        user = User(
            email="pruner-test@example.org",
            password_hash=hash_password("PrunerTest2026!"),
            display_name="Pruner Tester",
            is_active=True,
            email_verified_at=now,
        )
        db.add(user)
        db.flush()

        farm = Farm(
            name="Pruner Farm",
            country_code="US",
            timezone="UTC",
            owner_user_id=user.id,
        )
        db.add(farm)
        db.flush()

        hw_dev = Device(
            farm_id=farm.id,
            device_code="HW-PRUNE",
            name="HW Probe",
            device_type=DeviceType.SOIL_PROBE,
            location=WKTElement("POINT(70.805 22.305)", srid=4326),
            is_virtual=False,
            status=DeviceStatus.ACTIVE,
        )
        vsim_dev = Device(
            farm_id=farm.id,
            device_code="VSIM-PRUNE",
            name="Virtual Node",
            device_type=DeviceType.VIRTUAL_NODE,
            location=WKTElement("POINT(70.805 22.305)", srid=4326),
            is_virtual=True,
            status=DeviceStatus.ACTIVE,
        )
        db.add_all([hw_dev, vsim_dev])
        db.flush()

        old_sim = SensorReading(
            device_id=vsim_dev.id,
            farm_id=farm.id,
            data_kind=SensorDataKind.SIMULATED,
            metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
            value=19.2,
            unit="%",
            observed_at=now - timedelta(days=45),
            ingested_at=now - timedelta(days=45),
            source_tag="virtual_simulator",
            scenario_name="drought",
        )
        recent_sim = SensorReading(
            device_id=vsim_dev.id,
            farm_id=farm.id,
            data_kind=SensorDataKind.SIMULATED,
            metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
            value=24.1,
            unit="%",
            observed_at=now - timedelta(days=5),
            ingested_at=now - timedelta(days=5),
            source_tag="virtual_simulator",
            scenario_name="rain",
        )
        old_observed = SensorReading(
            device_id=hw_dev.id,
            farm_id=farm.id,
            data_kind=SensorDataKind.OBSERVED,
            metric_code=SensorMetricCode.SOIL_MOISTURE_PCT,
            value=31.4,
            unit="%",
            observed_at=now - timedelta(days=120),
            ingested_at=now - timedelta(days=120),
            source_tag="device_ingest_http",
            scenario_name=None,
        )
        db.add_all([old_sim, recent_sim, old_observed])
        db.commit()

        deleted = prune_old_simulated_readings(db, retention_days=30, now=now, commit=True)
        assert deleted == 1

        remaining = db.execute(select(SensorReading)).scalars().all()
        assert len(remaining) == 2
        remaining_kinds = {(r.data_kind, r.value) for r in remaining}
        assert remaining_kinds == {
            (SensorDataKind.SIMULATED, 24.1),
            (SensorDataKind.OBSERVED, 31.4),
        }

    engine.dispose()


def test_worker_cli_maintenance_prunes_old_mqtt_ingest_logs(monkeypatch: object) -> None:
    from unittest.mock import MagicMock

    from loamgrid_worker.cli import _run_maintenance_safely

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _register_sqlite_funcs(dbapi_conn: object, _record: object) -> None:
        dbapi_conn.create_function("gen_random_uuid", 0, lambda: uuid.uuid4().hex)  # type: ignore[attr-defined]
        dbapi_conn.create_function("now", 0, lambda: datetime.now(UTC).isoformat())  # type: ignore[attr-defined]
        dbapi_conn.create_function("RecoverGeometryColumn", 5, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("DiscardGeometryColumn", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("CreateSpatialIndex", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("DisableSpatialIndex", 2, lambda *_a: 1)  # type: ignore[attr-defined]
        dbapi_conn.create_function("GeomFromEWKT", 1, lambda val: val)  # type: ignore[attr-defined]
        dbapi_conn.create_function("AsEWKB", 1, lambda val: val)  # type: ignore[attr-defined]

    for table in (User.__table__, Farm.__table__, Device.__table__, MqttIngestLog.__table__):
        table.create(engine)

    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    now = datetime.now(UTC)

    with session_factory() as db:
        old_row = MqttIngestLog(
            broker_source="emqx_serverless",
            status=MqttIngestStatus.ACCEPTED,
            readings_received=1,
            readings_ingested=1,
            payload_bytes=64,
            received_at=now - timedelta(days=10),
        )
        recent_row = MqttIngestLog(
            broker_source="cf_relay",
            status=MqttIngestStatus.ACCEPTED,
            readings_received=1,
            readings_ingested=1,
            payload_bytes=64,
            received_at=now - timedelta(days=2),
        )
        db.add_all([old_row, recent_row])
        db.commit()
        old_id = old_row.id
        recent_id = recent_row.id

    fake_runner = MagicMock()
    fake_runner.prune_mqtt_ingest_logs.side_effect = lambda: (
        prune_old_mqtt_ingest_logs(session_factory(), retention_days=7, now=now, commit=True)
    )
    _run_maintenance_safely(fake_runner, include_digests=False)
    fake_runner.prune_mqtt_ingest_logs.assert_called_once()

    with session_factory() as db:
        assert db.get(MqttIngestLog, old_id) is None
        assert db.get(MqttIngestLog, recent_id) is not None

    engine.dispose()
