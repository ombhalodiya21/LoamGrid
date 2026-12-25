# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from loamgrid_core.config import Settings

_PASSWORD_HASHER = PasswordHasher()
# Precomputed Argon2id digest used on unknown-email logins to equalize verification timing.
_DUMMY_ARGON2ID_HASH = _PASSWORD_HASHER.hash("loamgrid-timing-equalizer-placeholder-secret")


def normalize_email(email: str) -> str:
    """Normalize an email address for case-insensitive lookups and throttling keys."""
    return email.strip().lower()


def hash_password(password: str) -> str:
    """Hash a user password using Argon2id."""
    return _PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Constant-time Argon2id password verification returning False on mismatch or malformed hash."""
    try:
        return bool(_PASSWORD_HASHER.verify(password_hash, password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def verify_dummy_password(password: str) -> None:
    """Execute a dummy Argon2id verification to mitigate email-enumeration timing side-channels."""
    verify_password(password, _DUMMY_ARGON2ID_HASH)


def needs_password_rehash(password_hash: str) -> bool:
    """Return True if stored Argon2id parameters should be upgraded."""
    return _PASSWORD_HASHER.check_needs_rehash(password_hash)


def generate_opaque_token() -> str:
    """Generate a high-entropy URL-safe opaque token (32 bytes)."""
    return secrets.token_urlsafe(32)


def hash_opaque_token(raw_token: str) -> str:
    """Hash an opaque token with SHA-256 hex (64 chars) before database persistence."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(
    *,
    user_id: uuid.UUID | str,
    email: str,
    settings: Settings,
    now: datetime | None = None,
) -> tuple[str, int]:
    """Mint a short-lived HS256 JWT access token and return (token, expires_in_seconds)."""
    issued_at = now or datetime.now(UTC)
    ttl_seconds = settings.JWT_ACCESS_TTL_MINUTES * 60
    expires_at = issued_at + timedelta(seconds=ttl_seconds)

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "email": normalize_email(email),
        "type": "access",
        "jti": str(uuid.uuid4()),
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    encoded = jwt.encode(payload, settings.effective_jwt_secret, algorithm="HS256")
    return str(encoded), ttl_seconds


def decode_access_token(token: str, *, settings: Settings) -> dict[str, Any]:
    """Decode and validate an HS256 JWT access token."""
    payload = jwt.decode(
        token,
        settings.effective_jwt_secret,
        algorithms=["HS256"],
        options={"require": ["sub", "exp", "iat", "jti", "type"]},
    )
    if not isinstance(payload, dict) or payload.get("type") != "access":
        raise jwt.InvalidTokenError("Token type must be 'access'.")
    return payload


def create_ws_ticket(
    *,
    user_id: uuid.UUID | str,
    settings: Settings,
    ttl_seconds: int = 60,
    now: datetime | None = None,
) -> tuple[str, int]:
    """Mint a short-lived single-use HS256 WebSocket ticket JWT."""
    issued_at = now or datetime.now(UTC)
    expires_at = issued_at + timedelta(seconds=ttl_seconds)

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "type": "ws_ticket",
        "jti": str(uuid.uuid4()),
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    encoded = jwt.encode(payload, settings.effective_jwt_secret, algorithm="HS256")
    return str(encoded), ttl_seconds


def decode_ws_ticket(ticket: str, *, settings: Settings) -> dict[str, Any]:
    """Decode and validate an HS256 WebSocket ticket JWT."""
    payload = jwt.decode(
        ticket,
        settings.effective_jwt_secret,
        algorithms=["HS256"],
        options={"require": ["sub", "exp", "iat", "jti", "type"]},
    )
    if not isinstance(payload, dict) or payload.get("type") != "ws_ticket":
        raise jwt.InvalidTokenError("Token type must be 'ws_ticket'.")
    return payload
