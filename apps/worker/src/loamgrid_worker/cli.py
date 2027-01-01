# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import argparse
import logging
import signal
import threading
import time
from types import FrameType

from loamgrid_core.adapters.storage import create_storage_adapter
from loamgrid_core.config import get_settings
from loamgrid_core.db import create_db_engine, create_session_factory
from loamgrid_worker.runner import JobRunner, WorkerContext

logger = logging.getLogger("loamgrid_worker")

DEFAULT_DRAIN_MAX_RUNTIME_SECONDS = 240.0
DEFAULT_POLL_MAINTENANCE_INTERVAL_SECONDS = 900.0


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=level.upper(),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )


def build_runner() -> tuple[JobRunner, object]:
    """Construct JobRunner and SQLAlchemy engine from startup settings."""
    settings = get_settings()
    _configure_logging(settings.LOG_LEVEL)
    engine = create_db_engine(settings.DATABASE_URL)
    session_factory = create_session_factory(engine)
    storage_adapter = create_storage_adapter(settings)
    context = WorkerContext(
        settings=settings,
        storage_adapter=storage_adapter,
        session_factory=session_factory,
    )
    runner = JobRunner(session_factory=session_factory, context=context)
    return runner, engine


def _enqueue_due_digests_safely(runner: JobRunner) -> None:
    try:
        digests_enqueued = runner.enqueue_due_digests()
        if digests_enqueued > 0:
            logger.info("Enqueued due scheduled digest jobs (count=%s)", digests_enqueued)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Due digest enqueue skipped due to %s", type(exc).__name__)


def _run_maintenance_safely(runner: JobRunner, *, include_digests: bool = True) -> None:
    try:
        pruned = runner.prune_provider_records()
        if (
            pruned.cache_rows_deleted > 0
            or pruned.rate_windows_deleted > 0
            or pruned.hourly_weather_rows_deleted > 0
        ):
            logger.info(
                "Pruned expired provider & hourly weather records "
                "(cache_rows=%s, rate_windows=%s, hourly_weather_rows=%s)",
                pruned.cache_rows_deleted,
                pruned.rate_windows_deleted,
                pruned.hourly_weather_rows_deleted,
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Provider maintenance pruning skipped due to %s", type(exc).__name__)

    try:
        swept = runner.sweep_orphaned_rasters(prefix="satellite/", min_age_hours=24)
        if swept.deleted_objects > 0:
            logger.info(
                "Swept orphaned satellite objects "
                "(scanned=%s, referenced=%s, deleted=%s)",
                swept.scanned_objects,
                swept.referenced_objects,
                swept.deleted_objects,
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Orphaned satellite object sweep skipped due to %s", type(exc).__name__)

    try:
        sim_deleted = runner.prune_simulated_readings(retention_days=30)
        if sim_deleted > 0:
            logger.info("Pruned stale simulated sensor readings (deleted=%s)", sim_deleted)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Simulated reading pruning skipped due to %s", type(exc).__name__)

    try:
        mqtt_logs_deleted = runner.prune_mqtt_ingest_logs()
        if mqtt_logs_deleted > 0:
            logger.info("Pruned expired MQTT ingest logs (deleted=%s)", mqtt_logs_deleted)
    except Exception as exc:  # noqa: BLE001
        logger.warning("MQTT ingest log pruning skipped due to %s", type(exc).__name__)

    try:
        exp_pruned = runner.prune_expired_exports()
        if exp_pruned.expired_count > 0:
            logger.info(
                "Pruned expired research exports (expired=%s, deleted_objects=%s)",
                exp_pruned.expired_count,
                exp_pruned.deleted_objects,
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Expired research export pruning skipped due to %s", type(exc).__name__)

    try:
        exp_swept = runner.sweep_orphaned_exports(prefix="exports/", min_age_hours=24)
        if exp_swept.deleted_objects > 0:
            logger.info(
                "Swept orphaned research export objects "
                "(scanned=%s, referenced=%s, deleted=%s)",
                exp_swept.scanned_objects,
                exp_swept.referenced_objects,
                exp_swept.deleted_objects,
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Orphaned export object sweep skipped due to %s", type(exc).__name__)

    try:
        vra_pruned = runner.prune_expired_vra_exports()
        if vra_pruned.expired_count > 0:
            logger.info(
                "Pruned expired VRA exports (expired=%s, deleted_objects=%s)",
                vra_pruned.expired_count,
                vra_pruned.deleted_objects,
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Expired VRA export pruning skipped due to %s", type(exc).__name__)

    try:
        vra_swept = runner.sweep_orphaned_vra_objects(prefix="vra/", min_age_hours=24)
        if vra_swept.deleted_objects > 0:
            logger.info(
                "Swept orphaned VRA export objects "
                "(scanned=%s, referenced=%s, deleted=%s)",
                vra_swept.scanned_objects,
                vra_swept.referenced_objects,
                vra_swept.deleted_objects,
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Orphaned VRA object sweep skipped due to %s", type(exc).__name__)

    try:
        att_swept = runner.sweep_abandoned_attachment_staging()
        if att_swept.expired_pending_rows > 0 or att_swept.deleted_objects > 0:
            logger.info(
                "Swept abandoned staging attachments "
                "(expired_rows=%s, scanned=%s, deleted=%s)",
                att_swept.expired_pending_rows,
                att_swept.scanned_objects,
                att_swept.deleted_objects,
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Abandoned attachment staging sweep skipped due to %s", type(exc).__name__)

    try:
        bench_res = runner.refresh_cooperative_benchmarks_if_stale()
        if bench_res is not None:
            logger.info(
                "Refreshed cooperative benchmarks "
                "(published=%s, suppressed_under_k5=%s, pruned=%s)",
                bench_res.cohorts_published,
                bench_res.cohorts_suppressed_under_k5,
                bench_res.cohorts_pruned,
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Cooperative benchmark refresh skipped due to %s", type(exc).__name__)

    try:
        rollup_results = runner.refresh_stale_season_rollups(max_farms=20)
        if rollup_results:
            logger.info(
                "Refreshed stale season rollups (farms=%s, seasons_computed=%s)",
                len(rollup_results),
                sum(r.seasons_computed for r in rollup_results),
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Stale season rollup refresh skipped due to %s", type(exc).__name__)

    if include_digests:
        _enqueue_due_digests_safely(runner)


def run_poll(interval: float) -> int:
    """Continuously poll PostgreSQL jobs until SIGTERM or SIGINT."""
    runner, engine = build_runner()
    stop_event = threading.Event()
    last_maintenance = time.monotonic()

    def _handle_signal(signum: int, _frame: FrameType | None) -> None:
        logger.info("Received signal %s; shutting down worker cleanly", signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    logger.info("LoamGrid worker polling started (interval=%ss)", interval)
    try:
        while not stop_event.is_set():
            try:
                runner.reclaim_stale_jobs()
                processed_any = runner.process_next()
            except Exception as exc:  # noqa: BLE001
                logger.exception("Worker poll iteration error: %s", type(exc).__name__)
                processed_any = False

            now_mono = time.monotonic()
            if now_mono - last_maintenance >= DEFAULT_POLL_MAINTENANCE_INTERVAL_SECONDS:
                _run_maintenance_safely(runner)
                last_maintenance = now_mono

            if not processed_any:
                stop_event.wait(timeout=interval)
    finally:
        engine.dispose()  # type: ignore[attr-defined]
    logger.info("LoamGrid worker stopped")
    return 0


def run_once(max_jobs: int, max_runtime_seconds: float = DEFAULT_DRAIN_MAX_RUNTIME_SECONDS) -> int:
    """Enqueue due digests, drain eligible queued jobs within runtime cap, prune cache, and exit 0."""
    runner, engine = build_runner()
    try:
        _enqueue_due_digests_safely(runner)
        processed = runner.drain(
            max_jobs=max_jobs,
            max_runtime_seconds=max_runtime_seconds,
        )
        _run_maintenance_safely(runner, include_digests=False)
        logger.info(
            "Worker drain finished (processed=%s, max_jobs=%s, max_runtime_seconds=%s)",
            processed,
            max_jobs,
            max_runtime_seconds,
        )
    finally:
        engine.dispose()  # type: ignore[attr-defined]
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="loamgrid_worker.cli", description="LoamGrid async worker"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    poll_parser = subparsers.add_parser("poll", help="Continuously poll PostgreSQL job queue")
    poll_parser.add_argument(
        "--interval", type=float, default=2.0, help="Idle poll interval in seconds"
    )

    once_parser = subparsers.add_parser("run-once", help="Drain queued jobs and exit")
    once_parser.add_argument(
        "--drain",
        action="store_true",
        default=True,
        help="Drain available queued jobs up to --max-jobs",
    )
    once_parser.add_argument(
        "--max-jobs", type=int, default=50, help="Maximum jobs to drain per run"
    )
    once_parser.add_argument(
        "--max-runtime-seconds",
        type=float,
        default=DEFAULT_DRAIN_MAX_RUNTIME_SECONDS,
        help="Maximum wall-clock seconds before exiting cleanly",
    )

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.command == "poll":
        return run_poll(interval=args.interval)
    if args.command == "run-once":
        return run_once(
            max_jobs=args.max_jobs,
            max_runtime_seconds=args.max_runtime_seconds,
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
