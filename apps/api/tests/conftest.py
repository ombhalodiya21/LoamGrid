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
from loamgrid_core.adapters.storage import StorageHealth
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import AuditEvent, AuthSession, EmailToken, User
from loamgrid_core.models.farms import (
    Farm,
    FarmInvitation,
    FarmMembership,
    FarmQuota,
)
from loamgrid_core.models.infra import Job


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
):
    event.listen(_model_cls, "load", _normalize_sqlite_utc)
    event.listen(_model_cls, "refresh", _normalize_sqlite_utc)


class RecordingEmailAdapter(EmailAdapter):
    """In-memory EmailAdapter capturing outbound verification and reset emails."""

    def __init__(self) -> None:
        self.sent: list[EmailMessage] = []

    def send(self, message: EmailMessage) -> str:
        self.sent.append(message)
        return f"<msg-{len(self.sent)}@loamgrid.test>"


class FakeStorageAdapter:
    """Minimal storage stub for offline API tests."""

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
    ):
        table.create(engine)

    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    email_adapter = RecordingEmailAdapter()
    settings = make_test_settings()
    app = create_app(settings=settings, skip_infra_init=True)
    app.state.session_factory = session_factory
    app.state.email_adapter = email_adapter

    def _override_db() -> Generator[Session, None, None]:
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_email_adapter] = lambda: email_adapter
    app.dependency_overrides[get_storage] = lambda: FakeStorageAdapter()

    with TestClient(app) as client:
        yield client, session_factory, email_adapter, settings

    reset_rate_limiter()
    engine.dispose()
