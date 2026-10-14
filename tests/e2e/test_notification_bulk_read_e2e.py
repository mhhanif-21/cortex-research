"""Bukti E2E untuk jumlah notifikasi belum dibaca dan batas penandaan massal."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from tests.e2e import seed


async def _insert(harness, tenant_id, user_id, index: int):
    """Menyisipkan satu notifikasi belum dibaca dengan urutan terkendali."""
    notification_id = uuid4()
    await harness.pool.execute(
        """INSERT INTO notifications
        (id,tenant_id,user_id,event_type,title,body,created_at,updated_at)
        VALUES($1,$2,$3,'report_complete',$4,'body',$5,$5)""",
        notification_id, tenant_id, user_id, f"event {index}",
        datetime.now(timezone.utc) - timedelta(seconds=index),
    )
    return notification_id


@pytest.mark.asyncio
async def test_bulk_read_counts_all_pages_and_preserves_other_and_later_events(harness):
    """Read-all afecta 31 eventos del actor, conserva el otro usuario y llegadas posteriores."""
    tenant_id, user_id = seed.new_scope()
    await seed.seed_scope(harness.pool, tenant_id, user_id)
    other_id = uuid4()
    await seed.seed_scope(harness.pool, tenant_id, other_id)
    for index in range(31):
        await _insert(harness, tenant_id, user_id, index)
    other_notification = await _insert(harness, tenant_id, other_id, 1)
    headers = harness.auth_headers(user_id)

    first_page = await harness.core.get(
        "/v1/notifications?page_size=25", headers=headers
    )
    marked = await harness.core.post("/v1/notifications/read-all", headers=headers)
    repeated = await harness.core.post("/v1/notifications/read-all", headers=headers)
    late_notification = await _insert(harness, tenant_id, user_id, -1)
    after = await harness.core.get("/v1/notifications?page_size=1", headers=headers)
    other = await harness.core.get(
        "/v1/notifications?page_size=25", headers=harness.auth_headers(other_id)
    )

    assert first_page.status_code == 200
    assert first_page.json()["unread_count"] == 31
    assert len(first_page.json()["items"]) == 25
    assert marked.status_code == 200
    assert marked.json() == {"marked_count": 31, "unread_count": 0}
    assert repeated.json() == {"marked_count": 0, "unread_count": 0}
    assert after.json()["unread_count"] == 1
    assert after.json()["items"][0]["id"] == str(late_notification)
    assert after.json()["items"][0]["read_at"] is None
    assert other.json()["unread_count"] == 1
    assert other.json()["items"][0]["id"] == str(other_notification)
