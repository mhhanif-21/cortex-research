"""Handler antrean untuk job daily_reminder."""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, time, timedelta, timezone
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from compute_worker.domain.job import Job, JobOutcome
from compute_worker.domain.router import JobContext, JobHandler
from compute_worker.repository.job_enqueue import enqueue_job
from compute_worker.repository.notification_writer import insert_notification

LOGGER = logging.getLogger(__name__)

DEFAULT_TIMEZONE = "Asia/Jakarta"
DEFAULT_REMINDER_TIME = time(20, 0)


def _resolve_user_timezone(tz_name: str | None) -> ZoneInfo:
    """Memilih zona waktu akun yang tervalidasi untuk jadwal pengingat."""
    if not tz_name or not tz_name.strip():
        return ZoneInfo(DEFAULT_TIMEZONE)
    try:
        return ZoneInfo(tz_name.strip())
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TIMEZONE)


class DailyReminderJobHandler(JobHandler):
    """Handles daily_reminder evaluation, notification persistence, and rescheduling."""

    def __init__(self, pool_provider: Callable[[], Awaitable[Any]]) -> None:
        """Mengikat pool_provider untuk operasi DailyReminderJobHandler."""
        self._pool_provider = pool_provider

    async def handle(self, job: Job, context: JobContext) -> JobOutcome:
        """Menangani job pengingat harian berdasarkan jadwal pengguna."""
        pool = await self._pool_provider()
        async with pool.acquire() as conn:
            # 1. Resolve user's timezone and reminder schedule
            settings_row = await conn.fetchrow(
                """
                SELECT timezone, reminder_time
                FROM user_settings
                WHERE tenant_id = $1 AND user_id = $2
                """,
                job.tenant_id,
                job.user_id,
            )

            tz_name = settings_row["timezone"] if settings_row else DEFAULT_TIMEZONE
            reminder_time = (
                settings_row["reminder_time"]
                if settings_row and settings_row["reminder_time"] is not None
                else DEFAULT_REMINDER_TIME
            )
            tz = _resolve_user_timezone(tz_name)

            local_now = datetime.now(timezone.utc).astimezone(tz)
            local_date = local_now.date()

            async with conn.transaction():
                # 2. Check today's daily_lists
                daily_list = await conn.fetchrow(
                    """
                    SELECT id FROM daily_lists
                    WHERE tenant_id = $1 AND user_id = $2 AND local_date = $3
                    """,
                    job.tenant_id,
                    job.user_id,
                    local_date,
                )

                untriaged_count = 0
                if daily_list is not None:
                    untriaged_count = await conn.fetchval(
                        """
                        SELECT count(*)
                        FROM daily_list_items
                        WHERE daily_list_id = $1 AND tenant_id = $2 AND user_id = $3
                          AND triage_state = 'offered'
                        """,
                        daily_list["id"],
                        job.tenant_id,
                        job.user_id,
                    ) or 0

                # 3. Decision: Send notification or Cancel (UC-009 A1)
                now_utc = datetime.now(timezone.utc)
                if untriaged_count > 0:
                    body_text = f"Masih ada {untriaged_count} paper harian yang belum Anda tinjau hari ini."
                    deep_link = f"/daily-lists/{local_date.isoformat()}"
                    notif_id = await insert_notification(
                        conn,
                        tenant_id=job.tenant_id,
                        user_id=job.user_id,
                        event_type="daily_reminder",
                        title="Pengingat Triase Paper",
                        body=body_text,
                        deep_link=deep_link,
                        correlation_id=job.correlation_id,
                        created_at=now_utc,
                    )
                    await conn.execute(
                        """
                        INSERT INTO audit_log (
                            id, tenant_id, user_id, event_type, entity_type,
                            entity_id, reason, metadata, correlation_id, created_at, updated_at
                        ) VALUES (
                            $1, $2, $3, 'daily_reminder_sent', 'notification',
                            $4, 'untriaged papers remaining', $5::jsonb, $6, $7, $7
                        )
                        """,
                        uuid4(),
                        job.tenant_id,
                        job.user_id,
                        str(notif_id),
                        json.dumps({"untriaged_count": untriaged_count, "local_date": local_date.isoformat()}),
                        job.correlation_id,
                        now_utc,
                    )
                    LOGGER.info(
                        "Daily reminder sent",
                        extra={"user_id": str(job.user_id), "untriaged_count": untriaged_count},
                    )
                else:
                    await conn.execute(
                        """
                        INSERT INTO audit_log (
                            id, tenant_id, user_id, event_type, entity_type,
                            entity_id, reason, metadata, correlation_id, created_at, updated_at
                        ) VALUES (
                            $1, $2, $3, 'daily_reminder_cancelled', 'daily_list',
                            $4, 'all papers already triaged or no list for today', $5::jsonb, $6, $7, $7
                        )
                        """,
                        uuid4(),
                        job.tenant_id,
                        job.user_id,
                        str(daily_list["id"]) if daily_list else "none",
                        json.dumps({"local_date": local_date.isoformat()}),
                        job.correlation_id,
                        now_utc,
                    )
                    LOGGER.info(
                        "Daily reminder cancelled (UC-009 A1: all triaged)",
                        extra={"user_id": str(job.user_id), "local_date": local_date.isoformat()},
                    )

                # 4. Self-perpetuating schedule: enqueue tomorrow's daily_reminder
                tomorrow_date = local_date + timedelta(days=1)
                tomorrow_local_dt = datetime.combine(tomorrow_date, reminder_time, tzinfo=tz)
                tomorrow_utc_dt = tomorrow_local_dt.astimezone(timezone.utc)

                await enqueue_job(
                    conn,
                    tenant_id=job.tenant_id,
                    user_id=job.user_id,
                    job_type="daily_reminder",
                    business_key=f"daily_reminder:{tomorrow_date.isoformat()}",
                    payload_ref=f"postgres://daily_reminder/{tomorrow_date.isoformat()}",
                    next_attempt_at=tomorrow_utc_dt,
                    correlation_id=job.correlation_id,
                    conflict="reschedule",
                )

        return JobOutcome.SUCCEEDED


__all__ = ["DailyReminderJobHandler"]
