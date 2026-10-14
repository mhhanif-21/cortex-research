"""Koordinator jadwal harian durable dan sadar zona waktu pada tabel job_queue.

Modul ini menghitung jadwal berikutnya dari user_settings (timezone, fetch_time,
reminder_time) lalu mempersistensinya sebagai job queued via repository enqueue
kanonik. Perhitungan jadwal berasal dari contracts.daily_scheduling.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from contracts.daily_scheduling import (
    DEFAULT_FETCH_TIME,
    DEFAULT_REMINDER_TIME,
    DEFAULT_TIMEZONE,
    calculate_next_schedule_times,
    resolve_user_timezone,
)
from core_service.domain.job_queue_enqueue import enqueue_job
from contracts.arxiv_count_scheduling import sync_arxiv_count_schedule


async def sync_user_schedules(
    conn: Any,
    tenant_id: UUID,
    user_id: UUID,
    *,
    now_utc: datetime | None = None,
) -> list[UUID]:
    """Memastikan jadwal harian mendatang ada di job_queue untuk pengguna ini.

    Memakai ON CONFLICT berparameter untuk memperbarui next_attempt_at selama
    job masih berstatus queued.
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

    await sync_arxiv_count_schedule(
        conn, tenant_id, user_id, enqueue=enqueue_job, now_utc=now_utc,
    )

    fetch_time = row["fetch_time"] or DEFAULT_FETCH_TIME
    reminder_time = row["reminder_time"] or DEFAULT_REMINDER_TIME
    tz_name = row["timezone"] or DEFAULT_TIMEZONE

    schedules = calculate_next_schedule_times(
        fetch_time=fetch_time,
        reminder_time=reminder_time,
        user_timezone=tz_name,
        now_utc=now_utc,
    )

    tz = resolve_user_timezone(tz_name)
    current_utc = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)

    enqueued_job_ids: list[UUID] = []
    correlation_id = uuid4()

    for job_type, (next_attempt_utc, target_date) in schedules.items():
        business_key = f"{job_type}:{target_date.isoformat()}"
        payload_ref = f"postgres://{job_type}/{target_date.isoformat()}"

        # Buang job mendatang kedaluwarsa dengan tanggal target berbeda.
        await conn.execute(
            """
            DELETE FROM job_queue
            WHERE tenant_id = $1 AND user_id = $2 AND job_type = $3
              AND status = 'queued' AND business_key <> $4
              AND next_attempt_at > $5
            """,
            tenant_id,
            user_id,
            job_type,
            business_key,
            current_utc,
        )

        persisted = await enqueue_job(
            conn,
            tenant_id=tenant_id,
            user_id=user_id,
            job_type=job_type,
            business_key=business_key,
            payload_ref=payload_ref,
            next_attempt_at=next_attempt_utc,
            correlation_id=correlation_id,
            conflict="reschedule",
            returning="job_id",
        )
        if persisted is not None:
            enqueued_job_ids.append(UUID(str(persisted["job_id"])))

    # Catch-up hanya berjalan setelah deadline persisted daftar benar-benar tercapai.
    expired_row = await conn.fetchrow(
        """
        SELECT dl.local_date,
               COALESCE(
                   dl.expires_at,
                   ((dl.local_date + $3::time) AT TIME ZONE $4) + interval '24 hours'
               ) AS expires_at
        FROM daily_lists dl
        WHERE dl.tenant_id = $1 AND dl.user_id = $2
          AND dl.status IN ('active', 'offered')
          AND COALESCE(
              dl.expires_at,
              ((dl.local_date + $3::time) AT TIME ZONE $4) + interval '24 hours'
          ) <= $5
          AND dl.finalized_at IS NULL
          AND NOT EXISTS (
              SELECT 1 FROM inactivity_generation_runs igr
              WHERE igr.tenant_id = dl.tenant_id
                AND igr.user_id = dl.user_id
                AND igr.local_date = dl.local_date
                AND igr.status IN ('selected', 'skipped', 'empty', 'notified')
          )
        ORDER BY expires_at DESC
        LIMIT 1
        """,
        tenant_id,
        user_id,
        fetch_time,
        tz.key,
        current_utc,
    )
    if expired_row is not None:
        expired_date = expired_row["local_date"]
        scheduled_date = expired_date + timedelta(days=1)
        catchup_business_key = f"inactivity_autonomous_generation:{scheduled_date.isoformat()}"
        catchup_persisted = await enqueue_job(
            conn,
            tenant_id=tenant_id,
            user_id=user_id,
            job_type="inactivity_autonomous_generation",
            business_key=catchup_business_key,
            payload_ref=f"postgres://inactivity_autonomous_generation/{scheduled_date.isoformat()}",
            next_attempt_at=current_utc,
            correlation_id=correlation_id,
            priority=10,
            conflict="reschedule",
            update_priority=True,
            returning="job_id",
        )
        if catchup_persisted is not None:
            enqueued_job_ids.append(UUID(str(catchup_persisted["job_id"])))

    return enqueued_job_ids


async def reconcile_all_active_schedules(pool: Any, *, batch_size: int = 100) -> int:
    """Memindai membership aktif dan menyemai jadwal harian secara terpaginasi.

    Setiap batch dibatasi `batch_size` baris dan iterasi berlanjut hingga seluruh
    pengguna terproses, sehingga pemindaian tidak pernah memuat tabel penuh.
    """

    count = 0
    async with pool.acquire() as conn:
        # Setiap batch menyemai settings sehingga query berikutnya otomatis maju.
        while True:
            memberships = await conn.fetch(
                """
                SELECT m.tenant_id, m.user_id
                FROM memberships m
                WHERE m.status = 'active'
                  AND NOT EXISTS (
                    SELECT 1 FROM user_settings s
                    WHERE s.tenant_id = m.tenant_id AND s.user_id = m.user_id
                  )
                ORDER BY m.tenant_id, m.user_id
                LIMIT $1
                """,
                batch_size,
            )
            if not memberships:
                break
            for m in memberships:
                tenant_id = UUID(str(m["tenant_id"]))
                user_id = UUID(str(m["user_id"]))
                await conn.execute(
                    """
                    INSERT INTO user_settings (
                        id, tenant_id, user_id, timezone, fetch_time, notification_time, reminder_time,
                        generation_config, personalization_config, created_at, updated_at, version
                    ) VALUES (
                        $1, $2, $3, $4, $5, $6, $7,
                        '{"min_reports": 1, "max_reports": 4}'::jsonb,
                        '{"training_help": true}'::jsonb,
                        now(), now(), 1
                    ) ON CONFLICT (tenant_id, user_id) DO NOTHING
                    """,
                    uuid4(), tenant_id, user_id, DEFAULT_TIMEZONE, DEFAULT_FETCH_TIME,
                    time(9, 0), DEFAULT_REMINDER_TIME,
                )
            if len(memberships) < batch_size:
                break

        cursor: tuple[UUID, UUID] | None = None
        while True:
            if cursor is None:
                rows = await conn.fetch(
                    """
                    SELECT tenant_id, user_id FROM user_settings
                    ORDER BY tenant_id, user_id
                    LIMIT $1
                    """,
                    batch_size,
                )
            else:
                rows = await conn.fetch(
                    """
                    SELECT tenant_id, user_id FROM user_settings
                    WHERE (tenant_id, user_id) > ($1, $2)
                    ORDER BY tenant_id, user_id
                    LIMIT $3
                    """,
                    cursor[0],
                    cursor[1],
                    batch_size,
                )
            if not rows:
                break
            for row in rows:
                tenant_id = UUID(str(row["tenant_id"]))
                user_id = UUID(str(row["user_id"]))
                async with conn.transaction():
                    await sync_user_schedules(conn, tenant_id, user_id)
                count += 1
                cursor = (tenant_id, user_id)
            if len(rows) < batch_size:
                break
    return count


__all__ = [
    "calculate_next_schedule_times",
    "reconcile_all_active_schedules",
    "resolve_user_timezone",
    "sync_user_schedules",
]
