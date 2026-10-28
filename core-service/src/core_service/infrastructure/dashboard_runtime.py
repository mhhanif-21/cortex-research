"""Agregasi dashboard persisten yang dibatasi tenant dan identitas pengguna."""

import json
from datetime import datetime, timezone

import asyncpg

from contracts.api.v1.dashboard import (
    ArxivCategoryCount, ArxivGlobalSummary, ArxivMainCategoryCount,
    ArxivDailyCount,
    DashboardStatusCounts,
    DashboardSummary,
    ResearchMetrics,
)
from contracts.arxiv_catalog import ARXIV_TAXONOMY
from contracts.daily_scheduling import resolve_user_timezone
from contracts.arxiv_count_scheduling import load_active_arxiv_scope
from core_service.domain.identifier import parse_uuid
from core_service.infrastructure.runtime_bindings import get_runtime_binding, set_runtime_binding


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

DASHBOARD_RESEARCH_METRICS_SQL = """
    SELECT count(DISTINCT id) FILTER (WHERE
               (decision IN ('selected','rejected','skipped') AND decision_actor IN ('user','llm'))
               OR report_generated_at IS NOT NULL OR status::text IN ('report_ready','report_failed')
           ) AS total_processed,
           count(DISTINCT id) FILTER (WHERE report_generated_at IS NOT NULL) AS reports_generated,
           count(DISTINCT id) FILTER (WHERE decision='rejected' AND decision_actor='user') AS rejected_by_user,
           count(DISTINCT id) FILTER (WHERE decision='selected' AND decision_actor='llm') AS selected_by_llm,
           count(DISTINCT id) FILTER (WHERE decision='skipped' AND decision_actor='llm') AS skipped_by_llm
    FROM papers
    WHERE tenant_id=$1 AND user_id=$2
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
                metrics_row = await connection.fetchrow(
                    DASHBOARD_RESEARCH_METRICS_SQL, tenant_uuid, user_uuid,
                )
                counter = await self._daily_count(connection, tenant_uuid, user_uuid)
                global_counter = await self._global_count(connection)
        counts = DashboardStatusCounts(
            **{row["dashboard_status"]: int(row["paper_count"]) for row in rows}
        )
        return DashboardSummary(
            total=sum(counts.model_dump().values()), status_counts=counts, arxiv_today=counter,
            research_metrics=ResearchMetrics(**dict(metrics_row or {})), arxiv_global=global_counter,
        )

    @staticmethod
    async def _global_count(connection) -> ArxivGlobalSummary | None:
        """Membaca cache global tanpa menyimpulkan nol ketika batch belum tersedia."""
        row = await connection.fetchrow("SELECT * FROM arxiv_group_snapshots WHERE id=1")
        if row is None:
            return None
        counts = _category_count_mapping(row["group_counts"])
        if set(counts) != {group.key for group in ARXIV_TAXONOMY}:
            return None
        hour = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
        status = "stale" if row["updated_at"] < hour else ("fresh" if row["total_unique"] else "no_announcement")
        return ArxivGlobalSummary(announcement_date=row["announcement_date"],
            total_unique=row["total_unique"], updated_at=row["updated_at"], data_status=status,
            categories=[ArxivMainCategoryCount(key=group.key, name=group.name, count=counts[group.key])
                        for group in ARXIV_TAXONOMY])

    @staticmethod
    async def _daily_count(connection, tenant_id, user_id) -> ArxivDailyCount | None:
        """Membaca cache scope aktif dengan fallback terverifikasi dan tanggal sumber tetap."""
        settings = await connection.fetchrow(
            "SELECT timezone FROM user_settings WHERE tenant_id=$1 AND user_id=$2",
            tenant_id, user_id,
        )
        if settings is None:
            return None
        user_timezone = resolve_user_timezone(settings["timezone"])
        now_utc = datetime.now(timezone.utc)
        local_date = now_utc.astimezone(user_timezone).date()
        active_scope = await load_active_arxiv_scope(connection, tenant_id, user_id)
        if active_scope is not None and active_scope[0] != user_timezone.key:
            return None
        row = await connection.fetchrow(
            """SELECT c.local_date, c.count, c.updated_at, c.timezone, c.category_codes,
                      c.announcement_date, c.source_timezone, c.category_counts,
                      c.data_status, c.last_success_at, c.refresh_hour
               FROM arxiv_daily_counts c
               WHERE c.tenant_id=$1 AND c.user_id=$2 AND c.local_date=$3 AND c.timezone=$4""",
            tenant_id, user_id, local_date, user_timezone.key,
        )
        is_fallback = False
        if row is not None and active_scope is not None and tuple(row["category_codes"]) != active_scope[1]:
            row = None
        if row is None and active_scope is not None:
            row = await connection.fetchrow(
                """SELECT c.local_date, c.count, c.updated_at, c.timezone, c.category_codes,
                          c.announcement_date, c.source_timezone, c.category_counts,
                          c.data_status, c.last_success_at, c.refresh_hour
                   FROM arxiv_daily_counts c
                   WHERE c.tenant_id=$1 AND c.user_id=$2 AND c.local_date<$3 AND c.timezone=$4
                     AND c.category_codes=$5::text[] AND c.announcement_date IS NOT NULL
                     AND c.data_status IN ('fresh','stale','no_announcement')
                   ORDER BY c.local_date DESC, c.refresh_hour DESC LIMIT 1""",
                tenant_id, user_id, local_date, user_timezone.key, list(active_scope[1]),
            )
            is_fallback = row is not None
        if row is None:
            return None
        category_counts = _category_count_mapping(row["category_counts"])
        data_status = row["data_status"]
        current_hour = now_utc.replace(minute=0, second=0, microsecond=0)
        if is_fallback and row["refresh_hour"] < current_hour:
            data_status = "stale"
        return ArxivDailyCount(
            local_date=row["local_date"], count=row["count"], updated_at=row["updated_at"],
            timezone=row["timezone"], active=active_scope is not None,
            announcement_date=row["announcement_date"],
            source_timezone=row["source_timezone"], total_unique=row["count"],
            categories=[
                ArxivCategoryCount(category_code=code, count=count,
                    name=next((item.name for group in ARXIV_TAXONOMY for item in group.subcategories
                               if item.arxiv_category == code), code))
                for code, count in sorted(category_counts.items())
            ],
            data_status=data_status, last_success_at=row["last_success_at"],
        )


def _category_count_mapping(value: object) -> dict[str, int]:
    """Mengubah JSONB kategori dari driver ke mapping tervalidasi ringan."""
    decoded = json.loads(value) if isinstance(value, str) else value
    if not isinstance(decoded, dict):
        return {}
    return {str(code): int(count) for code, count in decoded.items()}


_dashboard_repo: AsyncpgDashboardRepository | None = None


def set_dashboard_repo(repository: AsyncpgDashboardRepository | None) -> None:
    """Mengikat atau menghapus repository dashboard dari komposisi runtime."""
    global _dashboard_repo
    if set_runtime_binding("dashboard_repo", repository):
        return
    _dashboard_repo = repository


def get_dashboard_repo() -> AsyncpgDashboardRepository:
    """Mengembalikan repository persisten atau gagal bila runtime belum dikonfigurasi."""
    repository = get_runtime_binding("dashboard_repo", _dashboard_repo)
    if repository is None:
        raise RuntimeError("Dashboard repository is not configured")
    return repository
