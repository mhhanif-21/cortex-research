"""Handler penghitung arXiv harian dengan persistensi per jam dan penghentian scope nonaktif."""

import json
import logging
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
        """Menyimpan batch sumber terbaru ke cache hari lokal dan menjadwalkan refresh berikutnya."""
        pool = await self._pool_provider()
        if callable(getattr(type(self._adapter), 'count_group_announcements', None)):
            from compute_worker.service.arxiv_group_snapshot import refresh_group_snapshot
            async with pool.acquire() as connection:
                active = await load_active_arxiv_scope(connection, job.tenant_id, job.user_id)
            if active is not None:
                try:
                    await refresh_group_snapshot(pool, self._adapter, self._clock)
                except ArxivError:
                    logging.getLogger(__name__).warning('Arxiv global counts unavailable; retaining last snapshot')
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
                    "SELECT refresh_hour, timezone, category_codes, data_status, last_success_at FROM arxiv_daily_counts "
                    "WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3",
                    job.tenant_id, job.user_id, local_date,
                )
                fresh = latest is not None and latest["refresh_hour"] >= hour and (
                    latest["timezone"] == tz_name and tuple(latest["category_codes"]) == codes
                    and latest["data_status"] in {"fresh", "no_announcement"}
                )
                if not fresh:
                    try:
                        batch = await self._adapter.count_announcements(codes)
                        if not batch.is_complete or batch.data_status not in {"fresh", "no_announcement"}:
                            raise ArxivMalformedDataError("Arxiv announcement batch is incomplete")
                        if isinstance(batch.total_unique, bool) or not isinstance(batch.total_unique, int) or batch.total_unique < 0:
                            raise ArxivMalformedDataError("Arxiv total must be a non-negative integer")
                        if set(batch.category_counts) != set(codes) or any(
                            isinstance(value, bool) or not isinstance(value, int) or value < 0
                            for value in batch.category_counts.values()
                        ):
                            raise ArxivMalformedDataError("Arxiv category counts are invalid")
                        expected_status = "fresh" if batch.total_unique else "no_announcement"
                        if batch.data_status != expected_status:
                            raise ArxivMalformedDataError("Arxiv announcement status does not match its count")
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
                                (tenant_id,user_id,local_date,count,updated_at,timezone,category_codes,refresh_hour,
                                 announcement_date,source_timezone,category_counts,data_status,last_success_at)
                            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11::jsonb,$12,$13)
                            ON CONFLICT (tenant_id,user_id,local_date) DO UPDATE SET
                                count=EXCLUDED.count,updated_at=EXCLUDED.updated_at,
                                timezone=EXCLUDED.timezone,category_codes=EXCLUDED.category_codes,
                                refresh_hour=EXCLUDED.refresh_hour,announcement_date=EXCLUDED.announcement_date,
                                source_timezone=EXCLUDED.source_timezone,category_counts=EXCLUDED.category_counts,
                                data_status=EXCLUDED.data_status,last_success_at=EXCLUDED.last_success_at
                            WHERE arxiv_daily_counts.refresh_hour <= EXCLUDED.refresh_hour
                            """,
                            job.tenant_id, job.user_id, local_date, batch.total_unique, finished, tz_name,
                            list(codes), finished.replace(minute=0, second=0, microsecond=0),
                            batch.announcement_date, batch.source_timezone,
                            json.dumps(batch.category_counts, sort_keys=True),
                            batch.data_status, finished,
                        )
                if upstream_error is not None:
                    state = "stale" if latest is not None and latest["last_success_at"] is not None else "unavailable"
                    await connection.execute(
                        "UPDATE arxiv_daily_counts SET data_status=$4, updated_at=$5 "
                        "WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3",
                        job.tenant_id, job.user_id, local_date, state, self._clock().astimezone(timezone.utc),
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
