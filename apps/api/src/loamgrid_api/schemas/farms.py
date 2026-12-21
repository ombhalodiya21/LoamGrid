# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import math
import re
import uuid
import zoneinfo
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from loamgrid_core.models.farms import FarmRole, MembershipStatus

_COUNTRY_CODE_RE = re.compile(r"^[A-Z]{2}$")
_VALID_TIMEZONES = zoneinfo.available_timezones()


def _validate_timezone(value: str) -> str:
    cleaned = value.strip()
    if cleaned not in _VALID_TIMEZONES:
        raise ValueError(f"Unknown IANA timezone: {cleaned!r}.")
    return cleaned


def _validate_country_code(value: str) -> str:
    cleaned = value.strip().upper()
    if not _COUNTRY_CODE_RE.match(cleaned):
        raise ValueError("country_code must be a 2-letter ISO-3166 alpha-2 code.")
    return cleaned


def _validate_farm_name(value: str) -> str:
    cleaned = " ".join(value.split())
    if len(cleaned) < 2:
        raise ValueError("Farm name must be at least 2 non-whitespace characters.")
    if len(cleaned) > 140:
        raise ValueError("Farm name must be 140 characters or fewer.")
    return cleaned


class FarmLocationPoint(BaseModel):
    """WGS84 geographic point coordinate (longitude, latitude)."""

    model_config = ConfigDict(extra="forbid")

    lon: float = Field(ge=-180.0, le=180.0)
    lat: float = Field(ge=-90.0, le=90.0)

    @field_validator("lon", "lat")
    @classmethod
    def _ensure_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Coordinate must be a finite number.")
        return float(value)


class FarmQuotaLimits(BaseModel):
    """Configured per-farm resource quota ceilings."""

    model_config = ConfigDict(extra="forbid")

    max_parcels: int
    max_parcel_area_ha: float
    max_total_area_ha: float
    max_daily_stac_jobs: int
    max_storage_mb: int


class FarmQuotaStatusResponse(BaseModel):
    """Farm quota ceilings paired with live resource usage counts."""

    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    limits: FarmQuotaLimits
    parcels_used: int
    total_area_ha_used: float
    daily_stac_jobs_used: int
    storage_mb_used: float


class FarmSummary(BaseModel):
    """Authorized farm summary with caller role, active member count, and quotas."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    name: str
    country_code: str
    timezone: str
    default_location: FarmLocationPoint | None
    owner_user_id: uuid.UUID
    my_role: FarmRole
    member_count: int
    quotas: FarmQuotaLimits
    created_at: datetime
    updated_at: datetime


class FarmListResponse(BaseModel):
    """Paginated list of authorized non-archived farms."""

    model_config = ConfigDict(extra="forbid")

    items: list[FarmSummary]
    total: int
    limit: int
    offset: int


class CreateFarmRequest(BaseModel):
    """Payload for creating a new farm tenant."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=140)
    country_code: str = Field(min_length=2, max_length=2)
    timezone: str = Field(min_length=1, max_length=64)
    default_location: FarmLocationPoint | None = None

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        return _validate_farm_name(value)

    @field_validator("country_code")
    @classmethod
    def _clean_country(cls, value: str) -> str:
        return _validate_country_code(value)

    @field_validator("timezone")
    @classmethod
    def _clean_tz(cls, value: str) -> str:
        return _validate_timezone(value)


class UpdateFarmRequest(BaseModel):
    """Partial update payload for farm settings."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=140)
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    default_location: FarmLocationPoint | None = None

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_farm_name(value)

    @field_validator("country_code")
    @classmethod
    def _clean_country(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_country_code(value)

    @field_validator("timezone")
    @classmethod
    def _clean_tz(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_timezone(value)


class ArchiveFarmResponse(BaseModel):
    """Confirmation payload after soft-archiving a farm."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    status: Literal["archived"] = "archived"
    archived_at: datetime


class FarmMemberSummary(BaseModel):
    """Farm membership record with user identity and ownership flag."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    display_name: str
    role: FarmRole
    status: MembershipStatus
    is_owner: bool
    created_at: datetime
    updated_at: datetime


class FarmMemberListResponse(BaseModel):
    """Paginated list of farm members."""

    model_config = ConfigDict(extra="forbid")

    items: list[FarmMemberSummary]
    total: int
    limit: int
    offset: int


class UpdateMemberRequest(BaseModel):
    """Role or status update for an existing farm membership."""

    model_config = ConfigDict(extra="forbid")

    role: FarmRole | None = None
    status: MembershipStatus | None = None

    @model_validator(mode="after")
    def _require_at_least_one_field(self) -> UpdateMemberRequest:
        if self.role is None and self.status is None:
            raise ValueError("Provide at least one of 'role' or 'status'.")
        return self


class RemoveMemberResponse(BaseModel):
    """Confirmation payload after removing or leaving a farm membership."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    status: Literal["removed"] = "removed"


class TransferOwnershipRequest(BaseModel):
    """Payload to atomically transfer farm ownership to an active member."""

    model_config = ConfigDict(extra="forbid")

    new_owner_user_id: uuid.UUID


class CreateInvitationRequest(BaseModel):
    """Payload for inviting a collaborator by email to a farm."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    role: FarmRole
