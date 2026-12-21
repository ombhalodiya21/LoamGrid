# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from loamgrid_core.models.farms import FarmRole

InvitationStatus = Literal["pending", "accepted", "revoked", "expired"]


class FarmInvitationSummary(BaseModel):
    """Admin-facing farm invitation record (never exposes raw token)."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    invited_email: str
    role: FarmRole
    status: InvitationStatus
    invited_by_user_id: uuid.UUID | None
    invited_by_name: str | None
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


class FarmInvitationListResponse(BaseModel):
    """Paginated list of farm invitations."""

    model_config = ConfigDict(extra="forbid")

    items: list[FarmInvitationSummary]
    total: int
    limit: int
    offset: int


class RevokeInvitationResponse(BaseModel):
    """Confirmation payload after revoking a pending farm invitation."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    status: Literal["revoked"] = "revoked"


class InvitationPreviewResponse(BaseModel):
    """Scanner-safe read-only invitation metadata returned before explicit acceptance."""

    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    farm_name: str
    role: FarmRole
    inviter_display_name: str | None
    invited_email_masked: str
    expires_at: datetime
    status: InvitationStatus
    email_matches: bool | None = None


class AcceptInvitationRequest(BaseModel):
    """Single-use invitation acceptance payload."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=16, max_length=256)


class AcceptInvitationResponse(BaseModel):
    """Confirmation payload after accepting a cooperative farm invitation."""

    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    farm_name: str
    role: FarmRole
    membership_id: uuid.UUID
    status: Literal["accepted"] = "accepted"
