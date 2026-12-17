# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import argparse
import logging
import signal
import threading
from types import FrameType

from loamgrid_core.adapters.storage import create_storage_adapter
from loamgrid_core.config import get_settings
from loamgrid_core.db import create_db_engine, create_session_factory
from loamgrid_worker.runner import JobRunner, WorkerContext

logger = logging.getLogger("loamgrid_worker")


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


def run_poll(interval: float) -> int:
    """Continuously poll PostgreSQL jobs until SIGTERM or SIGINT."""
    runner, engine = build_runner()
    stop_event = threading.Event()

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

            if not processed_any:
                stop_event.wait(timeout=interval)
    finally:
        engine.dispose()  # type: ignore[attr-defined]
    logger.info("LoamGrid worker stopped")
    return 0


def run_once(max_jobs: int) -> int:
    """Drain currently eligible queued jobs and exit 0."""
    runner, engine = build_runner()
    try:
        processed = runner.drain(max_jobs=max_jobs)
        logger.info("Worker drain finished (processed=%s, max_jobs=%s)", processed, max_jobs)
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

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.command == "poll":
        return run_poll(interval=args.interval)
    if args.command == "run-once":
        return run_once(max_jobs=args.max_jobs)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
