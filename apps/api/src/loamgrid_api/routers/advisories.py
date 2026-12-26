# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, Depends, Query, Request, status
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.advisories import (
    AuthorizedAdvisoryContext,
    AuthorizedFieldTaskContext,
    require_advisory_permission,
    require_task_permission,
)
from loamgrid_api.dependencies.farms import (
    AuthorizedFarmContext,
    FarmPermission,
    require_farm_permission,
)
from loamgrid_api.dependencies.rate_limit import enforce_rate_limit, get_client_ip
from loamgrid_api.deps import (
    get_app_settings,
    get_db_session,
    get_email_adapter,
    get_job_dispatcher,
)
from loamgrid_api.schemas.advisories import (
    AdvisoryListResponse,
    AdvisorySchema,
    ArchiveTaskResponse,
    ConvertAdvisoryToTaskRequest,
    CreateFieldTaskRequest,
    EvaluateAdvisoriesRequest,
    EvaluateAdvisoriesResponse,
    FieldTaskListResponse,
    FieldTaskSchema,
    NotificationPreferenceResponse,
    TestDigestResponse,
    UpdateAdvisoryRequest,
    UpdateFieldTaskRequest,
    UpdateNotificationPreferenceRequest,
)
from loamgrid_api.services import advisory_service
from loamgrid_core.adapters.email import EmailAdapter
from loamgrid_core.adapters.jobs import JobDispatcher
from loamgrid_core.config import Settings
from loamgrid_core.models.advisories import AdvisorySeverity, AdvisoryStatus, TaskStatus
from loamgrid_core.provenance import ErrorEnvelope

router = APIRouter(prefix="/api/v1", tags=["advisories"])


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


# ---------------------------------------------------------------------------
# Advisories
# ---------------------------------------------------------------------------


@router.get(
    "/farms/{farm_id}/advisories",
    response_model=AdvisoryListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List evidence-linked inspection advisories for a farm",
)
def list_farm_advisories(
    parcel_id: uuid.UUID | None = Query(default=None),
    status_filter: AdvisoryStatus | None = Query(default=None, alias="status"),
    severity: AdvisorySeverity | None = Query(default=None),
    include_snoozed: bool = Query(default=False),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> AdvisoryListResponse:
    return advisory_service.list_farm_advisories(
        session,
        farm_id=ctx.farm.id,
        parcel_id=parcel_id,
        status=status_filter,
        severity=severity,
        include_snoozed=include_snoozed,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/farms/{farm_id}/advisories/evaluate",
    response_model=EvaluateAdvisoriesResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
    summary="Evaluate deterministic advisory rules across a farm or single parcel",
)
def evaluate_farm_advisories(
    request: Request,
    payload: EvaluateAdvisoriesRequest = Body(default_factory=EvaluateAdvisoriesRequest),
    ctx: AuthorizedFarmContext = Depends(
        require_farm_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
    settings: Settings = Depends(get_app_settings),
) -> EvaluateAdvisoriesResponse:
    enforce_rate_limit(
        request=request,
        scope=f"advisories.evaluate:{ctx.farm.id}:{ctx.user.id}",
        limit=20,
        window_seconds=300,
        settings=settings,
    )
    return advisory_service.evaluate_farm_advisories(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        dispatcher=dispatcher,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.patch(
    "/advisories/{advisory_id}",
    response_model=AdvisorySchema,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Acknowledge, snooze, dismiss, resolve, or reopen an advisory",
)
def update_advisory(
    payload: UpdateAdvisoryRequest,
    request: Request,
    ctx: AuthorizedAdvisoryContext = Depends(
        require_advisory_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> AdvisorySchema:
    return advisory_service.update_advisory(
        session,
        advisory=ctx.advisory,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.post(
    "/advisories/{advisory_id}/convert-to-task",
    status_code=status.HTTP_201_CREATED,
    response_model=FieldTaskSchema,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Create a delegated field task from an advisory and acknowledge it",
)
def convert_advisory_to_task(
    request: Request,
    payload: ConvertAdvisoryToTaskRequest = Body(default_factory=ConvertAdvisoryToTaskRequest),
    ctx: AuthorizedAdvisoryContext = Depends(
        require_advisory_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> FieldTaskSchema:
    return advisory_service.convert_advisory_to_task(
        session,
        advisory=ctx.advisory,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


# ---------------------------------------------------------------------------
# Field Tasks
# ---------------------------------------------------------------------------


@router.get(
    "/farms/{farm_id}/tasks",
    response_model=FieldTaskListResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="List non-archived field tasks for a farm",
)
def list_farm_tasks(
    parcel_id: uuid.UUID | None = Query(default=None),
    status_filter: TaskStatus | None = Query(default=None, alias="status"),
    assigned_to_user_id: uuid.UUID | None = Query(default=None),
    overdue_only: bool = Query(default=False),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> FieldTaskListResponse:
    return advisory_service.list_farm_tasks(
        session,
        farm=ctx.farm,
        parcel_id=parcel_id,
        status=status_filter,
        assigned_to_user_id=assigned_to_user_id,
        overdue_only=overdue_only,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/farms/{farm_id}/tasks",
    status_code=status.HTTP_201_CREATED,
    response_model=FieldTaskSchema,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Create a field task scoped to a farm",
)
def create_farm_task(
    payload: CreateFieldTaskRequest,
    request: Request,
    ctx: AuthorizedFarmContext = Depends(
        require_farm_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> FieldTaskSchema:
    return advisory_service.create_farm_task(
        session,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.patch(
    "/tasks/{task_id}",
    response_model=FieldTaskSchema,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Update a field task, status, or farm-verified assignee",
)
def update_farm_task(
    payload: UpdateFieldTaskRequest,
    request: Request,
    ctx: AuthorizedFieldTaskContext = Depends(
        require_task_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> FieldTaskSchema:
    return advisory_service.update_farm_task(
        session,
        task=ctx.task,
        farm=ctx.farm,
        actor=ctx.user,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.delete(
    "/tasks/{task_id}",
    response_model=ArchiveTaskResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Soft-archive a field task",
)
def archive_farm_task(
    request: Request,
    ctx: AuthorizedFieldTaskContext = Depends(
        require_task_permission(FarmPermission.OPERATIONS_WRITE)
    ),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> ArchiveTaskResponse:
    return advisory_service.archive_farm_task(
        session,
        task=ctx.task,
        farm=ctx.farm,
        actor=ctx.user,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


# ---------------------------------------------------------------------------
# Notification & Digest Preferences (per-user, per-farm opt-in)
# ---------------------------------------------------------------------------


@router.get(
    "/farms/{farm_id}/notification-preferences",
    response_model=NotificationPreferenceResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
    },
    summary="Get current user's opt-in email digest preferences for a farm",
)
def get_notification_preferences(
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
) -> NotificationPreferenceResponse:
    return advisory_service.get_notification_preferences(
        session,
        user=ctx.user,
        farm=ctx.farm,
    )


@router.patch(
    "/farms/{farm_id}/notification-preferences",
    response_model=NotificationPreferenceResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Update current user's opt-in email digest preferences for a farm",
)
def update_notification_preferences(
    payload: UpdateNotificationPreferenceRequest,
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> NotificationPreferenceResponse:
    return advisory_service.update_notification_preferences(
        session,
        user=ctx.user,
        farm=ctx.farm,
        payload=payload,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )


@router.post(
    "/farms/{farm_id}/notification-preferences/test-digest",
    response_model=TestDigestResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
        503: {"model": ErrorEnvelope},
    },
    summary="Send an immediate test digest email to the current user without consuming the daily slot",
)
def send_test_digest(
    request: Request,
    ctx: AuthorizedFarmContext = Depends(require_farm_permission(FarmPermission.FARM_READ)),
    session: Session = Depends(get_db_session),
    email_adapter: EmailAdapter = Depends(get_email_adapter),
    settings: Settings = Depends(get_app_settings),
) -> TestDigestResponse:
    enforce_rate_limit(
        request=request,
        scope=f"notifications.test_digest:{ctx.farm.id}:{ctx.user.id}",
        limit=3,
        window_seconds=3600,
        settings=settings,
    )
    return advisory_service.send_test_digest(
        session,
        user=ctx.user,
        farm=ctx.farm,
        email_adapter=email_adapter,
        web_base_url=settings.WEB_BASE_URL,
        request_id=_request_id(request),
        ip_address=get_client_ip(request, settings=settings),
    )
