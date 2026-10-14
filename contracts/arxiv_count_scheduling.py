"""Seleksi scope daily aktif dan penjadwalan penghitung arXiv per jam lintas layanan."""

import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from uuid import UUID, uuid4

from contracts.arxiv import resolve_catalog_entry
from contracts.daily_scheduling import resolve_user_timezone


ARXIV_COUNT_JOB_TYPE = "arxiv_daily_count"
ARXIV_CATEGORY_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9.-]{0,63}")


async def load_active_arxiv_scope(
    connection: Any, tenant_id: UUID, user_id: UUID,
) -> tuple[str, tuple[str, ...]] | None:
    """Mengambil zona waktu dan kode kategori aktif hanya bagi membership daily aktif."""
    rows = await connection.fetch(
        """
        SELECT s.timezone, c.name, c.description
        FROM user_settings s
        JOIN memberships m ON m.tenant_id=s.tenant_id AND m.user_id=s.user_id
        JOIN topic_slots ts ON ts.tenant_id=s.tenant_id AND ts.user_id=s.user_id
        JOIN categories c ON c.id=ts.category_id
          AND c.tenant_id=s.tenant_id AND c.user_id=s.user_id
        WHERE s.tenant_id=$1 AND s.user_id=$2 AND m.status='active' AND ts.is_active
          AND c.archived_at IS NULL
        """,
        tenant_id, user_id,
    )
    codes: set[str] = set()
    for row in rows:
        description = row["description"] or ""
        if description.startswith("system:") and len(description.split(":")) == 3:
            code = description.split(":")[2]
        else:
            entry = resolve_catalog_entry(row["name"])
            code = entry[2] if entry is not None else ""
        if ARXIV_CATEGORY_PATTERN.fullmatch(code):
            codes.add(code)
    if not codes:
        return None
    return resolve_user_timezone(rows[0]["timezone"]).key, tuple(sorted(codes))


def arxiv_scope_key(tz_name: str, codes: tuple[str, ...]) -> str:
    """Menghasilkan kunci konfigurasi agar perubahan kategori dapat diperbarui pada jam yang sama."""
    return hashlib.sha256((tz_name + ":" + ",".join(codes)).encode()).hexdigest()


async def sync_arxiv_count_schedule(
    connection: Any, tenant_id: UUID, user_id: UUID, *, enqueue: Callable,
    now_utc: datetime | None = None, next_hour: bool = False,
) -> bool:
    """Menyemai satu refresh jam kini atau berikutnya dan membatalkan jadwal scope nonaktif."""
    async with connection.transaction():
        await lock_arxiv_count_scope(connection, tenant_id, user_id)
        return await _sync_schedule(
            connection, tenant_id, user_id, enqueue=enqueue, now_utc=now_utc, next_hour=next_hour,
        )


async def lock_arxiv_count_scope(connection: Any, tenant_id: UUID, user_id: UUID) -> None:
    """Menyerialkan konfigurasi daily, rekonsiliasi, dan refresh arXiv dalam transaksi pemanggil."""
    await connection.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
        f"arxiv-count:{tenant_id}:{user_id}",
    )


async def _sync_schedule(
    connection: Any, tenant_id: UUID, user_id: UUID, *, enqueue: Callable,
    now_utc: datetime | None, next_hour: bool,
) -> bool:
    """Menghitung dan menulis jadwal hanya setelah lock scope berhasil diperoleh."""
    current = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    scope = await load_active_arxiv_scope(connection, tenant_id, user_id)
    if scope is None:
        await connection.execute(
            "DELETE FROM job_queue WHERE tenant_id=$1 AND user_id=$2 AND job_type=$3 AND status='queued'",
            tenant_id, user_id, ARXIV_COUNT_JOB_TYPE,
        )
        return False
    tz_name, codes = scope
    hour = current.replace(minute=0, second=0, microsecond=0)
    latest = await connection.fetchrow(
        "SELECT refresh_hour, timezone, category_codes, data_status FROM arxiv_daily_counts "
        "WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3",
        tenant_id, user_id, current.astimezone(resolve_user_timezone(tz_name)).date(),
    )
    fresh = latest is not None and latest["refresh_hour"] >= hour and (
        latest["timezone"] == tz_name and tuple(latest["category_codes"]) == codes
        and latest["data_status"] in {"fresh", "no_announcement"}
    )
    zone = resolve_user_timezone(tz_name)
    scope_key = arxiv_scope_key(tz_name, codes)
    config_key = f"{tenant_id}:{current.astimezone(zone).date()}:{scope_key}"
    attempted = await connection.fetchval(
        "SELECT status::text FROM job_queue WHERE tenant_id=$1 AND user_id=$2 "
        "AND job_type=$3 AND business_key=$4 AND idempotency_key=$5",
        tenant_id, user_id, ARXIV_COUNT_JOB_TYPE,
        f"{ARXIV_COUNT_JOB_TYPE}:{hour.isoformat()}", config_key,
    )
    # Job jam ini yang telah dicoba tidak boleh menghapus penerus saat rekonsiliasi dijalankan ulang.
    advance = next_hour or fresh or attempted in {"succeeded", "failed", "cancelled", "retryable"}
    target = hour + timedelta(hours=1) if advance else hour
    key = f"{ARXIV_COUNT_JOB_TYPE}:{target.isoformat()}"
    target_date = max(target, current).astimezone(zone).date()
    config_key = f"{tenant_id}:{target_date}:{scope_key}"
    await connection.execute(
        "DELETE FROM job_queue WHERE tenant_id=$1 AND user_id=$2 AND job_type=$3 "
        "AND status='queued' AND (business_key<>$4 OR idempotency_key<>$5)",
        tenant_id, user_id, ARXIV_COUNT_JOB_TYPE, key, config_key,
    )
    await enqueue(
        connection, tenant_id=tenant_id, user_id=user_id, job_type=ARXIV_COUNT_JOB_TYPE,
        business_key=key, idempotency_key=config_key,
        payload_ref=f"postgres://{ARXIV_COUNT_JOB_TYPE}/{target.isoformat()}",
        next_attempt_at=max(target, current), correlation_id=uuid4(), conflict="nothing",
    )
    return True
