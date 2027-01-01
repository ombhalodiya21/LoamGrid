# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from loamgrid_api.errors import register_exception_handlers
from loamgrid_api.logging import configure_logging, request_id_ctx
from loamgrid_api.routers.advisories import router as advisories_router
from loamgrid_api.routers.analytics import router as analytics_router
from loamgrid_api.routers.auth import router as auth_router
from loamgrid_api.routers.benchmarks import router as benchmarks_router
from loamgrid_api.routers.demo import router as demo_router
from loamgrid_api.routers.exports import router as exports_router
from loamgrid_api.routers.farms import router as farms_router
from loamgrid_api.routers.features import router as features_router
from loamgrid_api.routers.health import router as health_router
from loamgrid_api.routers.invitations import router as invitations_router
from loamgrid_api.routers.jobs import router as jobs_router
from loamgrid_api.routers.me import router as me_router
from loamgrid_api.routers.methodology import router as methodology_router
from loamgrid_api.routers.operations import router as operations_router
from loamgrid_api.routers.parcels import router as parcels_router
from loamgrid_api.routers.providers import router as providers_router
from loamgrid_api.routers.research import router as research_router
from loamgrid_api.routers.satellite import router as satellite_router
from loamgrid_api.routers.scouting import router as scouting_router
from loamgrid_api.routers.seasons import router as seasons_router
from loamgrid_api.routers.soil import router as soil_router
from loamgrid_api.routers.telemetry import router as telemetry_router
from loamgrid_api.routers.vra import router as vra_router
from loamgrid_api.routers.weather import router as weather_router
from loamgrid_api.routers.ws import router as ws_router
from loamgrid_api.routers.zones import router as zones_router
from loamgrid_api.services.ws_broker import WebSocketBroker
from loamgrid_core.adapters.email import create_email_adapter
from loamgrid_core.adapters.jobs import create_job_dispatcher
from loamgrid_core.adapters.raster import create_raster_delivery_adapter
from loamgrid_core.adapters.storage import create_storage_adapter
from loamgrid_core.config import Settings, get_settings
from loamgrid_core.db import create_db_engine, create_session_factory

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    skip_infra_init: bool = False,
) -> FastAPI:
    """Create and configure the lightweight LoamGrid FastAPI control plane."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.LOG_LEVEL)

    is_production = resolved_settings.APP_ENV == "production"

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
        fastapi_app.state.settings = resolved_settings
        if not skip_infra_init:
            engine = create_db_engine(resolved_settings.DATABASE_URL)
            session_factory = create_session_factory(engine)
            storage_adapter = create_storage_adapter(resolved_settings)
            job_dispatcher = create_job_dispatcher(resolved_settings)
            raster_adapter = create_raster_delivery_adapter(resolved_settings, storage_adapter)
            email_adapter = create_email_adapter(resolved_settings)

            fastapi_app.state.engine = engine
            fastapi_app.state.session_factory = session_factory
            fastapi_app.state.storage_adapter = storage_adapter
            fastapi_app.state.job_dispatcher = job_dispatcher
            fastapi_app.state.raster_adapter = raster_adapter
            fastapi_app.state.email_adapter = email_adapter

            try:
                storage_adapter.ensure_bucket()
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Storage bucket initialization failed during startup (%s); health endpoint will report degraded",
                    type(exc).__name__,
                )
        try:
            yield
        finally:
            engine_ref = getattr(fastapi_app.state, "engine", None)
            if engine_ref is not None:
                engine_ref.dispose()

    fastapi_app = FastAPI(
        title="LoamGrid API",
        version=resolved_settings.APP_VERSION,
        description="Map-first farm intelligence control plane with strict scientific provenance.",
        docs_url=None if is_production else "/docs",
        redoc_url=None if is_production else "/redoc",
        openapi_url=None if is_production else "/openapi.json",
        lifespan=lifespan,
    )

    fastapi_app.state.settings = resolved_settings
    fastapi_app.state.ws_broker = WebSocketBroker()

    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.CORS_ALLOW_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Request-ID",
            "X-LoamGrid-CSRF",
            "X-Device-Code",
            "X-Device-Secret",
        ],
    )

    @fastapi_app.middleware("http")
    async def request_id_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = req_id
        token = request_id_ctx.set(req_id)
        started = time.perf_counter()
        try:
            response: Response = await call_next(request)
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            request_id_ctx.reset(token)
        response.headers["X-Request-ID"] = req_id
        logger.info(
            "http_request",
            extra={
                "request_id": req_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response

    register_exception_handlers(fastapi_app)
    fastapi_app.include_router(health_router)
    fastapi_app.include_router(methodology_router)
    fastapi_app.include_router(auth_router)
    fastapi_app.include_router(me_router)
    fastapi_app.include_router(farms_router)
    fastapi_app.include_router(parcels_router)
    fastapi_app.include_router(features_router)
    fastapi_app.include_router(seasons_router)
    fastapi_app.include_router(invitations_router)
    fastapi_app.include_router(jobs_router)
    fastapi_app.include_router(providers_router)
    fastapi_app.include_router(satellite_router)
    fastapi_app.include_router(weather_router)
    fastapi_app.include_router(soil_router)
    fastapi_app.include_router(telemetry_router)
    fastapi_app.include_router(exports_router)
    fastapi_app.include_router(scouting_router)
    fastapi_app.include_router(operations_router)
    fastapi_app.include_router(advisories_router)
    fastapi_app.include_router(research_router)
    fastapi_app.include_router(zones_router)
    fastapi_app.include_router(vra_router)
    fastapi_app.include_router(benchmarks_router)
    fastapi_app.include_router(analytics_router)
    fastapi_app.include_router(ws_router)
    fastapi_app.include_router(demo_router)

    return fastapi_app


def __getattr__(name: str) -> FastAPI:
    """Lazily build the default ASGI app only when 'app' is explicitly accessed."""
    if name == "app":
        return create_app()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
