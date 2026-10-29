"""PostgreSQL proof that the durable inbox routes by age and stays tenant scoped."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import asyncpg
from tests.support_database import TEST_DATABASE_SERVER_SETTINGS
import pytest

from core_service.infrastructure.notification_runtime import AsyncpgNotificationRepository


async def _insert_notification(
    pool,
    tenant: UUID,
    user: UUID,
    *,
    event_type: str,
    deep_link: str | None,
    created_at: datetime,
    title: str = "title",
    body: str = "body",
    correlation_id: UUID | None = None,
) -> UUID:
    """Menyisipkan satu notifikasi dengan waktu terbuat yang dapat dikendalikan."""

    notification_id = uuid4()
    await pool.execute(
        """INSERT INTO notifications
        (id,tenant_id,user_id,event_type,title,body,deep_link,correlation_id,created_at,updated_at)
        VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$9)""",
        notification_id, tenant, user, event_type, title, body, deep_link, correlation_id, created_at,
    )
    return notification_id


@pytest.mark.asyncio
async def test_persisted_inbox_survives_push_boundary_and_is_tenant_scoped():
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    try:
        await pool.execute(
            "TRUNCATE notifications, inactivity_generation_items, inactivity_generation_runs, "
            "job_queue, papers RESTART IDENTITY CASCADE"
        )
        tenant, user, other = uuid4(), uuid4(), uuid4()
        repo = AsyncpgNotificationRepository(pool)
        notification_id = await repo.persist_before_push(str(tenant), str(user), event_type="report_complete", title="ready", body="safe", deep_link=None, correlation_id=None)
        page = await repo.list_page(str(tenant), str(user))
        assert len(page["items"]) == 1
        assert page["items"][0]["id"] == str(notification_id)
        assert (await repo.list_page(str(tenant), str(other)))["items"] == []
        await repo.mark_read(str(tenant), str(user), notification_id)
        assert (await repo.list_page(str(tenant), str(user)))["items"][0]["read_at"] is not None
        with pytest.raises(LookupError):
            await repo.mark_read(str(tenant), str(other), notification_id)
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_inbox_routes_by_age_retains_history_and_lists_all_llm_titles():
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    try:
        await pool.execute(
            "TRUNCATE notifications, inactivity_generation_items, inactivity_generation_runs, "
            "job_queue, papers RESTART IDENTITY CASCADE"
        )
        tenant, user = uuid4(), uuid4()
        repo = AsyncpgNotificationRepository(pool)
        now = datetime.now(timezone.utc)
        fresh_id = await repo.persist_before_push(
            str(tenant), str(user), event_type="report_complete", title="fresh",
            body="fresh", deep_link="/reports/abc", correlation_id=None,
        )
        old_id = await _insert_notification(
            pool, tenant, user, event_type="daily_reminder",
            deep_link="/daily-lists/2026-01-01", created_at=now - timedelta(hours=30),
        )
        newest_reminder = await _insert_notification(
            pool, tenant, user, event_type="daily_reminder",
            deep_link="/daily-lists/2026-10-08", created_at=now - timedelta(hours=2),
        )
        await _insert_notification(
            pool, tenant, user, event_type="daily_reminder",
            deep_link="/daily-lists/2026-10-08", created_at=now - timedelta(hours=3),
        )

        run_id, job_id, correlation = uuid4(), uuid4(), uuid4()
        local_date = (now - timedelta(hours=2)).date()
        await pool.execute(
            """INSERT INTO job_queue
            (job_id,tenant_id,user_id,job_type,business_key,idempotency_key,contract_version,status)
            VALUES($1,$2,$3,'report_generation_v2',$4,'llm-title-test','2.0','queued')""",
            job_id, tenant, user, f"report:html_single_paper_v2:{job_id}",
        )
        await pool.execute(
            """INSERT INTO inactivity_generation_runs
            (id,tenant_id,user_id,local_date,status,correlation_id)
            VALUES($1,$2,$3,$4,'selected',$5)""",
            run_id, tenant, user, local_date, correlation,
        )
        for rank in range(1, 5):
            paper_id = uuid4()
            await pool.execute(
                """INSERT INTO papers
                (id,tenant_id,user_id,arxiv_id,source_revision,title,abstract_en,published_at,status)
                VALUES($1,$2,$3,$4,'v1',$5,'abstract',now(),'processing')""",
                paper_id, tenant, user, f"2603.{rank:05d}", f"LLM selected title {rank}",
            )
            await pool.execute(
                """INSERT INTO inactivity_generation_items
                (id,run_id,tenant_id,user_id,paper_id,selected,selection_rank,rationale,report_job_id)
                VALUES($1,$2,$3,$4,$5,true,$6,'selected by test',$7)""",
                uuid4(), run_id, tenant, user, paper_id, rank, job_id,
            )
        skipped_paper = uuid4()
        await pool.execute("""INSERT INTO papers
            (id,tenant_id,user_id,arxiv_id,source_revision,title,abstract_en,published_at,status)
            VALUES($1,$2,$3,'2610.99999','v1','Skipped paper','abstract',now(),'discovered')""",
            skipped_paper, tenant, user)
        await pool.execute("""INSERT INTO inactivity_generation_items
            (id,run_id,tenant_id,user_id,paper_id,selected,rationale)
            VALUES($1,$2,$3,$4,$5,false,'not selected')""",
            uuid4(), run_id, tenant, user, skipped_paper)
        await _insert_notification(
            pool, tenant, user, event_type="inactivity_papers_selected",
            deep_link=f"/daily-lists/{local_date.isoformat()}",
            created_at=now - timedelta(hours=2), title="LLM memilih 4 paper",
            body="Termasuk 'LLM selected title 1' dan 3 paper lainnya.",
            correlation_id=correlation,
        )

        page = await repo.list_page(str(tenant), str(user), None, 50)
        items = page["items"]
        by_id = {item["id"]: item for item in items}
        assert page["next_cursor"] is None
        assert by_id[str(fresh_id)]["is_expired"] is False
        assert by_id[str(old_id)]["is_expired"] is True
        assert by_id[str(old_id)]["age_hours"] >= 24
        assert str(newest_reminder) in by_id
        reminders = [item for item in items if item["event_type"] == "daily_reminder"]
        assert len(reminders) == 2
        assert len([item for item in reminders if item["deep_link"] == "/daily-lists/2026-10-08"]) == 1
        llm = [item for item in items if item["event_type"] == "inactivity_papers_selected"][0]
        assert llm["paper_titles"] == [f"LLM selected title {rank}" for rank in range(1, 5)]
        assert llm["skipped_paper_titles"] == ["Skipped paper"]

        first = await repo.list_page(str(tenant), str(user), None, 2)
        second = await repo.list_page(str(tenant), str(user), first["next_cursor"], 2)
        first_ids = [item["id"] for item in first["items"]]
        second_ids = [item["id"] for item in second["items"]]
        assert len(first_ids) == 2 and len(second_ids) == 2
        assert set(first_ids).isdisjoint(second_ids)

        with pytest.raises(ValueError):
            await repo.list_page(str(tenant), str(user), None, 0)
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_unread_count_is_global_and_bulk_read_is_scoped_and_idempotent():
    """Jumlah belum dibaca mencakup semua halaman dan penandaan massal tetap terisolasi."""
    pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS
    )
    try:
        await pool.execute(
            "TRUNCATE notifications, inactivity_generation_items, inactivity_generation_runs, "
            "job_queue, papers RESTART IDENTITY CASCADE"
        )
        tenant, user, other = uuid4(), uuid4(), uuid4()
        repo = AsyncpgNotificationRepository(pool)
        now = datetime.now(timezone.utc)
        for index in range(31):
            await _insert_notification(
                pool, tenant, user, event_type="report_complete", deep_link=None,
                created_at=now - timedelta(seconds=index), title=f"event {index}",
            )
        other_id = await _insert_notification(
            pool, tenant, other, event_type="report_complete", deep_link=None,
            created_at=now, title="other scope",
        )

        first_page = await repo.list_page(str(tenant), str(user), page_size=25)
        outcome = await repo.mark_all_read(str(tenant), str(user))
        repeated = await repo.mark_all_read(str(tenant), str(user))
        await repo.persist_before_push(
            str(tenant), str(user), event_type="report_complete", title="after cutoff",
            body="new", deep_link=None, correlation_id=None,
        )
        remaining = await repo.list_page(str(tenant), str(user), page_size=1)
        other_page = await repo.list_page(str(tenant), str(other), page_size=25)

        assert len(first_page["items"]) == 25
        assert first_page["unread_count"] == 31
        assert outcome == {"marked_count": 31, "unread_count": 0}
        assert repeated == {"marked_count": 0, "unread_count": 0}
        assert remaining["unread_count"] == 1
        assert remaining["items"][0]["read_at"] is None
        assert other_page["unread_count"] == 1
        assert other_page["items"][0]["id"] == str(other_id)
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_daily_notification_selection_uses_scoped_deadline_not_notification_age():
    """Pengingat baru tidak membuka daftar kedaluwarsa dan notifikasi lama dapat membuka daftar valid."""
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"], server_settings=TEST_DATABASE_SERVER_SETTINGS)
    try:
        tenant, user = uuid4(), uuid4()
        now = datetime.now(timezone.utc)
        repo = AsyncpgNotificationRepository(pool)
        for offset, expired in [(0, True), (1, False)]:
            local_date = (now - timedelta(days=offset)).date()
            expires = now + timedelta(hours=-1 if expired else 2)
            await pool.execute("""INSERT INTO daily_lists
                (id,tenant_id,user_id,local_date,status,available_at,expires_at)
                VALUES($1,$2,$3,$4,'active',$5,$6)""",
                uuid4(), tenant, user, local_date, expires-timedelta(hours=24), expires)
            await _insert_notification(pool, tenant, user, event_type="daily_reminder",
                deep_link=f"/daily-lists/{local_date.isoformat()}",
                created_at=now-timedelta(hours=1 if expired else 30))
        page = await repo.list_page(str(tenant), str(user))
        by_day = {item["deep_link"].rsplit('/',1)[-1]: item for item in page["items"]}
        assert by_day[str(now.date())]["daily_list_can_select"] is False
        assert by_day[str((now-timedelta(days=1)).date())]["daily_list_can_select"] is True
        assert (await repo.list_page(str(tenant), str(uuid4())))["items"] == []
    finally:
        await pool.close()
