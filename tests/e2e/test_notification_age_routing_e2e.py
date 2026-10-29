"""E2E routing umur dan deduplikasi inbox notifikasi melalui HTTP Core nyata."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from tests.e2e import seed


async def _insert_notification(
    harness,
    tenant_id,
    user_id,
    *,
    event_type: str,
    deep_link: str,
    created_at: datetime,
    title: str = "Pengingat harian",
    body: str = "Masih ada paper yang belum ditriase.",
):
    """Menyisipkan notifikasi dengan waktu terbuat yang dikendalikan skenario."""

    notification_id = uuid4()
    await harness.pool.execute(
        """INSERT INTO notifications
           (id, tenant_id, user_id, event_type, title, body, deep_link, created_at, updated_at)
           VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$8)""",
        notification_id,
        tenant_id,
        user_id,
        event_type,
        title,
        body,
        deep_link,
        created_at,
    )
    return notification_id


@pytest.mark.asyncio
async def test_inbox_routes_notifications_by_age_and_retains_expired_history(harness):
    """Pengingat 2 jam tidak expired, pengingat 26 jam expired, keduanya tetap tersaji."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    now = datetime.now(timezone.utc)
    fresh_link = "/daily-lists/2026-02-01"
    old_link = "/daily-lists/2026-01-31"
    fresh_id = await _insert_notification(
        harness,
        tenant_id,
        user_id,
        event_type="daily_reminder",
        deep_link=fresh_link,
        created_at=now - timedelta(hours=2),
    )
    old_id = await _insert_notification(
        harness,
        tenant_id,
        user_id,
        event_type="daily_reminder",
        deep_link=old_link,
        created_at=now - timedelta(hours=26),
    )
    headers = harness.auth_headers(user_id)

    response = await harness.core.get("/v1/notifications?page_size=50", headers=headers)
    assert response.status_code == 200, response.text
    by_id = {item["id"]: item for item in response.json()["items"]}

    assert set(by_id) == {str(fresh_id), str(old_id)}
    fresh = by_id[str(fresh_id)]
    old = by_id[str(old_id)]
    assert fresh["age_hours"] < 24
    assert fresh["is_expired"] is False
    assert old["age_hours"] >= 24
    assert old["is_expired"] is True

    first_page = await harness.core.get("/v1/notifications?page_size=1", headers=headers)
    assert first_page.status_code == 200, first_page.text
    first_body = first_page.json()
    assert len(first_body["items"]) == 1
    assert first_body["next_cursor"]

    second_page = await harness.core.get(
        f"/v1/notifications?cursor={first_body['next_cursor']}&page_size=1", headers=headers
    )
    assert second_page.status_code == 200, second_page.text
    second_ids = [item["id"] for item in second_page.json()["items"]]
    first_ids = [item["id"] for item in first_body["items"]]
    assert second_page.json()["next_cursor"] is None
    assert set(first_ids + second_ids) == {str(fresh_id), str(old_id)}
    assert set(first_ids).isdisjoint(second_ids)


@pytest.mark.asyncio
async def test_inbox_deduplicates_daily_reminders_with_same_deep_link(harness):
    """Dua pengingat untuk tanggal sama hanya menampilkan baris terbaru di inbox."""

    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    now = datetime.now(timezone.utc)
    deep_link = "/daily-lists/2026-02-02"
    newer_id = await _insert_notification(
        harness,
        tenant_id,
        user_id,
        event_type="daily_reminder",
        deep_link=deep_link,
        created_at=now - timedelta(hours=1),
        body="Pengingat terbaru.",
    )
    older_id = await _insert_notification(
        harness,
        tenant_id,
        user_id,
        event_type="daily_reminder",
        deep_link=deep_link,
        created_at=now - timedelta(hours=3),
        body="Pengingat lama.",
    )

    response = await harness.core.get(
        "/v1/notifications?page_size=50", headers=harness.auth_headers(user_id)
    )
    assert response.status_code == 200, response.text
    reminders = [
        item
        for item in response.json()["items"]
        if item["event_type"] == "daily_reminder" and item["deep_link"] == deep_link
    ]

    assert len(reminders) == 1
    assert reminders[0]["id"] == str(newer_id)
    assert reminders[0]["id"] != str(older_id)

    async with harness.pool.acquire() as conn:
        stored = await conn.fetchval(
            "SELECT count(*) FROM notifications WHERE tenant_id=$1 AND user_id=$2 "
            "AND event_type='daily_reminder' AND deep_link=$3",
            tenant_id,
            user_id,
            deep_link,
        )

    # Deduplikasi adalah kebijakan baca; kedua baris tetap tersimpan untuk audit.
    assert stored == 2


@pytest.mark.asyncio
async def test_notification_uses_persisted_selection_deadline(harness):
    """HTTP memakai deadline daftar, bukan umur pengingat, serta tetap membatasi akun."""
    tenant, user = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant, user)
    now = datetime.now(timezone.utc)
    for offset, expired in [(0, True), (1, False)]:
        local_date = (now-timedelta(days=offset)).date()
        expires = now+timedelta(hours=-1 if expired else 2)
        await harness.pool.execute("""INSERT INTO daily_lists
            (id,tenant_id,user_id,local_date,status,available_at,expires_at)
            VALUES($1,$2,$3,$4,'active',$5,$6)""",
            uuid4(), tenant, user, local_date, expires-timedelta(hours=24), expires)
        await _insert_notification(harness, tenant, user, event_type="daily_reminder",
            deep_link=f"/daily-lists/{local_date.isoformat()}",
            created_at=now-timedelta(hours=1 if expired else 30))
    response = await harness.core.get('/v1/notifications', headers=harness.auth_headers(user))
    assert response.status_code == 200
    by_date = {item['deep_link'].rsplit('/',1)[-1]: item for item in response.json()['items']}
    assert by_date[str(now.date())]['daily_list_can_select'] is False
    assert by_date[str((now-timedelta(days=1)).date())]['daily_list_can_select'] is True
