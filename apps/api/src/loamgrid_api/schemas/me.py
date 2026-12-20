# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from loamgrid_core.models.auth import PreferredUnits

SUPPORTED_LOCALES: frozenset[str] = frozenset({"en"})
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")


class UserProfileResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    email: str
    display_name: str
    email_verified_at: datetime | None
    preferred_units: PreferredUnits
    currency_code: str
    locale: str
    created_at: datetime


class UpdateProfileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=2, max_length=120)
    preferred_units: PreferredUnits | None = None
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    locale: str | None = Field(default=None, min_length=2, max_length=10)

    @field_validator("display_name")
    @classmethod
    def _clean_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("Display name must be at least 2 characters.")
        return cleaned

    @field_validator("currency_code")
    @classmethod
    def _validate_currency_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        upper = value.strip().upper()
        if not _CURRENCY_RE.fullmatch(upper):
            raise ValueError("Currency code must be a 3-letter ISO-4217 uppercase code.")
        return upper

    @field_validator("locale")
    @classmethod
    def _validate_locale(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if cleaned not in SUPPORTED_LOCALES:
            supported = ", ".join(sorted(SUPPORTED_LOCALES))
            raise ValueError(f"Unsupported locale '{cleaned}'. Supported locales: {supported}.")
        return cleaned
