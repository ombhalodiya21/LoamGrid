# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.farms import (
    AuthorizedFarmContext,
    FarmPermission,
    require_farm_permission,
)
from loamgrid_api.dependencies.rate_limit import enforce_rate_limit, get_client_ip
from loamgrid_api.deps import get_app_settings, get_db_session, get_job_dispatcher
from loamgrid_api.schemas.benchmarks import (
    BenchmarkCohortsListResponse,
    BenchmarkCompareResponse,
    BenchmarkOptInMutationResponse,
    BenchmarkOptInResponse,
    RefreshBenchmarksResponse,
    RevokeBenchmarkOptInResponse,
    UpdateBenchmarkOptInRequest,
)
from loamgrid_api.services import benchmark_service
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.config import Settings
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["benchmarks"])


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


@router.get(
    "/farms/{farm_id}/benchmark-opt-in",
    response_model=BenchmarkOptInResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Inspect farm cooperative benchmarking opt-in consent and privacy terms",
)
def get_benchmark_opt_in(
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> BenchmarkOptInResponse:
    return benchmark_service.get_benchmark_opt_in(session, farm=ctx.farm)


@router.put(
    "/farms/{farm_id}/benchmark-opt-in",
    response_model=BenchmarkOptInMutationResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
    summary="Update cooperative benchmarking opt-in consent and recompute cohorts immediately",
)
def update_benchmark_opt_in(
    payload: UpdateBenchmarkOptInRequest,
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_MANAGE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> BenchmarkOptInMutationResponse:
    return benchmark_service.update_benchmark_opt_in(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
        settings=settings,
    )


@router.post(
    "/farms/{farm_id}/benchmark-opt-in/revoke",
    response_model=RevokeBenchmarkOptInResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Immediately revoke cooperative benchmarking opt-in and purge sub-5-farm cohorts",
)
def revoke_benchmark_opt_in(
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_MANAGE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> RevokeBenchmarkOptInResponse:
    return benchmark_service.revoke_benchmark_opt_in(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.get(
    "/farms/{farm_id}/benchmarks/cohorts",
    response_model=BenchmarkCohortsListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List available crop-season cooperative benchmark options for a farm",
)
def list_benchmark_cohorts(
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> BenchmarkCohortsListResponse:
    return benchmark_service.list_benchmark_cohorts(session, farm=ctx.farm)


@router.get(
    "/farms/{farm_id}/benchmarks/compare",
    response_model=BenchmarkCompareResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Compare farm metrics against anonymous k >= 5 cohort quartiles",
)
def compare_farm_benchmarks(
    crop_slug: str = Query(min_length=1, max_length=80),
    season_year: int = Query(ge=1990, le=2100),
    scope: Literal["regional", "national"] = Query(default="regional"),
    currency_code: str | None = Query(default=None, min_length=3, max_length=3),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> BenchmarkCompareResponse:
    return benchmark_service.compare_farm_benchmarks(
        session,
        farm=ctx.farm,
        crop_slug=crop_slug,
        season_year=season_year,
        scope=scope,
        currency_code=currency_code,
    )


@router.post(
    "/farms/{farm_id}/benchmarks/refresh",
    response_model=RefreshBenchmarksResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
    summary="Enqueue a rate-limited background cohort recomputation job",
)
def refresh_farm_benchmarks(
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_MANAGE)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
) -> RefreshBenchmarksResponse:
    enforce_rate_limit(
        request=request,
        scope=f"benchmarks_refresh:{ctx.farm.id}",
        limit=5,
        window_seconds=300,
        settings=settings,
    )
    return benchmark_service.enqueue_benchmark_refresh(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
        dispatcher=dispatcher,
    )
