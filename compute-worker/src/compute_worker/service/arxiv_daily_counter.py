"""Handler penghitung arXiv harian dengan persistensi per jam dan penghentian scope nonaktif."""

from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from contracts.arxiv_count_scheduling import (
    load_active_arxiv_scope, lock_arxiv_count_scope, sync_arxiv_count_schedule,
)
from contracts.daily_scheduling import resolve_user_timezone
from compute_worker.domain.arxiv import ArxivError, ArxivMalformedDataError
from compute_worker.domain.job import Job, JobExecutionResult, JobOutcome
from compute_worker.domain.router import JobContext, JobHandler
from compute_worker.integration.arxiv_daily_count_adapter import ArxivDailyCountAdapter
from compute_worker.repository.job_enqueue import enqueue_job


class ArxivDailyCountJobHandler(JobHandler):
    """Menyimpan hasil provider nyata hanya setelah kueri unik berhasil dan scope tetap aktif."""

    def __init__(
        self, pool_provider: Callable, *, adapter: Any | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        """Mengikat pool lazy dan adapter penghitung dengan jam yang dapat diuji."""
        self._pool_provider = pool_provider
        self._adapter = adapter or ArxivDailyCountAdapter()
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    async def handle(self, job: Job, context: JobContext) -> JobOutcome | JobExecutionResult:
        """Merefresh hari lokal terkini sekali per jam lalu menyemai refresh berikutnya."""
        pool = await self._pool_provider()
        upstream_error: ArxivError | None = None
        async with pool.acquire() as connection:
            async with connection.transaction():
                # Lock scope menyerialkan retry dan job jam berbeda tanpa menggandakan panggilan provider.
                await lock_arxiv_count_scope(connection, job.tenant_id, job.user_id)
                current = self._clock().astimezone(timezone.utc)
                hour = current.replace(minute=0, second=0, microsecond=0)
                scope = await load_active_arxiv_scope(connection, job.tenant_id, job.user_id)
                if scope is None:
                    await sync_arxiv_count_schedule(
                        connection, job.tenant_id, job.user_id, enqueue=enqueue_job, now_utc=current,
                    )
                    return JobOutcome.CANCELLED
                tz_name, codes = scope
                local_date = current.astimezone(resolve_user_timezone(tz_name)).date()
                latest = await connection.fetchrow(
                    "SELECT refresh_hour, timezone, category_codes FROM arxiv_daily_counts "
                    "WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3",
                    job.tenant_id, job.user_id, local_date,
                )
                fresh = latest is not None and latest["refresh_hour"] >= hour and (
                    latest["timezone"] == tz_name and tuple(latest["category_codes"]) == codes
                )
                if not fresh:
                    try:
                        count = await self._adapter.count_today(codes, local_date, tz_name)
                        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                            raise ArxivMalformedDataError("Arxiv count must be a non-negative integer")
                    except ArxivError as error:
                        upstream_error = error
                    else:
                        active_scope = await load_active_arxiv_scope(connection, job.tenant_id, job.user_id)
                        if active_scope != scope:
                            await sync_arxiv_count_schedule(
                                connection, job.tenant_id, job.user_id, enqueue=enqueue_job, now_utc=current,
                            )
                            return JobOutcome.CANCELLED
                        finished = self._clock().astimezone(timezone.utc)
                        await connection.execute(
                            """
                            INSERT INTO arxiv_daily_counts
                                (tenant_id,user_id,local_date,count,updated_at,timezone,category_codes,refresh_hour)
                            VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
                            ON CONFLICT (tenant_id,user_id,local_date) DO UPDATE SET
                                count=EXCLUDED.count,updated_at=EXCLUDED.updated_at,
                                timezone=EXCLUDED.timezone,category_codes=EXCLUDED.category_codes,
                                refresh_hour=EXCLUDED.refresh_hour
                            WHERE arxiv_daily_counts.refresh_hour <= EXCLUDED.refresh_hour
                            """,
                            job.tenant_id, job.user_id, local_date, count, finished, tz_name, list(codes),
                            finished.replace(minute=0, second=0, microsecond=0),
                        )
                finished = self._clock().astimezone(timezone.utc)
                same_day = finished.astimezone(resolve_user_timezone(tz_name)).date() == local_date
                await sync_arxiv_count_schedule(
                    connection, job.tenant_id, job.user_id, enqueue=enqueue_job,
                    now_utc=finished, next_hour=same_day,
                )
        if upstream_error is not None:
            if upstream_error.retryable:
                return JobExecutionResult.retryable_failure(
                    "arxiv_daily_count_upstream",
                    next_attempt_at=finished.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1),
                )
            return JobExecutionResult.terminal_failure("arxiv_daily_count_invalid_response")
        return JobOutcome.SUCCEEDED
