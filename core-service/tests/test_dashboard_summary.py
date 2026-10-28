"""Validasi dashboard persisten, pemetaan status, autentikasi, dan isolasi scope."""

import os
import asyncio
import json
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import asyncpg
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
import httpx
import pytest
import pytest_asyncio

from contracts.api.v1.dashboard import DashboardStatusCounts
from contracts.auth import MembershipStatus, Principal, Role, TenantScope
from contracts.context import RequestContext
from core_service.api.dependencies import get_request_context
from core_service.app import create_app
from core_service.infrastructure.dashboard_runtime import (
    AsyncpgDashboardRepository,
    get_dashboard_repo,
    set_dashboard_repo,
)
from core_service.infrastructure.paper_runtime import AsyncpgPaperRepository
from core_service.infrastructure.supabase_runtime import (
    configure_core_runtime_from_environment,
    reset_core_runtime,
)
from contracts.daily_scheduling import resolve_user_timezone
from tests import support_dashboard_counter as seed


@pytest_asyncio.fixture
async def pool() -> AsyncIterator[asyncpg.Pool]:
    """Menyediakan PostgreSQL termigrasi dengan paper terisolasi untuk setiap skenario."""
    database = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], min_size=1, max_size=2,
        server_settings=TEST_DATABASE_SERVER_SETTINGS,
    )
    try:
        await database.execute("TRUNCATE papers CASCADE")
        yield database
    finally:
        set_dashboard_repo(None)
        await database.close()


async def save_paper(pool: asyncpg.Pool, tenant: str, user: str, status: str) -> str:
    """Menyimpan paper nyata pada adapter persisten dengan tanggal historis."""
    paper_id = str(uuid4())
    await AsyncpgPaperRepository(pool).save_canonical_paper(
        paper_id=paper_id, tenant_id=tenant, user_id=user,
        arxiv_id=f"2601.{uuid4().int}", source_revision="v1", title="Dashboard integration",
        authors=["Researcher"], abstract_en="Integration coverage",
        published_at=datetime(2020, 1, 1, tzinfo=timezone.utc), status=status,
    )
    return paper_id


@pytest.mark.asyncio
async def test_summary_counts_all_time_statuses_once_and_isolates_scope(pool) -> None:
    """Memastikan semua status dihitung sekali dan paper tenant atau pengguna lain dikecualikan."""
    tenant, user = str(uuid4()), str(uuid4())
    for status in (
        "discovered", "offered", "pending_triage", "accepted", "rejected",
        "report_failed", "deferred", "processing", "report_ready",
    ):
        await save_paper(pool, tenant, user, status)
    await save_paper(pool, str(uuid4()), user, "accepted")
    await save_paper(pool, tenant, str(uuid4()), "accepted")
    await pool.execute("UPDATE papers SET updated_at = '2020-01-01'::timestamptz")

    summary = await AsyncpgDashboardRepository(pool).get_summary(tenant, user)
    assert summary.total == 9
    assert summary.status_counts.model_dump() == {
        "discovered": 1, "offered": 1, "pending_triage": 1, "accepted": 2,
        "rejected": 1, "failed": 1, "deferred": 1, "processing": 1,
    }
    assert summary.arxiv_today is None
    assert await pool.fetchval("SELECT current_setting('request.jwt.claims', true)") in (None, "")


@pytest.mark.asyncio
async def test_summary_empty_scope_returns_complete_zero_counts(pool) -> None:
    """Memastikan dashboard baru mempunyai seluruh status bernilai nol."""
    summary = await AsyncpgDashboardRepository(pool).get_summary(str(uuid4()), str(uuid4()))
    assert summary.total == 0
    assert summary.status_counts == DashboardStatusCounts()


@pytest.mark.asyncio
async def test_summary_counts_durable_reports_and_final_decision_actors(pool) -> None:
    """Menghitung paper unik per aktor dan mempertahankan bukti laporan setelah format dihapus."""
    tenant, user = str(uuid4()), str(uuid4())
    generated, rejected, selected, skipped, unknown = [
        await save_paper(pool, tenant, user, "discovered") for _ in range(5)
    ]
    await save_paper(pool, tenant, str(uuid4()), "discovered")
    await pool.execute(
        """UPDATE papers SET decision=$1, decision_actor=$2, decided_at=now()
           WHERE id=$3""",
        "rejected", "user", rejected,
    )
    await pool.execute(
        """UPDATE papers SET decision=$1, decision_actor=$2, decided_at=now()
           WHERE id=$3""",
        "selected", "llm", selected,
    )
    await pool.execute(
        """UPDATE papers SET decision=$1, decision_actor=$2, decided_at=now()
           WHERE id=$3""",
        "skipped", "llm", skipped,
    )
    await pool.execute(
        """UPDATE papers SET decision=$1, decision_actor=$2, decided_at=now()
           WHERE id=$3""",
        "skipped", "unknown", unknown,
    )
    for _ in range(2):
        await pool.execute(
            """INSERT INTO reports(
                   id,tenant_id,user_id,paper_id,pipeline_version,status,generated_at,deleted_at
               ) VALUES($1,$2,$3,$4,$5,'report_ready',now(),now())""",
            uuid4(), tenant, user, generated,
            "html_single_paper_v2" if _ == 0 else "prose_summary_v1",
        )

    repository = AsyncpgDashboardRepository(pool)
    summary = await repository.get_summary(tenant, user)
    assert summary.research_metrics.model_dump() == {
        "total_processed": 4, "reports_generated": 1, "rejected_by_user": 1,
        "selected_by_llm": 1, "skipped_by_llm": 1,
    }
    await pool.execute("DELETE FROM reports WHERE paper_id=$1", generated)
    after_deletion = await repository.get_summary(tenant, user)
    assert after_deletion.research_metrics.reports_generated == 1


@pytest.mark.asyncio
async def test_summary_database_error_clears_transaction_claims(pool, monkeypatch) -> None:
    """Memastikan kegagalan SQL tidak meninggalkan klaim identitas pada pool."""
    monkeypatch.setattr(
        "core_service.infrastructure.dashboard_runtime.DASHBOARD_COUNTS_SQL",
        "SELECT * FROM missing_dashboard_table WHERE tenant_id=$1 AND user_id=$2",
    )
    with pytest.raises(asyncpg.UndefinedTableError):
        await AsyncpgDashboardRepository(pool).get_summary(str(uuid4()), str(uuid4()))
    assert await pool.fetchval("SELECT current_setting('request.jwt.claims', true)") in (None, "")


@pytest.mark.asyncio
async def test_summary_route_requires_authentication_and_active_membership(pool, monkeypatch) -> None:
    """Memvalidasi respons HTTP nyata untuk scope aktif, token kosong, dan membership revoked."""
    monkeypatch.setenv("CORE_RUNTIME_MODE", "test")
    app = create_app()
    tenant, user = str(uuid4()), str(uuid4())
    await save_paper(pool, tenant, user, "report_ready")
    set_dashboard_repo(AsyncpgDashboardRepository(pool))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://core.test") as client:
        assert (await client.get("/v1/dashboard/summary")).status_code == 401

        async def context() -> RequestContext:
            """Menyediakan principal aktif untuk menguji route dengan database nyata."""
            return RequestContext(
                correlation_id=uuid4(), idempotency_key="dashboard-summary-test",
                principal=Principal(user_id=user, scopes=[TenantScope(
                    tenant_id=tenant, role=Role.OWNER, status=MembershipStatus.ACTIVE,
                )]),
            )

        app.dependency_overrides[get_request_context] = context
        response = await client.get("/v1/dashboard/summary")
        assert response.status_code == 200
        assert response.json()["status_counts"]["accepted"] == 1

        async def revoked_context() -> RequestContext:
            """Menyediakan principal revoked untuk memastikan gerbang scope menolak akses."""
            value = await context()
            value.principal.scopes[0].status = MembershipStatus.REVOKED
            return value

        app.dependency_overrides[get_request_context] = revoked_context
        assert (await client.get("/v1/dashboard/summary")).status_code == 403


@pytest.mark.asyncio
async def test_production_binds_dashboard_with_durable_papers_capability(pool, monkeypatch) -> None:
    """Memastikan komposisi produksi mengikat dashboard hanya bersama kemampuan persisten paper."""
    monkeypatch.setenv("CORE_RUNTIME_MODE", "production")
    monkeypatch.setenv("CORE_CORS_ALLOWED_ORIGINS", "https://core.test")
    monkeypatch.setenv("CORE_ENABLED_CAPABILITIES", "papers")
    monkeypatch.setenv("CORE_REPOSITORY_BINDING", "asyncpg-paper-daily")
    monkeypatch.setenv("CORE_PROVIDER_MODE", "disabled")
    monkeypatch.setenv("SUPABASE_URL", "https://example.invalid")
    reset_core_runtime()
    database = await configure_core_runtime_from_environment()
    try:
        assert isinstance(get_dashboard_repo(), AsyncpgDashboardRepository)
        assert "/v1/dashboard/summary" in create_app().openapi()["paths"]
        monkeypatch.setenv("CORE_ENABLED_CAPABILITIES", "settings")
        assert "/v1/dashboard/summary" not in create_app().openapi()["paths"]
    finally:
        if database is not None:
            await database.close()
        reset_core_runtime()


@pytest.mark.asyncio
async def test_dashboard_counter_uses_current_local_date_and_own_scope(pool) -> None:
    """Memvalidasi nilai nol, waktu pembaruan, tanggal lokal, serta isolasi penghitung."""
    tenant, user = seed.new_scope()
    other_tenant, other_user = seed.new_scope()
    await seed.seed_scope(pool, tenant, user)
    await seed.seed_scope(pool, other_tenant, other_user)
    await seed.seed_settings(pool, tenant, user)
    await seed.seed_daily_slots(pool, tenant, user, names=("Machine Learning",))
    now = datetime.now(timezone.utc)
    today = now.astimezone(resolve_user_timezone("Asia/Jakarta")).date()
    for target_tenant, target_user, target_date, count in (
        (tenant, user, today, 0),
        (tenant, user, today - timedelta(days=1), 9),
        (other_tenant, other_user, today, 37),
    ):
        await pool.execute(
            """INSERT INTO arxiv_daily_counts
               (tenant_id,user_id,local_date,count,updated_at,timezone,category_codes,refresh_hour)
               VALUES ($1,$2,$3,$4,$5,'Asia/Jakarta',ARRAY['cs.LG'],$5)""",
            target_tenant, target_user, target_date, count, now,
        )
    repository = AsyncpgDashboardRepository(pool)
    summary = await repository.get_summary(str(tenant), str(user))
    assert summary.arxiv_today is not None
    assert summary.arxiv_today.count == 0
    assert summary.arxiv_today.local_date == today
    assert summary.arxiv_today.updated_at == now
    assert summary.arxiv_today.active is True
    await pool.execute(
        "UPDATE topic_slots SET is_active=false WHERE tenant_id=$1 AND user_id=$2", tenant, user,
    )
    assert (await repository.get_summary(str(tenant), str(user))).arxiv_today.active is False


@pytest.mark.asyncio
async def test_dashboard_counter_excludes_yesterday_and_changed_selection(pool) -> None:
    """Menolak hasil kemarin atau kategori lama sampai penghitung pilihan baru tersedia."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(pool, tenant, user)
    await seed.seed_settings(pool, tenant, user)
    await seed.seed_daily_slots(pool, tenant, user, names=("Machine Learning",))
    now = datetime.now(timezone.utc)
    today = now.astimezone(resolve_user_timezone("Asia/Jakarta")).date()
    await pool.execute(
        """INSERT INTO arxiv_daily_counts
           (tenant_id,user_id,local_date,count,updated_at,timezone,category_codes,refresh_hour)
           VALUES ($1,$2,$3,8,$4,'Asia/Jakarta',ARRAY['cs.LG'],$4)""",
        tenant, user, today - timedelta(days=1), now,
    )
    repository = AsyncpgDashboardRepository(pool)
    assert (await repository.get_summary(str(tenant), str(user))).arxiv_today is None
    await pool.execute(
        "UPDATE arxiv_daily_counts SET local_date=$3, category_codes=ARRAY['cs.AI']"
        " WHERE tenant_id=$1 AND user_id=$2", tenant, user, today,
    )
    assert (await repository.get_summary(str(tenant), str(user))).arxiv_today is None


@pytest.mark.asyncio
async def test_dashboard_counter_uses_verified_previous_day_cache_as_stale(pool) -> None:
    """Menyajikan cache terverifikasi lintas tengah malam dan menolak scope kategori lama."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(pool, tenant, user)
    await seed.seed_settings(pool, tenant, user)
    await seed.seed_daily_slots(pool, tenant, user, names=("Machine Learning",))
    now = datetime.now(timezone.utc)
    today = now.astimezone(resolve_user_timezone("Asia/Jakarta")).date()
    refresh_hour = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    await pool.execute(
        """INSERT INTO arxiv_daily_counts
           (tenant_id,user_id,local_date,count,updated_at,timezone,category_codes,refresh_hour,
            announcement_date,source_timezone,category_counts,data_status,last_success_at)
           VALUES ($1,$2,$3,2,$4,'Asia/Jakarta',ARRAY['cs.LG'],$5,$6,
                   'America/New_York',$7::jsonb,'fresh',$8)""",
        tenant, user, today - timedelta(days=1), now, refresh_hour,
        today - timedelta(days=1), json.dumps({"cs.LG": 2}), refresh_hour,
    )
    repository = AsyncpgDashboardRepository(pool)
    cached = (await repository.get_summary(str(tenant), str(user))).arxiv_today
    assert cached is not None
    assert cached.local_date == today - timedelta(days=1)
    assert cached.announcement_date == today - timedelta(days=1)
    assert cached.total_unique == 2
    assert cached.data_status == "stale"
    assert [(item.category_code, item.count) for item in cached.categories] == [("cs.LG", 2)]

    await pool.execute(
        """UPDATE arxiv_daily_counts SET category_codes=ARRAY['cs.AI']
           WHERE tenant_id=$1 AND user_id=$2""",
        tenant, user,
    )
    assert (await repository.get_summary(str(tenant), str(user))).arxiv_today is None


@pytest.mark.asyncio
async def test_settings_timezone_and_reader_updates_share_lock_order(pool, monkeypatch) -> None:
    """Memastikan pembaruan zona waktu dan preferensi bersamaan selesai tanpa deadlock."""
    from contracts.api.v1.settings import UserSettingsPatch
    from core_service.infrastructure import settings_runtime

    tenant, user = seed.new_scope()
    await seed.seed_scope(pool, tenant, user)
    await seed.seed_settings(pool, tenant, user)
    first_locked = asyncio.Event()
    second_waiting = asyncio.Event()
    original_lock = settings_runtime.lock_arxiv_count_scope
    calls = 0

    async def coordinated_lock(connection, tenant_id, user_id):
        """Mengatur dua penulis pada lock PostgreSQL nyata untuk mereproduksi urutan konkurensi."""
        nonlocal calls
        calls += 1
        if calls == 1:
            await original_lock(connection, tenant_id, user_id)
            first_locked.set()
            await asyncio.wait_for(second_waiting.wait(), timeout=5)
        else:
            second_waiting.set()
            await original_lock(connection, tenant_id, user_id)

    monkeypatch.setattr(settings_runtime, "lock_arxiv_count_scope", coordinated_lock)
    repository = settings_runtime.AsyncpgSettingsRepository(pool)
    timezone_update = asyncio.create_task(repository.update_settings(
        str(tenant), str(user), UserSettingsPatch(timezone="UTC"),
    ))
    await asyncio.wait_for(first_locked.wait(), timeout=5)
    preferences_update = asyncio.create_task(repository.update_settings(
        str(tenant), str(user), UserSettingsPatch(personalization_config={"reader_theme": "dark"}),
    ))
    try:
        await asyncio.wait_for(asyncio.gather(timezone_update, preferences_update), timeout=10)
    finally:
        for task in (timezone_update, preferences_update):
            if not task.done():
                task.cancel()
        await asyncio.gather(timezone_update, preferences_update, return_exceptions=True)
    saved = await repository.get_settings(str(tenant), str(user))
    assert saved.timezone == "UTC"
    assert saved.personalization_config["reader_theme"] == "dark"
    assert saved.version == 3


@pytest.mark.asyncio
async def test_global_category_snapshot_is_separate_from_account_counts(pool):
    """Cache global membawa delapan domain tanpa mengubah jumlah paper akun."""
    from contracts.arxiv_catalog import ARXIV_TAXONOMY
    tenant, user = str(uuid4()), str(uuid4())
    now = datetime.now(timezone.utc)
    await pool.execute("DELETE FROM arxiv_group_snapshots")
    await pool.execute("""INSERT INTO arxiv_group_snapshots(id,announcement_date,total_unique,group_counts,updated_at)
        VALUES(1,$1,5,$2::jsonb,$3)""", now.date(), json.dumps({group.key: 1 for group in ARXIV_TAXONOMY}), now)
    try:
        summary = await AsyncpgDashboardRepository(pool).get_summary(tenant, user)
        assert summary.total == 0
        assert summary.arxiv_global.total_unique == 5
        assert len(summary.arxiv_global.categories) == 8
        assert summary.arxiv_global.categories[0].name == "Computer Science"
        assert summary.arxiv_global.data_status == "fresh"
    finally:
        await pool.execute("DELETE FROM arxiv_group_snapshots")
