# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from loamgrid_core.adapters.email import create_email_adapter
from loamgrid_core.models.infra import Job
from loamgrid_core.notifications.digest_service import send_farm_digest_for_user
from loamgrid_worker.handlers.registry import SendFarmDigestPayload

if TYPE_CHECKING:
    from loamgrid_worker.runner import WorkerContext


def handle_notifications_send_digest(job: Job, context: WorkerContext) -> dict[str, Any]:
    """Send an idempotent operational digest email for an opted-in farm member."""
    if context.session_factory is None:
        raise RuntimeError("WorkerContext.session_factory is required.")

    payload = SendFarmDigestPayload.model_validate(job.payload)
    email_adapter = context.email_adapter or create_email_adapter(context.settings)

    with context.session_factory() as session:
        result = send_farm_digest_for_user(
            session,
            user_id=payload.user_id,
            farm_id=payload.farm_id,
            email_adapter=email_adapter,
            web_base_url=context.settings.WEB_BASE_URL,
            delivery_kind=payload.delivery_kind,
        )
        session.commit()

    return {
        "user_id": str(payload.user_id),
        "farm_id": str(payload.farm_id),
        "delivery_kind": payload.delivery_kind,
        "sent": result.sent,
        "skipped_reason": result.skipped_reason,
        "advisory_count": result.advisory_count,
        "due_task_count": result.due_task_count,
        "low_stock_count": result.low_stock_count,
    }
