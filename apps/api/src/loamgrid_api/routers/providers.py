# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.auth import require_verified_user
from loamgrid_api.deps import get_db_session
from loamgrid_api.schemas.jobs import ProviderStatusListResponse
from loamgrid_api.services import job_service
from loamgrid_core.models.auth import User
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["providers"])


@router.get(
    "/providers/status",
    response_model=ProviderStatusListResponse,
    responses={
        401: {"model": ErrorEnvelope},
    },
    summary="Read sanitized circuit-breaker health states for external scientific providers",
)
def get_provider_status(
    _user: User = Depends(require_verified_user),
    session: Session = Depends(get_db_session),
) -> ProviderStatusListResponse:
    return job_service.list_provider_statuses(session)
