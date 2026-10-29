"""E2E alur harian: daily_fetch, rank_candidates, publikasi daftar, dan notifikasi."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from tests.e2e import seed
from contracts.arxiv_catalog import ARXIV_TAXONOMY
from contracts.arxiv_count_scheduling import sync_arxiv_count_schedule
from compute_worker.integration.arxiv_daily_count_adapter import ArxivDailyCountAdapter
from compute_worker.repository.job_enqueue import enqueue_job
from compute_worker.service.arxiv_daily_counter import ArxivDailyCountJobHandler

JAKARTA = ZoneInfo("Asia/Jakarta")


class _RSSFixtureTransport:
    """Menyediakan sampel RSS resmi per kategori tanpa mengubah adapter produksi."""

    def __init__(self) -> None:
        """Mencatat permintaan arsip global dan kedua subkategori pilihan."""
        self.requested_categories: list[str] = []

    def request_bytes(self, url: str, *, max_bytes: int) -> bytes:
        """Mengembalikan satu item new dengan kategori sesuai feed yang diminta."""
        category = url.rstrip("/").rsplit("/", 1)[-1]
        self.requested_categories.append(category)
        payload = f"""<rss version="2.0" xmlns:arxiv="http://arxiv.org/schemas/atom"><channel>
          <pubDate>Tue, 13 Oct 2026 00:00:00 -0400</pubDate><item>
          <pubDate>Tue, 13 Oct 2026 00:00:00 -0400</pubDate>
          <link>https://arxiv.org/abs/2601.01234v1</link>
          <description>arXiv:2601.01234v1 Announce Type: new</description>
          <guid isPermaLink="false">oai:arXiv.org:2601.01234v1</guid>
          <category>{category}</category><arxiv:announce_type>new</arxiv:announce_type>
          </item></channel></rss>""".encode()
        if len(payload) > max_bytes:
            raise AssertionError("RSS sample exceeds configured byte limit")
        return payload


def _today() -> str:
    return datetime.now(timezone.utc).astimezone(JAKARTA).date().isoformat()


def _today_date() -> date:
    return date.fromisoformat(_today())


async def _enqueue_daily_fetch(harness, tenant_id, user_id, local_date: str):
    await seed.enqueue_job(
        harness.pool,
        tenant_id=tenant_id,
        user_id=user_id,
        job_type="daily_fetch",
        business_key=f"daily_fetch:{local_date}",
        payload_ref=f"postgres://daily_fetch/{local_date}",
    )


@pytest.mark.asyncio
async def test_daily_fetch_rank_publish_notifies_and_lists(harness):
    """Satu slot menghasilkan daftar aktif, item tawaran, dan notifikasi siap."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(harness.pool, tenant_id, user_id, fetch_time="06:00")
    await seed.seed_daily_slots(harness.pool, tenant_id, user_id, names=("Machine Learning",))
    harness.discovery_adapter.candidates_per_search = 2
    local_date = _today()

    await _enqueue_daily_fetch(harness, tenant_id, user_id, local_date)
    processed = await harness.drain()
    assert processed >= 3

    async with harness.pool.acquire() as conn:
        daily_list = await conn.fetchrow(
            "SELECT id, status FROM daily_lists WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3",
            tenant_id,
            user_id,
            _today_date(),
        )
        items = await conn.fetchval(
            "SELECT count(*) FROM daily_list_items WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )
        offered = await conn.fetchval(
            "SELECT count(*) FROM papers WHERE tenant_id=$1 AND user_id=$2 AND status='offered'",
            tenant_id,
            user_id,
        )
        translated = await conn.fetchval(
            "SELECT count(*) FROM papers WHERE tenant_id=$1 AND user_id=$2 AND abstract_id IS NOT NULL",
            tenant_id,
            user_id,
        )
        notif = await conn.fetchval(
            "SELECT count(*) FROM notifications WHERE tenant_id=$1 AND user_id=$2 AND event_type='daily_list_ready'",
            tenant_id,
            user_id,
        )
        run_status = await conn.fetchval(
            "SELECT status FROM daily_discovery_runs WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )

    assert daily_list is not None and daily_list["status"] == "active"
    assert items == 2 and offered == 2
    assert translated == 2
    assert notif == 1
    assert run_status == "ranked"

    read = await harness.core.get(
        f"/v1/daily-lists/{local_date}", headers=harness.auth_headers(user_id)
    )
    assert read.status_code == 200, read.text
    payload = read.json()
    assert payload["status"].casefold() == "active"
    assert len(payload["items"]) == 2
    assert all(item["status"].casefold() == "offered" for item in payload["items"])


@pytest.mark.asyncio
async def test_daily_fetch_without_candidates_publishes_empty_success(harness):
    """Tanpa kandidat, daftar ditandai empty_success tanpa item atau notifikasi."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_model_routes(harness.pool, tenant_id, user_id)
    await seed.seed_settings(harness.pool, tenant_id, user_id, fetch_time="06:00")
    await seed.seed_daily_slots(harness.pool, tenant_id, user_id, names=("Machine Learning",))
    harness.discovery_adapter.candidates_per_search = 0
    local_date = _today()

    await _enqueue_daily_fetch(harness, tenant_id, user_id, local_date)
    await harness.drain()

    async with harness.pool.acquire() as conn:
        status = await conn.fetchval(
            "SELECT status FROM daily_lists WHERE tenant_id=$1 AND user_id=$2 AND local_date=$3",
            tenant_id,
            user_id,
            _today_date(),
        )
        items = await conn.fetchval(
            "SELECT count(*) FROM daily_list_items WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )
        notif = await conn.fetchval(
            "SELECT count(*) FROM notifications WHERE tenant_id=$1 AND user_id=$2",
            tenant_id,
            user_id,
        )

    assert status == "empty_success"
    assert items == 0
    assert notif == 0


@pytest.mark.asyncio
async def test_daily_hourly_counter_persists_and_dashboard_reads_scoped_total(harness):
    """Memvalidasi antrean, kueri arXiv unik, persistensi, dan dashboard HTTP dalam scope pengguna."""
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    await seed.seed_settings(harness.pool, tenant_id, user_id)
    activated = await harness.core.put(
        "/v1/settings/categories/selection", headers=harness.auth_headers(user_id),
        json={"subcategory_keys": ["cs.LG", "cs.CL"]},
    )
    assert activated.status_code == 204, activated.text
    assert await harness.pool.fetchval(
        "SELECT count(*) FROM job_queue WHERE job_type='arxiv_daily_count' AND tenant_id=$1 AND user_id=$2",
        tenant_id, user_id,
    ) == 1
    # Cache global dikosongkan agar skenario tidak bergantung pada urutan test lain.
    await harness.pool.execute("DELETE FROM arxiv_group_snapshots")
    transport = _RSSFixtureTransport()

    async def pool_provider():
        """Mengikat pool harness pada handler worker yang benar-benar dieksekusi."""
        return harness.pool

    harness.router.register(
        "arxiv_daily_count", ArxivDailyCountJobHandler(
            pool_provider, adapter=ArxivDailyCountAdapter(rss_transport=transport),
        ),
    )
    async with harness.pool.acquire() as connection:
        await sync_arxiv_count_schedule(connection, tenant_id, user_id, enqueue=enqueue_job)
        await sync_arxiv_count_schedule(connection, tenant_id, user_id, enqueue=enqueue_job)
    assert await harness.drain() == 1
    archives = {item.arxiv_category.split(".")[0]
                for group in ARXIV_TAXONOMY for item in group.subcategories}
    assert Counter(transport.requested_categories) == Counter([*archives, "cs.CL", "cs.LG"])
    response = await harness.core.get("/v1/dashboard/summary", headers=harness.auth_headers(user_id))
    assert response.status_code == 200, response.text
    global_count = response.json()["arxiv_global"]
    assert global_count["total_unique"] == 1
    assert global_count["announcement_date"] == "2026-10-13"
    assert {group["key"] for group in global_count["categories"]} == {group.key for group in ARXIV_TAXONOMY}
    assert all(group["count"] == 1 for group in global_count["categories"])
    count = response.json()["arxiv_today"]
    assert count["count"] == 1 and count["local_date"] == _today()
    assert count["announcement_date"] == "2026-10-13"
    assert count["timezone"] == "Asia/Jakarta" and count["active"] is True
    assert datetime.fromisoformat(count["updated_at"].replace("Z", "+00:00")).tzinfo is not None
    other_tenant, other_user = seed.new_scope()
    await seed.seed_scope(harness.pool, other_tenant, other_user)
    await seed.seed_settings(harness.pool, other_tenant, other_user)
    isolated = await harness.core.get("/v1/dashboard/summary", headers=harness.auth_headers(other_user))
    assert isolated.status_code == 200 and isolated.json()["arxiv_today"] is None
    await harness.pool.execute("UPDATE topic_slots SET is_active=false WHERE tenant_id=$1 AND user_id=$2", tenant_id, user_id)
    stopped = await harness.core.get("/v1/dashboard/summary", headers=harness.auth_headers(user_id))
    assert stopped.json()["arxiv_today"]["count"] == 1
    assert stopped.json()["arxiv_today"]["active"] is False
