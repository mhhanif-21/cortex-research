"""Durable, timezone-aware coordinator for recurring daily jobs in KEDA job_queue.

This coordinator computes upcoming execution timestamps based on user_settings
(timezone, fetch_time, reminder_time) and persists scheduled jobs in job_queue
with status='queued' and future next_attempt_at timestamps.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


DEFAULT_TIMEZONE = "Asia/Jakarta"
DEFAULT_FETCH_TIME = time(6, 0)
DEFAULT_REMINDER_TIME = time(20, 0)
INACTIVITY_LEAD_MINUTES = 15


def resolve_user_timezone(tz_name: str | None) -> ZoneInfo:
    """Safely resolve user timezone with robust fallback."""
    if not tz_name or not tz_name.strip():
        return ZoneInfo(DEFAULT_TIMEZONE)
    try:
        return ZoneInfo(tz_name.strip())
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TIMEZONE)


def calculate_next_schedule_times(
    *,
    fetch_time: time,
    reminder_time: time,
    user_timezone: str | None = None,
    now_utc: datetime | None = None,
) -> dict[str, tuple[datetime, date]]:
    """Calculate upcoming UTC next_attempt_at and target local_date for each daily job.

    Returns:
        Mapping of job_type -> (utc_next_attempt_at, local_target_date).
    """
    tz = resolve_user_timezone(user_timezone)
    current_utc = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    current_local = current_utc.astimezone(tz)
    today_local_date = current_local.date()

    # 1. inactivity_autonomous_generation: runs 15 minutes before fetch_time
    fetch_dt_today = datetime.combine(today_local_date, fetch_time, tzinfo=tz)
    inactivity_dt_today = fetch_dt_today - timedelta(minutes=INACTIVITY_LEAD_MINUTES)
    if inactivity_dt_today <= current_local:
        inactivity_target_date = today_local_date + timedelta(days=1)
        fetch_dt_target = datetime.combine(inactivity_target_date, fetch_time, tzinfo=tz)
        inactivity_target_dt = fetch_dt_target - timedelta(minutes=INACTIVITY_LEAD_MINUTES)
    else:
        inactivity_target_date = today_local_date
        inactivity_target_dt = inactivity_dt_today

    # 2. daily_fetch: runs at fetch_time
    if fetch_dt_today <= current_local:
        fetch_target_date = today_local_date + timedelta(days=1)
        fetch_target_dt = datetime.combine(fetch_target_date, fetch_time, tzinfo=tz)
    else:
        fetch_target_date = today_local_date
        fetch_target_dt = fetch_dt_today

    # 3. daily_reminder: runs at reminder_time
    reminder_dt_today = datetime.combine(today_local_date, reminder_time, tzinfo=tz)
    if reminder_dt_today <= current_local:
        reminder_target_date = today_local_date + timedelta(days=1)
        reminder_target_dt = datetime.combine(reminder_target_date, reminder_time, tzinfo=tz)
    else:
        reminder_target_date = today_local_date
        reminder_target_dt = reminder_dt_today

    return {
        "inactivity_autonomous_generation": (
            inactivity_target_dt.astimezone(timezone.utc),
            inactivity_target_date,
        ),
        "daily_fetch": (
            fetch_target_dt.astimezone(timezone.utc),
            fetch_target_date,
        ),
        "daily_reminder": (
            reminder_target_dt.astimezone(timezone.utc),
            reminder_target_date,
        ),
    }


async def sync_user_schedules(
    conn: Any,
    tenant_id: UUID,
    user_id: UUID,
    *,
    now_utc: datetime | None = None,
) -> list[UUID]:
    """Ensure upcoming daily jobs exist in job_queue for this user.

    Uses parameterized ON CONFLICT to update future next_attempt_at if still queued.
    """
    row = await conn.fetchrow(
        """
        SELECT timezone, fetch_time, reminder_time
        FROM user_settings
        WHERE tenant_id = $1 AND user_id = $2
        """,
        tenant_id,
        user_id,
    )
    if row is None:
        return []

    fetch_time = row["fetch_time"] or DEFAULT_FETCH_TIME
    reminder_time = row["reminder_time"] or DEFAULT_REMINDER_TIME
    tz_name = row["timezone"] or DEFAULT_TIMEZONE

    schedules = calculate_next_schedule_times(
        fetch_time=fetch_time,
        reminder_time=reminder_time,
        user_timezone=tz_name,
        now_utc=now_utc,
    )

    enqueued_job_ids: list[UUID] = []
    correlation_id = uuid4()

    for job_type, (next_attempt_utc, target_date) in schedules.items():
        job_id = uuid4()
        business_key = f"{job_type}:{target_date.isoformat()}"
        idempotency_key = "v1"
        contract_version = "f134.v1"
        payload_ref = f"postgres://{job_type}/{target_date.isoformat()}"

        # Insert or update next_attempt_at if the job is still queued
        persisted = await conn.fetchrow(
            """
            INSERT INTO job_queue (
                job_id, tenant_id, user_id, job_type, business_key, idempotency_key,
                payload_ref, contract_version, status, priority, next_attempt_at,
                correlation_id, created_at, updated_at, version
            ) VALUES (
                $1, $2, $3, $4, $5, $6, $7, $8, 'queued', 0, $9, $10, now(), now(), 1
            )
            ON CONFLICT (user_id, job_type, business_key, idempotency_key)
            DO UPDATE SET
                next_attempt_at = EXCLUDED.next_attempt_at,
                updated_at = now(),
                version = job_queue.version + 1
            WHERE job_queue.status = 'queued'
            RETURNING job_id
            """,
            job_id,
            tenant_id,
            user_id,
            job_type,
            business_key,
            idempotency_key,
            payload_ref,
            contract_version,
            next_attempt_utc,
            correlation_id,
        )
        if persisted is not None:
            enqueued_job_ids.append(UUID(str(persisted["job_id"])))

    return enqueued_job_ids


async def reconcile_all_active_schedules(pool: Any) -> int:
    """Scans all user_settings in the database and seeds missing daily jobs."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT tenant_id, user_id FROM user_settings"
        )
        count = 0
        for row in rows:
            tenant_id = UUID(str(row["tenant_id"]))
            user_id = UUID(str(row["user_id"]))
            async with conn.transaction():
                await sync_user_schedules(conn, tenant_id, user_id)
            count += 1
        return count
