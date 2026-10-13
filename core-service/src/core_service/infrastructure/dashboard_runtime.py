"""Agregasi dashboard persisten yang dibatasi tenant dan identitas pengguna."""

import json
from datetime import datetime, timezone

import asyncpg

from contracts.api.v1.dashboard import ArxivDailyCount, DashboardStatusCounts, DashboardSummary
from contracts.daily_scheduling import resolve_user_timezone
from contracts.arxiv_count_scheduling import load_active_arxiv_scope
from core_service.domain.identifier import parse_uuid


DASHBOARD_COUNTS_SQL = """
    SELECT CASE status::text
               WHEN 'report_ready' THEN 'accepted'
               WHEN 'report_failed' THEN 'failed'
               ELSE status::text
           END AS dashboard_status,
           count(*) AS paper_count
    FROM papers
    WHERE tenant_id = $1 AND user_id = $2
    GROUP BY dashboard_status
"""


class AsyncpgDashboardRepository:
    """Pembaca hitungan status paper kanonik tanpa join yang menggandakan hasil."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        """Mengikat pool PostgreSQL untuk pembacaan ringkasan pengguna."""
        self._pool = pool

    async def get_summary(self, tenant_id: str, user_id: str) -> DashboardSummary:
        """Menghitung seluruh paper pada scope aktif dan mengisi status kosong dengan nol."""
        tenant_uuid = parse_uuid(tenant_id, error_message="dashboard tenant must be a UUID")
        user_uuid = parse_uuid(user_id, error_message="dashboard user must be a UUID")
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                # Klaim dibatasi transaksi agar identitas tidak bocor melalui koneksi pool.
                await connection.execute(
                    "SELECT set_config('request.jwt.claims', $1, true)",
                    json.dumps({"sub": str(user_uuid), "role": "authenticated"}),
                )
                rows = await connection.fetch(DASHBOARD_COUNTS_SQL, tenant_uuid, user_uuid)
                counter = await self._daily_count(connection, tenant_uuid, user_uuid)
        counts = DashboardStatusCounts(
            **{row["dashboard_status"]: int(row["paper_count"]) for row in rows}
        )
        return DashboardSummary(
            total=sum(counts.model_dump().values()), status_counts=counts, arxiv_today=counter,
        )

    @staticmethod
    async def _daily_count(connection, tenant_id, user_id) -> ArxivDailyCount | None:
        """Membaca nilai terakhir tanggal lokal saat ini tanpa menampilkan nilai kemarin."""
        settings = await connection.fetchrow(
            "SELECT timezone FROM user_settings WHERE tenant_id=$1 AND user_id=$2",
            tenant_id, user_id,
        )
        if settings is None:
            return None
        user_timezone = resolve_user_timezone(settings["timezone"])
        local_date = datetime.now(timezone.utc).astimezone(user_timezone).date()
        active_scope = await load_active_arxiv_scope(connection, tenant_id, user_id)
        row = await connection.fetchrow(
            """SELECT c.local_date, c.count, c.updated_at, c.timezone, c.category_codes
               FROM arxiv_daily_counts c
               WHERE c.tenant_id=$1 AND c.user_id=$2 AND c.local_date=$3 AND c.timezone=$4""",
            tenant_id, user_id, local_date, user_timezone.key,
        )
        if row is None:
            return None
        # Hasil kategori lama tidak boleh dianggap sebagai hitungan pilihan pengguna yang baru.
        if active_scope is not None and tuple(row["category_codes"]) != active_scope[1]:
            return None
        return ArxivDailyCount(
            local_date=row["local_date"], count=row["count"], updated_at=row["updated_at"],
            timezone=row["timezone"], active=active_scope is not None,
        )


_dashboard_repo: AsyncpgDashboardRepository | None = None


def set_dashboard_repo(repository: AsyncpgDashboardRepository | None) -> None:
    """Mengikat atau menghapus repository dashboard dari komposisi runtime."""
    global _dashboard_repo
    _dashboard_repo = repository


def get_dashboard_repo() -> AsyncpgDashboardRepository:
    """Mengembalikan repository persisten atau gagal bila runtime belum dikonfigurasi."""
    if _dashboard_repo is None:
        raise RuntimeError("Dashboard repository is not configured")
    return _dashboard_repo
