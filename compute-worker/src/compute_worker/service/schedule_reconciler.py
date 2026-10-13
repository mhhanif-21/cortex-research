"""Rekonsiliasi jadwal harian ke job_queue untuk seluruh pengguna aktif.

Jika worker bangun (KEDA atau deployment) dan pengguna aktif kehilangan baris
'inactivity_autonomous_generation', 'daily_fetch', atau 'daily_reminder',
baris tersebut langsung dijadwalkan ulang memakai modul penjadwalan kanonik.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from contracts.daily_scheduling import (
    DEFAULT_FETCH_TIME,
    DEFAULT_REMINDER_TIME,
    calculate_next_schedule_times,
)
from compute_worker.repository.job_enqueue import enqueue_job
from contracts.arxiv_count_scheduling import sync_arxiv_count_schedule

LOGGER = logging.getLogger(__name__)


async def reconcile_active_schedules(
    pool: Any, *, now_utc: datetime | None = None, batch_size: int = 100
) -> int:
    """Memastikan jadwal harian mendatang ada di job_queue untuk semua pengguna.

    Pemindaian user_settings dilakukan per batch keyset agar tabel tidak pernah
    dimuat penuh ke memori saat jumlah pengguna aktif bertumbuh.
    """

    current_utc = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)

    synced = 0
    cursor: tuple[UUID, UUID] | None = None
    async with pool.acquire() as conn:
        while True:
            if cursor is None:
                rows = await conn.fetch(
                    "SELECT tenant_id, user_id, timezone, fetch_time, reminder_time"
                    " FROM user_settings ORDER BY tenant_id, user_id LIMIT $1",
                    batch_size,
                )
            else:
                rows = await conn.fetch(
                    "SELECT tenant_id, user_id, timezone, fetch_time, reminder_time"
                    " FROM user_settings WHERE (tenant_id, user_id) > ($1, $2)"
                    " ORDER BY tenant_id, user_id LIMIT $3",
                    cursor[0],
                    cursor[1],
                    batch_size,
                )
            if not rows:
                break
            for row in rows:
                tenant_id = UUID(str(row["tenant_id"]))
                user_id = UUID(str(row["user_id"]))
                fetch_time = row["fetch_time"] or DEFAULT_FETCH_TIME
                reminder_time = row["reminder_time"] or DEFAULT_REMINDER_TIME

                schedule_map = calculate_next_schedule_times(
                    fetch_time=fetch_time,
                    reminder_time=reminder_time,
                    user_timezone=row["timezone"],
                    now_utc=current_utc,
                )

                correlation_id = uuid4()
                for job_type, (next_attempt, target_date) in schedule_map.items():
                    await enqueue_job(
                        conn,
                        tenant_id=tenant_id,
                        user_id=user_id,
                        job_type=job_type,
                        business_key=f"{job_type}:{target_date.isoformat()}",
                        payload_ref=f"postgres://{job_type}/{target_date.isoformat()}",
                        next_attempt_at=next_attempt,
                        correlation_id=correlation_id,
                        conflict="reschedule",
                    )
                await sync_arxiv_count_schedule(
                    conn, tenant_id, user_id, enqueue=enqueue_job, now_utc=now_utc,
                )
                synced += 1
                cursor = (tenant_id, user_id)
            if len(rows) < batch_size:
                break

    return synced


__all__ = ["reconcile_active_schedules"]
