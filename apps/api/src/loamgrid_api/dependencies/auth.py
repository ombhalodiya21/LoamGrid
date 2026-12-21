# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from loamgrid_api.deps import get_app_settings, get_db_session
from loamgrid_api.errors import AppError
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import User
from loamgrid_core.security import decode_access_token

_bearer_scheme = HTTPBearer(auto_error=False)


def require_csrf_and_origin(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> None:
    """Require X-LoamGrid-CSRF: 1 and a valid CORS Origin (when sent) on cookie-auth endpoints."""
    csrf_header = request.headers.get("X-LoamGrid-CSRF")
    if csrf_header != "1":
        raise AppError(
            status_code=403,
            code="insufficient_scope",
            message="Missing or invalid X-LoamGrid-CSRF header.",
        )

    origin = request.headers.get("Origin")
    if origin is not None:
        normalized_origin = origin.rstrip("/")
        allowed = {item.rstrip("/") for item in settings.CORS_ALLOW_ORIGINS}
        if normalized_origin not in allowed:
            raise AppError(
                status_code=403,
                code="insufficient_scope",
                message="Request origin is not allowed.",
            )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> User:
    """Validate Bearer JWT access token and return the active, non-archived User."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppError(
            status_code=401,
            code="unauthenticated",
            message="Authentication credentials were not provided.",
        )

    try:
        payload = decode_access_token(credentials.credentials, settings=settings)
        user_id = uuid.UUID(str(payload["sub"]))
    except (jwt.InvalidTokenError, ValueError, KeyError) as exc:
        raise AppError(
            status_code=401,
            code="unauthenticated",
            message="Invalid or expired access token.",
        ) from exc

    user = session.get(User, user_id)
    if user is None or not user.is_active or user.archived_at is not None:
        raise AppError(
            status_code=401,
            code="unauthenticated",
            message="Account is inactive or unavailable.",
        )

    return user


def get_optional_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> User | None:
    """Validate Bearer JWT when present; return None for unauthenticated requests."""
    if credentials is None:
        return None
    return get_current_user(credentials=credentials, session=session, settings=settings)


def require_verified_user(user: User = Depends(get_current_user)) -> User:
    """Ensure the authenticated user has completed email verification."""
    if user.email_verified_at is None:
        raise AppError(
            status_code=403,
            code="email_not_verified",
            message="Verify your email address before accessing this resource.",
        )
    return user
