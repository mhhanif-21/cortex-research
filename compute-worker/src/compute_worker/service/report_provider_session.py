"""Lifecycle sumber dan snapshot provider bersama untuk seluruh format laporan."""

from contextlib import asynccontextmanager

from compute_worker.service.attempt_budget import remaining_work_seconds, ReportAttemptExpired


@asynccontextmanager
async def report_provider_session(loader, provider, job, context):
    """Memuat sumber sekali dan selalu melepas snapshot setelah prepare dimulai."""
    try:
        source = await loader.load(job)
    except TimeoutError as exc:
        raise ReportAttemptExpired("report source loading timed out") from exc
    if remaining_work_seconds(context) <= 0:
        raise ReportAttemptExpired("report attempt deadline elapsed during source loading")
    try:
        if hasattr(provider, "prepare_job"):
            await provider.prepare_job(job)
        yield source
    finally:
        if hasattr(provider, "release_job"):
            provider.release_job(job)
