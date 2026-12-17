# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import text

from loamgrid_core.models.infra import Job

if TYPE_CHECKING:
    from loamgrid_worker.runner import WorkerContext


def handle_noop_health(job: Job, ctx: WorkerContext) -> dict[str, Any]:
    """Verify PostgreSQL connectivity and StorageAdapter put/get/delete round-trip."""
    db_ok = True
    if ctx.session_factory is not None:
        with ctx.session_factory() as session:
            db_ok = bool(session.execute(text("SELECT 1")).scalar_one() == 1)

    ctx.storage_adapter.ensure_bucket()

    probe_key = f"health/noop-{job.id}.txt"
    expected_bytes = f"loamgrid-noop-health:{job.id}".encode()
    ctx.storage_adapter.put_bytes(probe_key, expected_bytes, content_type="text/plain")
    fetched_bytes = ctx.storage_adapter.get_bytes(probe_key)
    if fetched_bytes != expected_bytes:
        raise RuntimeError("Storage round-trip payload mismatch for system.noop_health.")
    ctx.storage_adapter.delete_object(probe_key)

    return {
        "ok": db_ok,
        "probe_key": probe_key,
        "bytes_verified": len(fetched_bytes),
        "checked_at_utc": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "echo": job.payload,
    }
