"""Reservasi laporan atomik lintas pintu masuk, terpisah dari ledger provider."""

from __future__ import annotations

import os
from datetime import date, datetime, timezone
from typing import Any
from uuid import UUID

from contracts.daily_scheduling import resolve_user_timezone


REPORT_JOB_TYPES = frozenset({"report_generation_v2", "report_generation", "generate_report", "custom_format_report"})


class ReportQuotaExceeded(ValueError):
    """Kapasitas laporan akun pada tanggal lokal telah habis."""


def configured_report_limit() -> int:
    """Membaca satu batas laporan bersama dengan kompatibilitas konfigurasi lama."""
    raw = os.getenv("REPORT_DAILY_QUOTA") or os.getenv("MANUAL_REPORT_DAILY_QUOTA") or "50"
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError("REPORT_DAILY_QUOTA must be an integer from 1 to 100") from exc
    if not 1 <= value <= 100:
        raise ValueError("REPORT_DAILY_QUOTA must be an integer from 1 to 100")
    return value


async def lock_report_account(conn: Any, tenant: UUID, user: UUID) -> None:
    """Mengunci akun sebelum baris domain agar semua pintu memakai urutan lock sama."""
    await conn.execute("SELECT pg_advisory_xact_lock(hashtext($1), hashtext($2))", str(tenant), str(user))


async def report_day(conn: Any, tenant: UUID, user: UUID) -> date:
    """Menghitung tanggal akun dari waktu UTC dan zona pengaturan tersimpan."""
    zone = await conn.fetchval("SELECT timezone FROM user_settings WHERE tenant_id=$1 AND user_id=$2", tenant, user)
    return datetime.now(timezone.utc).astimezone(resolve_user_timezone(zone)).date()


async def ensure_report_capacity(conn: Any, tenant: UUID, user: UUID, *, units: int = 1, limit: int | None = None) -> date:
    """Memeriksa sisa unit di bawah lock akun tanpa membaca pemakaian provider."""
    await lock_report_account(conn, tenant, user)
    day = await report_day(conn, tenant, user)
    used = await conn.fetchval(
        "SELECT count(*) FROM report_admissions WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3",
        tenant, user, day,
    )
    cap = min(configured_report_limit(), limit) if limit is not None else configured_report_limit()
    if int(used or 0) + units > cap:
        raise ReportQuotaExceeded("Daily report quota exhausted")
    return day


async def reserve_report_job(conn: Any, *, tenant: UUID, user: UUID, job_id: UUID) -> None:
    """Mencatat satu unit untuk job baru; retry/replay tidak mencatat unit kedua."""
    if not conn.is_in_transaction():
        raise RuntimeError("report admission requires a transaction")
    await lock_report_account(conn, tenant, user)
    existing = await conn.fetchval("SELECT 1 FROM report_admissions WHERE job_id=$1", job_id)
    if existing:
        return
    day = await ensure_report_capacity(conn, tenant, user)
    await conn.execute(
        "INSERT INTO report_admissions(job_id,tenant_id,user_id,local_date) VALUES($1,$2,$3,$4)",
        job_id, tenant, user, day,
    )
