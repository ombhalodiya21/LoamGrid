# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from loamgrid_core.models.auth import AuditEvent

_SENSITIVE_KEY_MARKERS = ("password", "token", "secret", "cookie", "authorization")


def _redact_detail(detail: dict[str, Any] | None) -> dict[str, Any]:
    if not detail:
        return {}
    sanitized: dict[str, Any] = {}
    for key, value in detail.items():
        lower_key = key.lower()
        if any(marker in lower_key for marker in _SENSITIVE_KEY_MARKERS):
            sanitized[key] = "[REDACTED]"
        elif isinstance(value, dict):
            sanitized[key] = _redact_detail(value)
        else:
            sanitized[key] = value
    return sanitized


def record_audit_event(
    session: Session,
    *,
    action: str,
    resource_type: str,
    actor_user_id: uuid.UUID | None = None,
    farm_id: uuid.UUID | None = None,
    resource_id: str | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
    detail: dict[str, Any] | None = None,
) -> AuditEvent:
    """Append a redacted structured audit event into the current DB transaction."""
    event = AuditEvent(
        actor_user_id=actor_user_id,
        farm_id=farm_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        request_id=request_id,
        ip_address=ip_address,
        detail_json=_redact_detail(detail),
    )
    session.add(event)
    return event
