from uuid import uuid4
import asyncpg, os, pytest
from core_service.infrastructure.notification_runtime import AsyncpgNotificationRepository

@pytest.mark.asyncio
async def test_persisted_inbox_survives_push_boundary_and_is_tenant_scoped():
    pool = await asyncpg.create_pool(os.environ['DATABASE_URL'])
    try:
        await pool.execute('TRUNCATE notifications RESTART IDENTITY CASCADE')
        tenant, user, other = uuid4(), uuid4(), uuid4()
        repo = AsyncpgNotificationRepository(pool)
        notification_id = await repo.persist_before_push(str(tenant), str(user), event_type='report_complete', title='ready', body='safe', deep_link=None, correlation_id=None)
        assert len(await repo.list(str(tenant), str(user))) == 1
        assert await repo.list(str(tenant), str(other)) == []
        await repo.mark_read(str(tenant), str(user), notification_id)
        assert (await repo.list(str(tenant), str(user)))[0]['read_at'] is not None
        with pytest.raises(LookupError): await repo.mark_read(str(tenant), str(other), notification_id)
    finally: await pool.close()
