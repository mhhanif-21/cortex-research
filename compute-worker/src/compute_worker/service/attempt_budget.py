"""Anggaran tunggal attempt dan invocation dengan cadangan penutupan lease."""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timezone
from functools import wraps

from compute_worker.domain.job import JobExecutionResult
from compute_worker.repository.job_retry_policy import get_attempt_timeout_minutes

FINALIZATION_SECONDS = 30
SHUTDOWN_SECONDS = 30


class ReportAttemptExpired(RuntimeError):
    """Sumber selesai setelah jendela kerja attempt tanpa waktu untuk tahap provider."""


def invocation_seconds() -> int:
    """Memastikan invocation cukup untuk satu attempt penuh dan penutupan resource."""
    value = int(os.getenv("WORKER_INVOCATION_TIMEOUT_SECONDS", "2100"))
    if value < get_attempt_timeout_minutes() * 60 + SHUTDOWN_SECONDS:
        raise ValueError("worker invocation must cover one attempt and shutdown reserve")
    return value


def remaining_work_seconds(context) -> float:
    """Menghitung sisa attempt dari deadline absolut tanpa mereset timer per tahap."""
    return max(0.0, (context.deadline - datetime.now(timezone.utc)).total_seconds() - FINALIZATION_SECONDS)


def bounded_report_attempt(handle):
    """Membatasi source, prepare, graph, serta publikasi dengan deadline yang sama."""
    @wraps(handle)
    async def execute(self, job, context):
        """Membatalkan attempt terlambat sebelum worker menutup hasilnya secara atomik."""
        try:
            remaining = remaining_work_seconds(context)
            if remaining <= 0:
                return JobExecutionResult.retryable_failure("DEADLINE_EXCEEDED")
            async with asyncio.timeout(remaining):
                return await handle(self, job, context)
        except (TimeoutError, ReportAttemptExpired):
            return JobExecutionResult.retryable_failure("DEADLINE_EXCEEDED")
    return execute
