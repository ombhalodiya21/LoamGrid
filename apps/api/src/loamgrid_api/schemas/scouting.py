# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from loamgrid_core.models.scouting import (
    AttachmentStatus,
    FieldEventCategory,
    FieldEventSeverity,
    LocationSource,
)
from loamgrid_core.provenance import ProvenancedResponse


class AttachmentItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    field_event_id: uuid.UUID
    client_attachment_id: uuid.UUID | None = None
    status: AttachmentStatus
    original_filename: str
    declared_mime_type: str
    verified_mime_type: str | None = None
    byte_size: int
    width_px: int | None = None
    height_px: int | None = None
    sha256_checksum: str | None = None
    exif_stripped: bool
    exif_stripped_at: datetime | None = None
    rejection_reason: str | None = None
    thumbnail_url: str | None = None
    created_at: datetime
    updated_at: datetime


class FieldEventItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    parcel_id: uuid.UUID
    season_id: uuid.UUID | None = None
    client_event_id: uuid.UUID
    version: int
    category: FieldEventCategory
    severity: FieldEventSeverity
    title: str
    notes: str | None = None
    tags: list[str] = Field(default_factory=list)
    longitude: float
    latitude: float
    within_parcel_boundary: bool
    gps_accuracy_m: float | None = None
    location_source: LocationSource
    observed_at: datetime
    synced_at: datetime
    created_by_user_id: uuid.UUID | None = None
    updated_by_user_id: uuid.UUID | None = None
    attachments: list[AttachmentItem] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class FieldEventListData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    items: list[FieldEventItem] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


FieldEventListResponse = ProvenancedResponse[FieldEventListData]
FieldEventDetailResponse = ProvenancedResponse[FieldEventItem]


class FieldEventMutationData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event: FieldEventItem
    idempotent_replay: bool = False


FieldEventMutationResponse = ProvenancedResponse[FieldEventMutationData]


class CreateFieldEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_event_id: uuid.UUID
    category: FieldEventCategory
    severity: FieldEventSeverity = FieldEventSeverity.INFO
    title: str = Field(min_length=1, max_length=140)
    notes: str | None = Field(default=None, max_length=4000)
    tags: list[str] = Field(default_factory=list, max_length=10)
    longitude: float = Field(ge=-180.0, le=180.0)
    latitude: float = Field(ge=-90.0, le=90.0)
    gps_accuracy_m: float | None = Field(default=None, ge=0.0, le=50_000.0)
    location_source: LocationSource = LocationSource.GPS_LIVE
    observed_at: datetime
    season_id: uuid.UUID | None = None


class UpdateFieldEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    category: FieldEventCategory | None = None
    severity: FieldEventSeverity | None = None
    title: str | None = Field(default=None, min_length=1, max_length=140)
    notes: str | None = Field(default=None, max_length=4000)
    tags: list[str] | None = Field(default=None, max_length=10)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    gps_accuracy_m: float | None = Field(default=None, ge=0.0, le=50_000.0)
    location_source: LocationSource | None = None
    observed_at: datetime | None = None
    season_id: uuid.UUID | None = None


class ArchiveFieldEventResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    archived: bool
    field_event_id: uuid.UUID


class PresignAttachmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    original_filename: str = Field(min_length=1, max_length=180)
    declared_mime_type: str = Field(min_length=1, max_length=64)
    declared_byte_size: int = Field(ge=1)
    client_attachment_id: uuid.UUID | None = None


class PresignAttachmentResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attachment_id: uuid.UUID
    field_event_id: uuid.UUID
    status: AttachmentStatus
    upload_url: str
    upload_method: Literal["PUT"] = "PUT"
    required_headers: dict[str, str]
    expires_in_seconds: int
    idempotent_replay: bool = False


class AttachmentDownloadResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attachment_id: uuid.UUID
    variant: Literal["clean", "thumbnail"]
    download_url: str
    mime_type: str
    byte_size: int
    expires_in_seconds: int


class DeleteAttachmentResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    archived: bool
    attachment_id: uuid.UUID
