# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from loamgrid_core.models.telemetry import (
    DeviceStatus,
    DeviceType,
    MqttIngestStatus,
    MqttPayloadProfile,
    SensorDataKind,
    SensorMetricCode,
)
from loamgrid_core.provenance import ProvenancedResponse


class WsTicketResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket: str
    expires_in_seconds: int = 60


class CreateDeviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=1, max_length=140)
    device_type: DeviceType
    parcel_id: uuid.UUID | None = None
    longitude: float = Field(ge=-180.0, le=180.0)
    latitude: float = Field(ge=-90.0, le=90.0)
    is_virtual: bool = False
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _validate_virtual_consistency(self) -> CreateDeviceRequest:
        if self.device_type == DeviceType.VIRTUAL_NODE and not self.is_virtual:
            raise ValueError("virtual_node devices must set is_virtual=true.")
        return self


class UpdateDeviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=140)
    parcel_id: uuid.UUID | None = None
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    status: Literal["active", "inactive"] | None = None
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _validate_coordinate_pair(self) -> UpdateDeviceRequest:
        if (self.longitude is None) != (self.latitude is None):
            raise ValueError("longitude and latitude must both be supplied when updating location.")
        return self


class DeviceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    parcel_id: uuid.UUID | None = None
    device_code: str
    name: str
    device_type: DeviceType
    longitude: float
    latitude: float
    within_parcel_boundary: bool
    is_virtual: bool
    status: DeviceStatus
    credential_prefix: str | None = None
    last_seen_at: datetime | None = None
    mqtt_enabled: bool = False
    mqtt_topic_prefix: str | None = None
    mqtt_payload_profile: MqttPayloadProfile = MqttPayloadProfile.LOAMGRID_V1
    min_ingest_interval_seconds: int = 300
    last_mqtt_ingest_at: datetime | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class DeviceCreatedResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device: DeviceItem
    ingest_secret: str | None = None


class RotateCredentialResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device: DeviceItem
    ingest_secret: str


class DeviceListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[DeviceItem] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class ArchiveDeviceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID
    archived_at: datetime


class ReadingInputItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric_code: SensorMetricCode
    value: float
    unit: str = Field(min_length=1, max_length=24)
    observed_at: datetime
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class LogManualReadingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    readings: list[ReadingInputItem] = Field(min_length=1, max_length=200)


class DeviceIngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    readings: list[ReadingInputItem] = Field(min_length=1, max_length=200)


class SensorReadingItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    device_id: uuid.UUID
    farm_id: uuid.UUID
    parcel_id: uuid.UUID | None = None
    data_kind: SensorDataKind
    metric_code: SensorMetricCode
    value: float
    unit: str
    observed_at: datetime
    ingested_at: datetime
    source_tag: str
    scenario_name: str | None = None
    quality_flag: str


class IngestReadingsData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: uuid.UUID
    ingested_count: int
    readings: list[SensorReadingItem] = Field(default_factory=list)


IngestReadingsResponse = ProvenancedResponse[IngestReadingsData]


class SimulateDeviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario: Literal["drought", "rain", "irrigation"]
    steps: int = Field(default=24, ge=12, le=48)
    interval_minutes: int = Field(default=60, ge=15, le=180)
    clear_previous_simulated: bool = False


class SimulateDeviceData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: uuid.UUID
    scenario: Literal["drought", "rain", "irrigation"]
    generated_count: int
    steps: int
    interval_minutes: int
    readings: list[SensorReadingItem] = Field(default_factory=list)


SimulateDeviceResponse = ProvenancedResponse[SimulateDeviceData]


class TelemetrySeriesData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    metric_code: SensorMetricCode | None = None
    hours: int
    readings: list[SensorReadingItem] = Field(default_factory=list)


ObservedSeriesBlock = ProvenancedResponse[TelemetrySeriesData]
SimulatedSeriesBlock = ProvenancedResponse[TelemetrySeriesData]


class ParcelSensorsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_id: uuid.UUID
    farm_id: uuid.UUID
    hours: int
    metric_code: SensorMetricCode | None = None
    devices: list[DeviceItem] = Field(default_factory=list)
    observed_series: ObservedSeriesBlock
    simulated_series: SimulatedSeriesBlock


class UpdateDeviceMqttRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mqtt_enabled: bool
    mqtt_payload_profile: MqttPayloadProfile = MqttPayloadProfile.LOAMGRID_V1
    min_ingest_interval_seconds: int = Field(default=300, ge=60, le=86400)


class DeviceMqttConfigResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: uuid.UUID
    farm_id: uuid.UUID
    device_code: str
    mqtt_enabled: bool
    mqtt_payload_profile: MqttPayloadProfile
    min_ingest_interval_seconds: int
    last_mqtt_ingest_at: datetime | None = None
    canonical_topic: str
    webhook_url_hint: str
    credential_prefix: str | None = None
    emqx_rule_sql: str
    sample_payload_json: dict[str, Any]
    mosquitto_pub_example: str


class MqttWebhookResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["accepted", "throttled_interval"]
    device_id: uuid.UUID
    ingested_count: int
    next_allowed_in_seconds: int = 0
    data_kind: Literal["observed"] = "observed"
    epistemic_badge: Literal["MEASURED"] = "MEASURED"


class MqttIngestLogItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    farm_id: uuid.UUID | None = None
    device_id: uuid.UUID | None = None
    broker_source: str
    mqtt_topic: str | None = None
    mqtt_client_id: str | None = None
    device_code_claimed: str | None = None
    status: MqttIngestStatus
    readings_received: int
    readings_ingested: int
    error_code: str | None = None
    error_detail: str | None = None
    payload_bytes: int
    received_at: datetime


class MqttIngestLogSummary24h(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accepted_24h: int
    throttled_24h: int
    rejected_24h: int
    retention_days: int = 7


class FarmMqttLogsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    farm_id: uuid.UUID
    items: list[MqttIngestLogItem] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
    summary_24h: MqttIngestLogSummary24h
