# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from loamgrid_core.adapters.storage import StorageHealth


class DatabaseHealth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    healthy: bool
    postgis_version: str | None = None
    alembic_revision: str | None = None
    detail: str


class WorkerQueueStats(BaseModel):
    model_config = ConfigDict(extra="forbid")

    queued: int
    running: int
    dead_letter: int
    detail: str


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["healthy", "degraded"]
    version: str
    environment: str
    request_id: str
    timestamp_utc: datetime
    database: DatabaseHealth
    storage: StorageHealth
    worker_queue: WorkerQueueStats
    adapters: dict[str, str]
    provider_circuits_open_count: int = 0
