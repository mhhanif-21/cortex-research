"""Reconciles upcoming daily jobs into job_queue for all active users.

Ensures that if the worker wakes up (via KEDA or deployment) and any active user
is missing upcoming 'inactivity_autonomous_generation', 'daily_fetch', or
'daily_reminder' rows, those rows are immediately scheduled with the proper
future next_attempt_at in the user's timezone.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

LOGGER = logging.getLogger(__name__)

DEFAULT_TIMEZONE = "Asia/Jakarta"
DEFAULT_FETCH_TIME = time(6, 0)
DEFAULT_REMINDER_TIME = time(20, 0)
INACTIVITY_LEAD_MINUTES = 15


def _resolve_tz(tz_name: str | None) -> ZoneInfo:
    if not tz_name or not tz_name.strip():
        return ZoneInfo(DEFAULT_TIMEZONE)
    try:
        return ZoneInfo(tz_name.strip())
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TIMEZONE)


async def reconcile_active_schedules(pool: Any, *, now_utc: datetime | None = None) -> int:
    """Ensure upcoming daily jobs exist in job_queue for all configured users."""
    current_utc = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT tenant_id, user_id, timezone, fetch_time, reminder_time FROM user_settings"
        )
        if not rows:
            return 0

        synced = 0
        for row in rows:
            tenant_id = UUID(str(row["tenant_id"]))
            user_id = UUID(str(row["user_id"]))
            tz = _resolve_tz(row["timezone"])
            fetch_time = row["fetch_time"] or DEFAULT_FETCH_TIME
            reminder_time = row["reminder_time"] or DEFAULT_REMINDER_TIME

            current_local = current_utc.astimezone(tz)
            today_local_date = current_local.date()

            # 1. Inactivity calculation
            fetch_today = datetime.combine(today_local_date, fetch_time, tzinfo=tz)
            inactivity_today = fetch_today - timedelta(minutes=INACTIVITY_LEAD_MINUTES)
            if inactivity_today <= current_local:
                inactivity_date = today_local_date + timedelta(days=1)
                inactivity_dt = datetime.combine(inactivity_date, fetch_time, tzinfo=tz) - timedelta(minutes=INACTIVITY_LEAD_MINUTES)
            else:
                inactivity_date = today_local_date
                inactivity_dt = inactivity_today

            # 2. Daily Fetch calculation
            if fetch_today <= current_local:
                fetch_date = today_local_date + timedelta(days=1)
                fetch_dt = datetime.combine(fetch_date, fetch_time, tzinfo=tz)
            else:
                fetch_date = today_local_date
                fetch_dt = fetch_today

            # 3. Daily Reminder calculation
            reminder_today = datetime.combine(today_local_date, reminder_time, tzinfo=tz)
            if reminder_today <= current_local:
                reminder_date = today_local_date + timedelta(days=1)
                reminder_dt = datetime.combine(reminder_date, reminder_time, tzinfo=tz)
            else:
                reminder_date = today_local_date
                reminder_dt = reminder_today

            schedule_map = {
                "inactivity_autonomous_generation": (inactivity_dt.astimezone(timezone.utc), inactivity_date),
                "daily_fetch": (fetch_dt.astimezone(timezone.utc), fetch_date),
                "daily_reminder": (reminder_dt.astimezone(timezone.utc), reminder_date),
            }

            correlation_id = uuid4()
            for job_type, (next_attempt, target_date) in schedule_map.items():
                await conn.execute(
                    """
                    INSERT INTO job_queue (
                        job_id, tenant_id, user_id, job_type, business_key, idempotency_key,
                        payload_ref, contract_version, status, priority, next_attempt_at,
                        correlation_id, created_at, updated_at, version
                    ) VALUES (
                        $1, $2, $3, $4, $5, 'v1',
                        $6, 'f134.v1', 'queued', 0, $7,
                        $8, now(), now(), 1
                    )
                    ON CONFLICT (user_id, job_type, business_key, idempotency_key)
                    DO UPDATE SET
                        next_attempt_at = EXCLUDED.next_attempt_at,
                        updated_at = now(),
                        version = job_queue.version + 1
                    WHERE job_queue.status = 'queued'
                    """,
                    uuid4(),
                    tenant_id,
                    user_id,
                    job_type,
                    f"{job_type}:{target_date.isoformat()}",
                    f"postgres://{job_type}/{target_date.isoformat()}",
                    next_attempt,
                    correlation_id,
                )
            synced += 1

        return synced


__all__ = ["reconcile_active_schedules"]
