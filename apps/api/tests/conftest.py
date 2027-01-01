# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from geoalchemy2 import Geometry
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause

from loamgrid_api.dependencies.rate_limit import reset_rate_limiter
from loamgrid_api.deps import get_db_session, get_email_adapter, get_storage
from loamgrid_api.main import create_app
from loamgrid_core.adapters.email import EmailAdapter, EmailMessage
from loamgrid_core.adapters.storage import StorageHealth, sanitize_download_filename
from loamgrid_core.config import Settings
from loamgrid_core.models.advisories import (
    Advisory,
    DigestDelivery,
    FieldTask,
    NotificationPreference,
)
from loamgrid_core.models.analytics import SeasonRollup
from loamgrid_core.models.auth import AuditEvent, AuthSession, EmailToken, User
from loamgrid_core.models.benchmarks import BenchmarkOptIn, CooperativeBenchmark
from loamgrid_core.models.exports import ResearchExport
from loamgrid_core.models.farms import (
    Farm,
    FarmInvitation,
    FarmMembership,
    FarmQuota,
)
from loamgrid_core.models.infra import Job, ProviderCache, ProviderCircuit, ProviderRateWindow
from loamgrid_core.models.operations import (
    ApplicationLog,
    CostEntry,
    HarvestRecord,
    InputCatalogItem,
    InventoryLot,
)
from loamgrid_core.models.parcels import CropPreset, FarmFeature, Parcel, Season
from loamgrid_core.models.research import ParcelCalibration, ResearchExperiment
from loamgrid_core.models.satellite import IndexSummary, RasterAsset, SatelliteScene
from loamgrid_core.models.scouting import Attachment, FieldEvent
from loamgrid_core.models.soil import SoilEstimate, SoilLabResult, SoilSample
from loamgrid_core.models.telemetry import Device, MqttIngestLog, SensorReading
from loamgrid_core.models.vra import VraPrescription, VraZoneRate
from loamgrid_core.models.weather import WaterBalance, WeatherRecord
from loamgrid_core.models.zones import ManagementZone, ZoneMap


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


def _normalize_sqlite_utc(target: object, *_args: object) -> None:
    table = getattr(target, "__table__", None)
    if table is None:
        return
    for col in table.columns:
        val = getattr(target, col.key, None)
        if isinstance(val, datetime) and val.tzinfo is None:
            setattr(target, col.key, val.replace(tzinfo=UTC))


for _model_cls in (
    User,
    AuthSession,
    EmailToken,
    AuditEvent,
    Farm,
    FarmMembership,
    FarmInvitation,
    FarmQuota,
    Job,
    ProviderCache,
    ProviderCircuit,
    ProviderRateWindow,
    CropPreset,
    Parcel,
    FarmFeature,
    Season,
    WeatherRecord,
    WaterBalance,
    SoilEstimate,
    SoilSample,
    SoilLabResult,
    SatelliteScene,
    RasterAsset,
    IndexSummary,
    Device,
    SensorReading,
    MqttIngestLog,
    ResearchExport,
    FieldEvent,
    Attachment,
    InputCatalogItem,
    InventoryLot,
    ApplicationLog,
    CostEntry,
    HarvestRecord,
    Advisory,
    FieldTask,
    NotificationPreference,
    DigestDelivery,
    ParcelCalibration,
    ResearchExperiment,
    ZoneMap,
    ManagementZone,
    VraPrescription,
    VraZoneRate,
    BenchmarkOptIn,
    CooperativeBenchmark,
    SeasonRollup,
):
    event.listen(_model_cls, "load", _normalize_sqlite_utc)
    event.listen(_model_cls, "refresh", _normalize_sqlite_utc)


_SEED_PRESETS: tuple[dict[str, object], ...] = (
    {
        "id": uuid.UUID("10000000-0000-4000-8000-000000000001"),
        "slug": "winter_wheat",
        "name": "Winter Wheat",
        "color_key": "wheat",
        "base_temp_c": 4.0,
        "upper_temp_c": 30.0,
        "kc_ini": 0.40,
        "kc_mid": 1.15,
        "kc_end": 0.25,
        "stage_days_json": {"ini": 30, "dev": 140, "mid": 40, "late": 30},
    },
    {
        "id": uuid.UUID("10000000-0000-4000-8000-000000000002"),
        "slug": "maize_grain",
        "name": "Maize (Grain)",
        "color_key": "corn",
        "base_temp_c": 10.0,
        "upper_temp_c": 30.0,
        "kc_ini": 0.30,
        "kc_mid": 1.20,
        "kc_end": 0.35,
        "stage_days_json": {"ini": 25, "dev": 40, "mid": 45, "late": 30},
    },
    {
        "id": uuid.UUID("10000000-0000-4000-8000-000000000003"),
        "slug": "soybean",
        "name": "Soybean",
        "color_key": "soy",
        "base_temp_c": 10.0,
        "upper_temp_c": 30.0,
        "kc_ini": 0.40,
        "kc_mid": 1.15,
        "kc_end": 0.50,
        "stage_days_json": {"ini": 20, "dev": 35, "mid": 60, "late": 25},
    },
    {
        "id": uuid.UUID("10000000-0000-4000-8000-000000000004"),
        "slug": "rice_paddy",
        "name": "Rice (Paddy)",
        "color_key": "rice",
        "base_temp_c": 10.0,
        "upper_temp_c": 34.0,
        "kc_ini": 1.05,
        "kc_mid": 1.20,
        "kc_end": 0.75,
        "stage_days_json": {"ini": 30, "dev": 30, "mid": 60, "late": 30},
    },
    {
        "id": uuid.UUID("10000000-0000-4000-8000-000000000005"),
        "slug": "cotton",
        "name": "Cotton",
        "color_key": "cotton",
        "base_temp_c": 15.0,
        "upper_temp_c": 32.0,
        "kc_ini": 0.35,
        "kc_mid": 1.15,
        "kc_end": 0.50,
        "stage_days_json": {"ini": 30, "dev": 50, "mid": 60, "late": 55},
    },
    {
        "id": uuid.UUID("10000000-0000-4000-8000-000000000006"),
        "slug": "groundnut",
        "name": "Groundnut (Peanut)",
        "color_key": "pulse",
        "base_temp_c": 10.0,
        "upper_temp_c": 32.0,
        "kc_ini": 0.40,
        "kc_mid": 1.15,
        "kc_end": 0.60,
        "stage_days_json": {"ini": 25, "dev": 35, "mid": 45, "late": 25},
    },
    {
        "id": uuid.UUID("10000000-0000-4000-8000-000000000007"),
        "slug": "sunflower",
        "name": "Sunflower",
        "color_key": "wheat",
        "base_temp_c": 8.0,
        "upper_temp_c": 30.0,
        "kc_ini": 0.35,
        "kc_mid": 1.15,
        "kc_end": 0.35,
        "stage_days_json": {"ini": 25, "dev": 35, "mid": 45, "late": 25},
    },
    {
        "id": uuid.UUID("10000000-0000-4000-8000-000000000008"),
        "slug": "tomato_field",
        "name": "Tomato (Field)",
        "color_key": "pulse",
        "base_temp_c": 10.0,
        "upper_temp_c": 30.0,
        "kc_ini": 0.60,
        "kc_mid": 1.15,
        "kc_end": 0.80,
        "stage_days_json": {"ini": 30, "dev": 40, "mid": 45, "late": 30},
    },
)


class RecordingEmailAdapter(EmailAdapter):
    """In-memory EmailAdapter capturing outbound verification and reset emails."""

    def __init__(self) -> None:
        self.sent: list[EmailMessage] = []

    def send(self, message: EmailMessage) -> str:
        self.sent.append(message)
        return f"<msg-{len(self.sent)}@loamgrid.test>"


class FakeStorageAdapter:
    """Minimal storage stub for offline API tests."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.deleted_keys: list[str] = []

    def put_bytes(
        self,
        key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> str:
        self.objects[key] = data
        return key

    def get_bytes(self, key: str) -> bytes:
        return self.objects[key]

    def head_object(self, key: str) -> dict[str, object] | None:
        data = self.objects.get(key)
        if data is None:
            return None
        return {
            "content_length": len(data),
            "content_type": "application/octet-stream",
            "etag": "fake-etag",
        }

    def get_byte_range(self, key: str, num_bytes: int = 32) -> bytes:
        return self.objects[key][:num_bytes]

    def delete_object(self, key: str) -> None:
        self.objects.pop(key, None)
        self.deleted_keys.append(key)

    def presign_put(
        self,
        key: str,
        content_type: str = "application/octet-stream",
        max_bytes: int | None = None,
        expires_in: int = 300,
    ) -> str:
        _ = max_bytes
        return (
            f"http://localhost:8333/loamgrid-test/{key}"
            f"?X-Amz-Expires={expires_in}&Content-Type={content_type}"
        )

    def presign_get(
        self,
        key: str,
        expires_in: int = 300,
        download_filename: str | None = None,
    ) -> str:
        base = f"http://localhost:8333/loamgrid-test/{key}?X-Amz-Expires={expires_in}"
        if download_filename is not None:
            safe_name = sanitize_download_filename(download_filename, fallback_key=key)
            return f"{base}&response-content-disposition=attachment%3B%20filename%3D{safe_name}"
        return base

    def health_check(self) -> StorageHealth:
        return StorageHealth(
            healthy=True,
            bucket="loamgrid-test",
            internal_endpoint="http://localhost:8333",
            public_endpoint="http://localhost:8333",
            detail="ok",
        )


def make_test_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "APP_ENV": "local",
        "DATABASE_URL": "postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
        "S3_INTERNAL_ENDPOINT_URL": "http://localhost:8333",
        "S3_PUBLIC_ENDPOINT_URL": "http://localhost:8333",
        "S3_ACCESS_KEY_ID": "loamgrid_local_key",
        "S3_SECRET_ACCESS_KEY": "loamgrid_local_secret",
        "JWT_SECRET_KEY": "test-jwt-secret-key-at-least-thirty-two-chars-long",
        "WEB_BASE_URL": "http://localhost:3000",
        "CORS_ALLOW_ORIGINS": ["http://localhost:3000"],
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


@pytest.fixture()
def test_context() -> Generator[
    tuple[TestClient, sessionmaker[Session], RecordingEmailAdapter, Settings],
    None,
    None,
]:
    reset_rate_limiter()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _register_sqlite_funcs(dbapi_conn: object, _record: object) -> None:
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "gen_random_uuid", 0, lambda: uuid.uuid4().hex
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "now", 0, lambda: datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S.%f")
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "RecoverGeometryColumn", 5, lambda *_a: 1
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "DiscardGeometryColumn", 2, lambda *_a: 1
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "CreateSpatialIndex", 2, lambda *_a: 1
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "DisableSpatialIndex", 2, lambda *_a: 1
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "GeomFromEWKT", 1, lambda val: val
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "AsEWKB", 1, lambda val: val
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "ST_GeomFromEWKT", 1, lambda val: val
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "ST_AsText", 1, lambda val: val
        )
        dbapi_conn.create_function(  # type: ignore[attr-defined]
            "PostGIS_Version", 0, lambda: "3.5 USE_GEOS=1"
        )

    for table in (
        User.__table__,
        AuthSession.__table__,
        EmailToken.__table__,
        Farm.__table__,
        FarmMembership.__table__,
        FarmInvitation.__table__,
        FarmQuota.__table__,
        AuditEvent.__table__,
        Job.__table__,
        ProviderCache.__table__,
        ProviderCircuit.__table__,
        ProviderRateWindow.__table__,
        CropPreset.__table__,
        Parcel.__table__,
        FarmFeature.__table__,
        Season.__table__,
        WeatherRecord.__table__,
        WaterBalance.__table__,
        SoilEstimate.__table__,
        SoilSample.__table__,
        SoilLabResult.__table__,
        SatelliteScene.__table__,
        RasterAsset.__table__,
        IndexSummary.__table__,
        Device.__table__,
        SensorReading.__table__,
        MqttIngestLog.__table__,
        ResearchExport.__table__,
        FieldEvent.__table__,
        Attachment.__table__,
        InputCatalogItem.__table__,
        InventoryLot.__table__,
        ApplicationLog.__table__,
        CostEntry.__table__,
        HarvestRecord.__table__,
        Advisory.__table__,
        FieldTask.__table__,
        NotificationPreference.__table__,
        DigestDelivery.__table__,
        ParcelCalibration.__table__,
        ResearchExperiment.__table__,
        ZoneMap.__table__,
        ManagementZone.__table__,
        VraPrescription.__table__,
        VraZoneRate.__table__,
        BenchmarkOptIn.__table__,
        CooperativeBenchmark.__table__,
        SeasonRollup.__table__,
    ):
        table.create(engine)

    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with session_factory() as seed_db:
        for preset_data in _SEED_PRESETS:
            seed_db.add(
                CropPreset(
                    **preset_data,  # type: ignore[arg-type]
                    source_citation=(
                        "FAO Irrigation and Drainage Paper No. 56 (Allen et al., 1998), "
                        "Table 12; uncalibrated global baseline"
                    ),
                    version="fao56-t12-v1.0.0",
                    region="global",
                )
            )
        seed_db.commit()
    email_adapter = RecordingEmailAdapter()
    settings = make_test_settings()
    app = create_app(settings=settings, skip_infra_init=True)
    storage_adapter = FakeStorageAdapter()
    app.state.session_factory = session_factory
    app.state.email_adapter = email_adapter
    app.state.storage_adapter = storage_adapter

    def _override_db() -> Generator[Session, None, None]:
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_email_adapter] = lambda: email_adapter
    app.dependency_overrides[get_storage] = lambda: storage_adapter

    with TestClient(app) as client:
        yield client, session_factory, email_adapter, settings

    reset_rate_limiter()
    engine.dispose()
