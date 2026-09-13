"""Queue handler for the daily_reminder job (UC-009).

Evaluates whether untriaged papers remain on the user's Today list at the
configured reminder_time. If untriaged papers exist, emits a daily_reminder
in-app notification. If all papers are triaged, cleanly cancels the notification
per UC-009 Alternative Flow A1. Always schedules tomorrow's reminder occurrence.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from compute_worker.domain.job import Job, JobOutcome
from compute_worker.domain.router import JobContext, JobHandler

LOGGER = logging.getLogger(__name__)

DEFAULT_TIMEZONE = "Asia/Jakarta"
DEFAULT_REMINDER_TIME = time(20, 0)


def _resolve_user_timezone(tz_name: str | None) -> ZoneInfo:
    if not tz_name or not tz_name.strip():
        return ZoneInfo(DEFAULT_TIMEZONE)
    try:
        return ZoneInfo(tz_name.strip())
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TIMEZONE)


class DailyReminderJobHandler(JobHandler):
    """Handles daily_reminder evaluation, notification persistence, and rescheduling."""

    def __init__(self, pool_provider: Callable[[], Awaitable[Any]]) -> None:
        self._pool_provider = pool_provider

    async def handle(self, job: Job, context: JobContext) -> JobOutcome:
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
                    notif_id = uuid4()
                    body_text = f"Masih ada {untriaged_count} paper harian yang belum Anda tinjau hari ini."
                    deep_link = f"/daily-lists/{local_date.isoformat()}"
                    await conn.execute(
                        """
                        INSERT INTO notifications (
                            id, tenant_id, user_id, event_type, title, body,
                            deep_link, correlation_id, created_at, updated_at, version
                        ) VALUES (
                            $1, $2, $3, 'daily_reminder', 'Pengingat Triase Paper', $4,
                            $5, $6, $7, $7, 1
                        )
                        """,
                        notif_id,
                        job.tenant_id,
                        job.user_id,
                        body_text,
                        deep_link,
                        job.correlation_id,
                        now_utc,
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

                await conn.execute(
                    """
                    INSERT INTO job_queue (
                        job_id, tenant_id, user_id, job_type, business_key, idempotency_key,
                        payload_ref, contract_version, status, priority, next_attempt_at,
                        correlation_id, created_at, updated_at, version
                    ) VALUES (
                        $1, $2, $3, 'daily_reminder', $4, 'v1',
                        $5, 'f134.v1', 'queued', 0, $6,
                        $7, now(), now(), 1
                    )
                    ON CONFLICT (user_id, job_type, business_key, idempotency_key)
                    DO UPDATE SET
                        next_attempt_at = EXCLUDED.next_attempt_at,
                        updated_at = now(),
                        version = job_queue.version + 1
                    WHERE job_queue.status = 'queued'
                    """,
                    uuid4(),
                    job.tenant_id,
                    job.user_id,
                    f"daily_reminder:{tomorrow_date.isoformat()}",
                    f"postgres://daily_reminder/{tomorrow_date.isoformat()}",
                    tomorrow_utc_dt,
                    job.correlation_id,
                )

        return JobOutcome.SUCCEEDED


__all__ = ["DailyReminderJobHandler"]
