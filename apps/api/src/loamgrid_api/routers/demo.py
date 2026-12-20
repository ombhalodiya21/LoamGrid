# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from fastapi import APIRouter, Request

from loamgrid_api.schemas.demo import DemoWorkspaceResponse
from loamgrid_api.services.demo_seed import build_demo_workspace
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1/demo", tags=["demo"])


@router.get(
    "/workspace",
    response_model=DemoWorkspaceResponse,
    responses={500: {"model": ErrorEnvelope}},
    summary="Return zero-login read-only seeded demonstration workspace with full provenance",
)
def get_demo_workspace(request: Request) -> DemoWorkspaceResponse:
    request_id = str(getattr(request.state, "request_id", "unknown"))
    return build_demo_workspace(request_id=request_id)
