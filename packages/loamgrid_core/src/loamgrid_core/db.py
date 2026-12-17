# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from collections.abc import Generator
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker


def create_db_engine(
    database_url: str,
    *,
    statement_timeout_ms: int = 15_000,
    pool_size: int = 5,
    max_overflow: int = 5,
) -> Engine:
    """Create a bounded SQLAlchemy 2.0 engine using psycopg v3 with statement timeouts."""
    engine = create_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_recycle=300,
    )

    timeout_val = int(statement_timeout_ms)

    @event.listens_for(engine, "connect")
    def _set_statement_timeout(dbapi_connection: Any, _connection_record: Any) -> None:
        with dbapi_connection.cursor() as cursor:
            cursor.execute(f"SET statement_timeout = {timeout_val}")

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a sessionmaker bound to the provided SQLAlchemy engine."""
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def session_scope(session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    """Provide a transactional SQLAlchemy session scope."""
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
