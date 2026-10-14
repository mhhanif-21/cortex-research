"""Titik masuk perintah terbatas untuk job compute worker."""

from __future__ import annotations

import asyncio
import logging
import os
import uuid

from contracts.runtime_guard import (
    ProductionBindingConfigurationError,
    validate_production_binding,
)
from compute_worker.app import get_job_router
from compute_worker.repository.job_repository import WorkerJobRepository
from compute_worker.repository.database_pool import create_worker_pool
from compute_worker.service.lease_manager import LeaseManager
from compute_worker.service.schedule_reconciler import reconcile_active_schedules
from compute_worker.service.structured_logging import StructuredJsonHandler

LOGGER = logging.getLogger(__name__)
DEFAULT_MAX_WAKE_JOBS = 5
MAX_ALLOWED_WAKE_JOBS = 100


def validate_worker_runtime_configuration() -> None:
    """Fail closed when production selects a test provider or repository.

    The Worker keeps test doubles injectable through the router in test mode.
    Production requires explicit non-test identifiers before opening its pool.
    """

    mode = os.getenv("WORKER_RUNTIME_MODE", "local")
    try:
        validate_production_binding(
            runtime_mode=mode,
            binding_name="WORKER_REPOSITORY_BINDING",
            binding_value=os.getenv("WORKER_REPOSITORY_BINDING", ""),
        )
        validate_production_binding(
            runtime_mode=mode,
            binding_name="PROVIDER_MODE",
            binding_value=os.getenv("PROVIDER_MODE", ""),
        )
    except ProductionBindingConfigurationError as exc:
        raise RuntimeError(str(exc)) from exc
    if mode.strip().casefold() == "production":
        bindings = {
            value.strip().casefold()
            for value in os.getenv("WORKER_REPOSITORY_BINDING", "").split(",")
            if value.strip()
        }
        if "asyncpg-job-queue-daily-discovery" not in bindings:
            raise RuntimeError(
                "production daily discovery requires asyncpg-job-queue-daily-discovery"
            )
        if os.getenv("PROVIDER_MODE", "").strip().casefold() != "gemini":
            raise RuntimeError("production daily discovery requires PROVIDER_MODE=gemini")
        capabilities = {
            value.strip().casefold()
            for value in os.getenv("WORKER_ENABLED_CAPABILITIES", "").split(",")
            if value.strip()
        }
        if "asyncpg-v2-report-private-assets" not in bindings:
            raise RuntimeError("production v2 reports require asyncpg-v2-report-private-assets")
        if "asyncpg-personalization-inference" not in bindings:
            raise RuntimeError("production personalization requires asyncpg-personalization-inference")
        if capabilities != {
            "daily-discovery", "inactivity-autonomous-generation", "personalization-inference",
            "report-v2-private-assets",
        }:
            raise RuntimeError(
                "production worker must explicitly enable durable daily, inactivity, personalization, and v2 asset capabilities"
            )
        if not os.getenv("SUPABASE_URL", "").strip() or not os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip():
            raise RuntimeError("production v2 reports require private Supabase Storage credentials")


def read_max_wake_jobs() -> int:
    """Read and validate the bounded batch size from the runtime environment.

    Returns:
        A non-negative batch size no greater than the safety ceiling.

    Raises:
        ValueError: If ``MAX_WAKE_JOBS`` is not an integer or exceeds the
            bounded worker safety ceiling.
    """

    raw_value = os.getenv("MAX_WAKE_JOBS", str(DEFAULT_MAX_WAKE_JOBS))
    try:
        max_jobs = int(raw_value)
    except ValueError as exc:
        raise ValueError("MAX_WAKE_JOBS must be an integer") from exc

    if not 0 <= max_jobs <= MAX_ALLOWED_WAKE_JOBS:
        raise ValueError(
            f"MAX_WAKE_JOBS must be between 0 and {MAX_ALLOWED_WAKE_JOBS}"
        )
    return max_jobs


async def run_once() -> int:
    """Run one bounded worker batch and close the database pool.

    Returns:
        Number of jobs processed by the bounded invocation.

    Raises:
        RuntimeError: If the database connection string is absent.
        ValueError: If the configured batch size is outside the safety bound.
    """

    validate_worker_runtime_configuration()
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL environment variable is not set")

    max_jobs = read_max_wake_jobs()
    worker_id = os.getenv("WORKER_ID", "").strip() or f"worker-{uuid.uuid4()}"
    pool = await create_worker_pool(database_url)

    try:
        await reconcile_active_schedules(pool)
        repository = WorkerJobRepository(pool)
        async def pool_provider():
            return pool

        router = get_job_router(pool_provider=pool_provider, worker_id=worker_id)
        lease_manager = LeaseManager(
            repository,
            router,
            worker_id,
            report_notifier=getattr(router, "report_notifier", None),
        )
        return await lease_manager.execute_bounded_loop(max_jobs=max_jobs)
    finally:
        await pool.close()


async def run_daemon(poll_interval: int = 15) -> None:
    """Continuously poll and execute queued jobs for local development."""
    LOGGER.info("Starting Worker in daemon mode (poll interval: %ds)...", poll_interval)
    while True:
        try:
            processed = await run_once()
            if processed > 0:
                LOGGER.info("Daemon processed %d jobs.", processed)
        except Exception as exc:
            LOGGER.error("Daemon cycle encountered error: %s", exc)
        await asyncio.sleep(poll_interval)


def configure_logging() -> None:
    """Menyiapkan logging JSON worker dan meredam log URL pustaka HTTP."""

    root_logger = logging.getLogger()
    level_name = os.getenv("LOG_LEVEL", "INFO").strip().upper()
    root_logger.setLevel(getattr(logging, level_name, logging.INFO))
    if not any(isinstance(handler, StructuredJsonHandler) for handler in root_logger.handlers):
        root_logger.addHandler(StructuredJsonHandler())
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def main() -> None:
    """Execute one bounded Job invocation or loop continuously in daemon mode."""

    configure_logging()
    daemon_mode = os.getenv("WORKER_DAEMON_MODE", "").strip().casefold() in {"true", "1", "yes"}
    if daemon_mode:
        poll_interval = int(os.getenv("WORKER_POLL_INTERVAL", "15"))
        try:
            asyncio.run(run_daemon(poll_interval))
        except (KeyboardInterrupt, SystemExit):
            LOGGER.info("Worker daemon stopped.")
    else:
        processed_count = asyncio.run(run_once())
        LOGGER.info("Worker Job invocation completed", extra={"processed_count": processed_count})


if __name__ == "__main__":
    main()
