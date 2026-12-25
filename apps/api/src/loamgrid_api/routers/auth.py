# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from loamgrid_api.dependencies.auth import require_csrf_and_origin
from loamgrid_api.dependencies.rate_limit import enforce_rate_limit, get_client_ip
from loamgrid_api.deps import get_app_settings, get_db_session, get_email_adapter
from loamgrid_api.errors import AppError
from loamgrid_api.routers.ws import get_ws_broker
from loamgrid_api.schemas.auth import (
    AuthTokenResponse,
    ForgotPasswordRequest,
    GenericMessageResponse,
    LoginRequest,
    LogoutResponse,
    RegisterRequest,
    RegisterResponse,
    ResendVerificationRequest,
    ResetPasswordRequest,
    UserSummary,
    VerifyEmailRequest,
    VerifyEmailResponse,
)
from loamgrid_api.services.audit import record_audit_event
from loamgrid_api.services.email_templates import (
    build_password_reset_email,
    build_verify_email,
)
from loamgrid_core.adapters.email import EmailAdapter
from loamgrid_core.config import Settings
from loamgrid_core.models.auth import (
    AuthSession,
    EmailToken,
    EmailTokenPurpose,
    User,
)
from loamgrid_core.provenance import ErrorEnvelope
from loamgrid_core.security import (
    create_access_token,
    generate_opaque_token,
    hash_opaque_token,
    hash_password,
    needs_password_rehash,
    normalize_email,
    verify_dummy_password,
    verify_password,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

_REFRESH_COOKIE_PATH = "/api/v1/auth"
_SESSION_HINT_COOKIE_NAME = "loamgrid_session_hint"
_SESSION_HINT_COOKIE_PATH = "/"


def _to_user_summary(user: User) -> UserSummary:
    return UserSummary(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        email_verified_at=user.email_verified_at,
        preferred_units=user.preferred_units,
        currency_code=user.currency_code,
        locale=user.locale,
        created_at=user.created_at,
    )


def _set_refresh_cookie(response: Response, *, raw_token: str, settings: Settings) -> None:
    max_age = settings.REFRESH_TOKEN_TTL_DAYS * 86_400
    response.set_cookie(
        key=settings.AUTH_COOKIE_NAME,
        value=raw_token,
        max_age=max_age,
        path=_REFRESH_COOKIE_PATH,
        domain=settings.AUTH_COOKIE_DOMAIN,
        secure=settings.AUTH_COOKIE_SECURE,
        httponly=True,
        samesite=settings.AUTH_COOKIE_SAMESITE,
    )
    response.set_cookie(
        key=_SESSION_HINT_COOKIE_NAME,
        value="1",
        max_age=max_age,
        path=_SESSION_HINT_COOKIE_PATH,
        domain=settings.AUTH_COOKIE_DOMAIN,
        secure=settings.AUTH_COOKIE_SECURE,
        httponly=False,
        samesite=settings.AUTH_COOKIE_SAMESITE,
    )


def _clear_refresh_cookie(response: Response, *, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.AUTH_COOKIE_NAME,
        path=_REFRESH_COOKIE_PATH,
        domain=settings.AUTH_COOKIE_DOMAIN,
        secure=settings.AUTH_COOKIE_SECURE,
        httponly=True,
        samesite=settings.AUTH_COOKIE_SAMESITE,
    )
    response.delete_cookie(
        key=_SESSION_HINT_COOKIE_NAME,
        path=_SESSION_HINT_COOKIE_PATH,
        domain=settings.AUTH_COOKIE_DOMAIN,
        secure=settings.AUTH_COOKIE_SECURE,
        httponly=False,
        samesite=settings.AUTH_COOKIE_SAMESITE,
    )


def _clear_cookie_headers(settings: Settings) -> list[tuple[str, str]]:
    probe = Response()
    _clear_refresh_cookie(probe, settings=settings)
    return [("set-cookie", val) for val in probe.headers.getlist("set-cookie")]


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


def _user_agent(request: Request) -> str | None:
    raw = request.headers.get("User-Agent")
    return raw[:255] if raw else None


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    response_model=RegisterResponse,
    responses={
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
        503: {"model": ErrorEnvelope},
    },
    summary="Register a new LoamGrid account and send a single-use verification email",
)
def register(
    payload: RegisterRequest,
    request: Request,
    session: Session = Depends(get_db_session),
    email_adapter: EmailAdapter = Depends(get_email_adapter),
    settings: Settings = Depends(get_app_settings),
) -> RegisterResponse:
    normalized = normalize_email(str(payload.email))
    enforce_rate_limit(
        request=request,
        scope="auth.register",
        limit=10,
        window_seconds=300,
        email=normalized,
    )

    existing = session.execute(select(User).where(User.email == normalized)).scalar_one_or_none()
    if existing is not None:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="An account with this email address already exists.",
        )

    now = datetime.now(UTC)
    user = User(
        email=normalized,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name,
        is_active=True,
        email_verified_at=None,
    )
    session.add(user)
    session.flush()

    raw_token = generate_opaque_token()
    token_row = EmailToken(
        user_id=user.id,
        purpose=EmailTokenPurpose.VERIFY_EMAIL,
        token_hash=hash_opaque_token(raw_token),
        expires_at=now + timedelta(hours=settings.EMAIL_VERIFY_TTL_HOURS),
    )
    session.add(token_row)

    record_audit_event(
        session,
        actor_user_id=user.id,
        action="auth.register",
        resource_type="user",
        resource_id=str(user.id),
        request_id=_request_id(request),
        ip_address=get_client_ip(request),
        detail={"email_domain": normalized.split("@", 1)[-1]},
    )

    verify_url = f"{settings.WEB_BASE_URL}/verify-email?token={raw_token}"
    message = build_verify_email(
        to_email=normalized,
        display_name=user.display_name,
        verify_url=verify_url,
        ttl_hours=settings.EMAIL_VERIFY_TTL_HOURS,
    )

    try:
        email_adapter.send(message)
    except Exception as exc:  # noqa: BLE001
        session.rollback()
        logger.warning("Verification email delivery failed during register: %s", type(exc).__name__)
        raise AppError(
            status_code=503,
            code="provider_unavailable",
            message="Unable to deliver verification email right now. Try again shortly.",
        ) from exc

    session.commit()
    return RegisterResponse(
        status="verification_sent",
        message="Account created. Check your inbox to verify your email address before signing in.",
        email=normalized,
    )


@router.post(
    "/verify",
    response_model=VerifyEmailResponse,
    responses={
        400: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Consume a single-use email verification token",
)
def verify_email(
    payload: VerifyEmailRequest,
    request: Request,
    session: Session = Depends(get_db_session),
) -> VerifyEmailResponse:
    now = datetime.now(UTC)
    token_digest = hash_opaque_token(payload.token.strip())
    token_row = session.execute(
        select(EmailToken).where(
            EmailToken.token_hash == token_digest,
            EmailToken.purpose == EmailTokenPurpose.VERIFY_EMAIL,
        )
    ).scalar_one_or_none()

    if token_row is None:
        raise AppError(
            status_code=400,
            code="invalid_input",
            message="Verification token is invalid.",
            details={"reason": "token_invalid"},
        )

    if token_row.consumed_at is not None:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Verification token has already been used.",
            details={"reason": "token_consumed"},
        )

    if token_row.expires_at <= now:
        raise AppError(
            status_code=400,
            code="invalid_input",
            message="Verification token has expired. Request a new verification link.",
            details={"reason": "token_expired"},
        )

    user = session.get(User, token_row.user_id)
    if user is None or not user.is_active or user.archived_at is not None:
        raise AppError(
            status_code=400,
            code="invalid_input",
            message="Account for this verification token is unavailable.",
        )

    token_row.consumed_at = now
    if user.email_verified_at is None:
        user.email_verified_at = now

    session.execute(
        update(EmailToken)
        .where(
            EmailToken.user_id == user.id,
            EmailToken.purpose == EmailTokenPurpose.VERIFY_EMAIL,
            EmailToken.consumed_at.is_(None),
            EmailToken.id != token_row.id,
        )
        .values(consumed_at=now)
    )

    record_audit_event(
        session,
        actor_user_id=user.id,
        action="auth.verify_email",
        resource_type="user",
        resource_id=str(user.id),
        request_id=_request_id(request),
        ip_address=get_client_ip(request),
    )
    session.commit()

    return VerifyEmailResponse(
        status="verified",
        message="Email address verified. You can now sign in to your LoamGrid workspace.",
    )


@router.post(
    "/resend-verification",
    response_model=GenericMessageResponse,
    responses={
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
    summary="Resend a verification link for an unverified account without enumerating emails",
)
def resend_verification(
    payload: ResendVerificationRequest,
    request: Request,
    session: Session = Depends(get_db_session),
    email_adapter: EmailAdapter = Depends(get_email_adapter),
    settings: Settings = Depends(get_app_settings),
) -> GenericMessageResponse:
    normalized = normalize_email(str(payload.email))
    enforce_rate_limit(
        request=request,
        scope="auth.resend_verification",
        limit=5,
        window_seconds=300,
        email=normalized,
    )

    user = session.execute(
        select(User).where(
            User.email == normalized,
            User.is_active.is_(True),
            User.archived_at.is_(None),
        )
    ).scalar_one_or_none()

    if user is not None and user.email_verified_at is None:
        now = datetime.now(UTC)
        session.execute(
            update(EmailToken)
            .where(
                EmailToken.user_id == user.id,
                EmailToken.purpose == EmailTokenPurpose.VERIFY_EMAIL,
                EmailToken.consumed_at.is_(None),
            )
            .values(consumed_at=now)
        )

        raw_token = generate_opaque_token()
        token_row = EmailToken(
            user_id=user.id,
            purpose=EmailTokenPurpose.VERIFY_EMAIL,
            token_hash=hash_opaque_token(raw_token),
            expires_at=now + timedelta(hours=settings.EMAIL_VERIFY_TTL_HOURS),
        )
        session.add(token_row)

        record_audit_event(
            session,
            actor_user_id=user.id,
            action="auth.resend_verification",
            resource_type="user",
            resource_id=str(user.id),
            request_id=_request_id(request),
            ip_address=get_client_ip(request),
        )

        verify_url = f"{settings.WEB_BASE_URL}/verify-email?token={raw_token}"
        message = build_verify_email(
            to_email=normalized,
            display_name=user.display_name,
            verify_url=verify_url,
            ttl_hours=settings.EMAIL_VERIFY_TTL_HOURS,
        )
        try:
            email_adapter.send(message)
            session.commit()
        except Exception as exc:  # noqa: BLE001
            session.rollback()
            logger.warning(
                "Verification resend delivery failed (%s); returning generic response",
                type(exc).__name__,
            )

    return GenericMessageResponse(
        status="ok",
        message="If an unverified account exists for that email, a new verification link has been sent.",
    )


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
    summary="Authenticate with email and password, issuing a JWT and HttpOnly refresh cookie",
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> AuthTokenResponse:
    normalized = normalize_email(str(payload.email))
    enforce_rate_limit(
        request=request,
        scope="auth.login",
        limit=10,
        window_seconds=300,
        email=normalized,
    )

    user = session.execute(select(User).where(User.email == normalized)).scalar_one_or_none()
    if user is None or not user.is_active or user.archived_at is not None:
        verify_dummy_password(payload.password)
        raise AppError(
            status_code=401,
            code="unauthenticated",
            message="Email or password is incorrect.",
        )

    if not verify_password(payload.password, user.password_hash):
        record_audit_event(
            session,
            actor_user_id=user.id,
            action="auth.login_failed",
            resource_type="user",
            resource_id=str(user.id),
            request_id=_request_id(request),
            ip_address=get_client_ip(request),
        )
        session.commit()
        raise AppError(
            status_code=401,
            code="unauthenticated",
            message="Email or password is incorrect.",
        )

    if user.email_verified_at is None:
        raise AppError(
            status_code=403,
            code="email_not_verified",
            message="Verify your email address before signing in.",
        )

    if needs_password_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)

    now = datetime.now(UTC)
    raw_refresh = generate_opaque_token()
    family_id = uuid.uuid4()
    session_row = AuthSession(
        user_id=user.id,
        family_id=family_id,
        token_hash=hash_opaque_token(raw_refresh),
        expires_at=now + timedelta(days=settings.REFRESH_TOKEN_TTL_DAYS),
        user_agent=_user_agent(request),
        ip_address=get_client_ip(request),
    )
    session.add(session_row)
    session.flush()

    record_audit_event(
        session,
        actor_user_id=user.id,
        action="auth.login",
        resource_type="auth_session",
        resource_id=str(session_row.id),
        request_id=_request_id(request),
        ip_address=get_client_ip(request),
        detail={"family_id": str(family_id)},
    )
    session.commit()

    access_token, expires_in = create_access_token(
        user_id=user.id,
        email=user.email,
        settings=settings,
        now=now,
    )
    _set_refresh_cookie(response, raw_token=raw_refresh, settings=settings)
    return AuthTokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=_to_user_summary(user),
    )


@router.post(
    "/refresh",
    response_model=AuthTokenResponse,
    dependencies=[Depends(require_csrf_and_origin)],
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
    },
    summary="Rotate the HttpOnly refresh cookie and return a fresh access token",
)
def refresh_session(
    request: Request,
    response: Response,
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> AuthTokenResponse:
    raw_refresh = request.cookies.get(settings.AUTH_COOKIE_NAME)
    if not raw_refresh:
        raise AppError(
            status_code=401,
            code="unauthenticated",
            message="Refresh session is missing.",
            extra_headers=_clear_cookie_headers(settings),
        )

    token_digest = hash_opaque_token(raw_refresh)
    session_row = session.execute(
        select(AuthSession).where(AuthSession.token_hash == token_digest)
    ).scalar_one_or_none()

    if session_row is None:
        raise AppError(
            status_code=401,
            code="unauthenticated",
            message="Refresh session is invalid.",
            extra_headers=_clear_cookie_headers(settings),
        )

    now = datetime.now(UTC)

    # Reuse detection: an already-revoked or already-rotated refresh token invalidates the whole family.
    if session_row.revoked_at is not None or session_row.replaced_by_session_id is not None:
        session.execute(
            update(AuthSession)
            .where(
                AuthSession.family_id == session_row.family_id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        record_audit_event(
            session,
            actor_user_id=session_row.user_id,
            action="auth.refresh_reuse_detected",
            resource_type="auth_session",
            resource_id=str(session_row.id),
            request_id=_request_id(request),
            ip_address=get_client_ip(request, settings=settings),
            detail={"family_id": str(session_row.family_id)},
        )
        session.commit()
        raise AppError(
            status_code=401,
            code="unauthenticated",
            message="Session token reuse detected. Sign in again.",
            extra_headers=_clear_cookie_headers(settings),
        )

    if session_row.expires_at <= now:
        session_row.revoked_at = now
        session.commit()
        raise AppError(
            status_code=401,
            code="unauthenticated",
            message="Refresh session has expired. Sign in again.",
            extra_headers=_clear_cookie_headers(settings),
        )

    user = session.get(User, session_row.user_id)
    if (
        user is None
        or not user.is_active
        or user.archived_at is not None
        or user.email_verified_at is None
    ):
        session_row.revoked_at = now
        session.commit()
        raise AppError(
            status_code=401,
            code="unauthenticated",
            message="Account is unavailable for session refresh.",
            extra_headers=_clear_cookie_headers(settings),
        )

    new_raw_refresh = generate_opaque_token()
    new_session = AuthSession(
        user_id=user.id,
        family_id=session_row.family_id,
        token_hash=hash_opaque_token(new_raw_refresh),
        expires_at=now + timedelta(days=settings.REFRESH_TOKEN_TTL_DAYS),
        user_agent=_user_agent(request),
        ip_address=get_client_ip(request),
    )
    session.add(new_session)
    session.flush()

    session_row.revoked_at = now
    session_row.replaced_by_session_id = new_session.id

    record_audit_event(
        session,
        actor_user_id=user.id,
        action="auth.refresh",
        resource_type="auth_session",
        resource_id=str(new_session.id),
        request_id=_request_id(request),
        ip_address=get_client_ip(request),
        detail={"family_id": str(session_row.family_id)},
    )
    session.commit()

    access_token, expires_in = create_access_token(
        user_id=user.id,
        email=user.email,
        settings=settings,
        now=now,
    )
    _set_refresh_cookie(response, raw_token=new_raw_refresh, settings=settings)
    return AuthTokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=_to_user_summary(user),
    )


@router.post(
    "/logout",
    response_model=LogoutResponse,
    dependencies=[Depends(require_csrf_and_origin)],
    responses={403: {"model": ErrorEnvelope}},
    summary="Revoke the active refresh session and clear the refresh cookie",
)
def logout(
    request: Request,
    response: Response,
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> LogoutResponse:
    raw_refresh = request.cookies.get(settings.AUTH_COOKIE_NAME)
    if raw_refresh:
        token_digest = hash_opaque_token(raw_refresh)
        session_row = session.execute(
            select(AuthSession).where(AuthSession.token_hash == token_digest)
        ).scalar_one_or_none()
        if session_row is not None and session_row.revoked_at is None:
            revoked_user_id = session_row.user_id
            session_row.revoked_at = datetime.now(UTC)
            record_audit_event(
                session,
                actor_user_id=revoked_user_id,
                action="auth.logout",
                resource_type="auth_session",
                resource_id=str(session_row.id),
                request_id=_request_id(request),
                ip_address=get_client_ip(request),
                detail={"family_id": str(session_row.family_id)},
            )
            session.commit()
            get_ws_broker(request).disconnect_user_sync(revoked_user_id)

    _clear_refresh_cookie(response, settings=settings)
    return LogoutResponse(status="logged_out")


@router.post(
    "/password/forgot",
    response_model=GenericMessageResponse,
    responses={
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
    },
    summary="Request a password reset email without disclosing account existence",
)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    session: Session = Depends(get_db_session),
    email_adapter: EmailAdapter = Depends(get_email_adapter),
    settings: Settings = Depends(get_app_settings),
) -> GenericMessageResponse:
    normalized = normalize_email(str(payload.email))
    enforce_rate_limit(
        request=request,
        scope="auth.password_forgot",
        limit=5,
        window_seconds=300,
        email=normalized,
    )

    user = session.execute(
        select(User).where(
            User.email == normalized,
            User.is_active.is_(True),
            User.archived_at.is_(None),
        )
    ).scalar_one_or_none()

    if user is not None:
        now = datetime.now(UTC)
        session.execute(
            update(EmailToken)
            .where(
                EmailToken.user_id == user.id,
                EmailToken.purpose == EmailTokenPurpose.RESET_PASSWORD,
                EmailToken.consumed_at.is_(None),
            )
            .values(consumed_at=now)
        )

        raw_token = generate_opaque_token()
        token_row = EmailToken(
            user_id=user.id,
            purpose=EmailTokenPurpose.RESET_PASSWORD,
            token_hash=hash_opaque_token(raw_token),
            expires_at=now + timedelta(minutes=settings.PASSWORD_RESET_TTL_MINUTES),
        )
        session.add(token_row)

        record_audit_event(
            session,
            actor_user_id=user.id,
            action="auth.password_forgot",
            resource_type="user",
            resource_id=str(user.id),
            request_id=_request_id(request),
            ip_address=get_client_ip(request),
        )

        reset_url = f"{settings.WEB_BASE_URL}/reset-password?token={raw_token}"
        message = build_password_reset_email(
            to_email=normalized,
            display_name=user.display_name,
            reset_url=reset_url,
            ttl_minutes=settings.PASSWORD_RESET_TTL_MINUTES,
        )
        try:
            email_adapter.send(message)
            session.commit()
        except Exception as exc:  # noqa: BLE001
            session.rollback()
            logger.warning(
                "Password reset email delivery failed (%s); returning generic response",
                type(exc).__name__,
            )

    return GenericMessageResponse(
        status="ok",
        message="If an account exists for that email, a password reset link has been sent.",
    )


@router.post(
    "/password/reset",
    response_model=GenericMessageResponse,
    responses={
        400: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    summary="Reset password with a single-use token and revoke all active refresh sessions",
)
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    response: Response,
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> GenericMessageResponse:
    now = datetime.now(UTC)
    token_digest = hash_opaque_token(payload.token.strip())
    token_row = session.execute(
        select(EmailToken).where(
            EmailToken.token_hash == token_digest,
            EmailToken.purpose == EmailTokenPurpose.RESET_PASSWORD,
        )
    ).scalar_one_or_none()

    if token_row is None:
        raise AppError(
            status_code=400,
            code="invalid_input",
            message="Password reset token is invalid.",
            details={"reason": "token_invalid"},
        )

    if token_row.consumed_at is not None:
        raise AppError(
            status_code=409,
            code="duplicate_or_state_conflict",
            message="Password reset token has already been used.",
            details={"reason": "token_consumed"},
        )

    if token_row.expires_at <= now:
        raise AppError(
            status_code=400,
            code="invalid_input",
            message="Password reset token has expired. Request a new reset link.",
            details={"reason": "token_expired"},
        )

    user = session.get(User, token_row.user_id)
    if user is None or not user.is_active or user.archived_at is not None:
        raise AppError(
            status_code=400,
            code="invalid_input",
            message="Account for this password reset token is unavailable.",
        )

    token_row.consumed_at = now
    user.password_hash = hash_password(payload.new_password)

    # Revoke every active refresh session across all devices upon password reset.
    session.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user.id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )

    session.execute(
        update(EmailToken)
        .where(
            EmailToken.user_id == user.id,
            EmailToken.purpose == EmailTokenPurpose.RESET_PASSWORD,
            EmailToken.consumed_at.is_(None),
            EmailToken.id != token_row.id,
        )
        .values(consumed_at=now)
    )

    record_audit_event(
        session,
        actor_user_id=user.id,
        action="auth.password_reset",
        resource_type="user",
        resource_id=str(user.id),
        request_id=_request_id(request),
        ip_address=get_client_ip(request),
    )
    session.commit()
    get_ws_broker(request).disconnect_user_sync(user.id)

    _clear_refresh_cookie(response, settings=settings)
    return GenericMessageResponse(
        status="ok",
        message="Password has been reset and existing sessions were revoked. Sign in with your new password.",
    )
