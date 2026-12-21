# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from loamgrid_core.models.auth import AuditEvent

_SENSITIVE_KEY_MARKERS = (
    "password",
    "passwd",
    "token",
    "secret",
    "cookie",
    "authorization",
    "credential",
    "api_key",
)


def _redact_value(value: Any) -> Any:
    if isinstance(value, dict):
        return _redact_detail(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, tuple):
        return [_redact_value(item) for item in value]
    return value


def _redact_detail(detail: dict[str, Any] | None) -> dict[str, Any]:
    if not detail:
        return {}
    sanitized: dict[str, Any] = {}
    for key, value in detail.items():
        lower_key = str(key).lower()
        if any(marker in lower_key for marker in _SENSITIVE_KEY_MARKERS):
            sanitized[key] = "[REDACTED]"
        else:
            sanitized[key] = _redact_value(value)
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
