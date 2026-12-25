# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from collections.abc import Generator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from loamgrid_core.adapters.email import EmailAdapter
from loamgrid_core.adapters.jobs import JobDispatcher, create_job_dispatcher
from loamgrid_core.adapters.raster import (
    RasterDeliveryAdapter,
    create_raster_delivery_adapter,
)
from loamgrid_core.adapters.storage import StorageAdapter
from loamgrid_core.config import Settings


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings  # type: ignore[no-any-return]


def get_storage(request: Request) -> StorageAdapter:
    return request.app.state.storage_adapter  # type: ignore[no-any-return]


def get_raster_delivery_adapter(
    request: Request,
    settings: Settings = Depends(get_app_settings),
    storage: StorageAdapter = Depends(get_storage),
) -> RasterDeliveryAdapter:
    adapter = getattr(request.app.state, "raster_adapter", None)
    if isinstance(adapter, RasterDeliveryAdapter):
        return adapter
    return create_raster_delivery_adapter(settings, storage)


def get_email_adapter(request: Request) -> EmailAdapter:
    return request.app.state.email_adapter  # type: ignore[no-any-return]


def get_job_dispatcher(request: Request) -> JobDispatcher:
    dispatcher = getattr(request.app.state, "job_dispatcher", None)
    if isinstance(dispatcher, JobDispatcher):
        return dispatcher
    return create_job_dispatcher(get_app_settings(request))


def get_db_session(request: Request) -> Generator[Session, None, None]:
    session_factory = request.app.state.session_factory
    session: Session = session_factory()
    try:
        yield session
    finally:
        session.close()
