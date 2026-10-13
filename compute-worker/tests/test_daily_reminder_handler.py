from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4
import pytest

from compute_worker.domain.job import Job, JobOutcome
from compute_worker.domain.router import JobContext
from compute_worker.service.daily_reminder_handler import DailyReminderJobHandler


class FakePool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        return self

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, *args):
        pass


class FakeTransaction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass


class FakeConn:
    def __init__(self, untriaged_count: int = 1):
        self.untriaged_count = untriaged_count
        self.notifications = []
        self.audit_logs = []
        self.job_queue_inserts = []

    def transaction(self):
        return FakeTransaction()

    async def fetchrow(self, query, *args):
        if "SELECT timezone" in query:
            return {"timezone": "Asia/Jakarta", "reminder_time": time(20, 0)}
        if "SELECT id FROM daily_lists" in query:
            return {"id": uuid4()}
        return None

    async def fetchval(self, query, *args):
        if "SELECT count(*)" in query and "daily_list_items" in query:
            return self.untriaged_count
        return 0

    async def execute(self, query, *args):
        if "INSERT INTO notifications" in query:
            self.notifications.append(args)
        elif "INSERT INTO audit_log" in query:
            self.audit_logs.append((query, args))
        elif "INSERT INTO job_queue" in query:
            self.job_queue_inserts.append((query, args))


@pytest.mark.asyncio
async def test_daily_reminder_sent_when_untriaged_papers_exist():
    fake_conn = FakeConn(untriaged_count=3)
    pool = FakePool(fake_conn)

    async def pool_provider():
        return pool

    handler = DailyReminderJobHandler(pool_provider)
    now = datetime.now(timezone.utc)
    job = Job(
        job_id=uuid4(),
        tenant_id=uuid4(),
        user_id=uuid4(),
        job_type="daily_reminder",
        payload_ref="postgres://daily_reminder/2026-09-14",
        correlation_id=uuid4(),
        status="queued",
        created_at=now,
        updated_at=now,
    )
    context = JobContext(worker_id="test-worker", correlation_id=job.correlation_id, deadline=now + timedelta(minutes=10))

    outcome = await handler.handle(job, context)
    assert outcome == JobOutcome.SUCCEEDED

    # 1. Notification sent
    assert len(fake_conn.notifications) == 1
    notif = fake_conn.notifications[0]
    # args: id, tenant_id, user_id, event_type, title, body, deep_link, read_at,
    # correlation_id, created_at
    assert "3 paper harian yang belum Anda tinjau" in notif[5]

    # 2. Audit log sent
    assert len(fake_conn.audit_logs) == 1
    assert "daily_reminder_sent" in fake_conn.audit_logs[0][0]

    # 3. Tomorrow's daily_reminder queued
    assert len(fake_conn.job_queue_inserts) == 1
    assert fake_conn.job_queue_inserts[0][1][3] == "daily_reminder"


@pytest.mark.asyncio
async def test_daily_reminder_cancelled_when_all_papers_triaged():
    fake_conn = FakeConn(untriaged_count=0)
    pool = FakePool(fake_conn)

    async def pool_provider():
        return pool

    handler = DailyReminderJobHandler(pool_provider)
    now = datetime.now(timezone.utc)
    job = Job(
        job_id=uuid4(),
        tenant_id=uuid4(),
        user_id=uuid4(),
        job_type="daily_reminder",
        payload_ref="postgres://daily_reminder/2026-09-14",
        correlation_id=uuid4(),
        status="queued",
        created_at=now,
        updated_at=now,
    )
    context = JobContext(worker_id="test-worker", correlation_id=job.correlation_id, deadline=now + timedelta(minutes=10))

    outcome = await handler.handle(job, context)
    assert outcome == JobOutcome.SUCCEEDED

    # 1. No notification sent
    assert len(fake_conn.notifications) == 0

    # 2. Audit log recorded as cancelled per UC-009 A1
    assert len(fake_conn.audit_logs) == 1
    assert "daily_reminder_cancelled" in fake_conn.audit_logs[0][0]

    # 3. Tomorrow's daily_reminder is still queued
    assert len(fake_conn.job_queue_inserts) == 1
    assert fake_conn.job_queue_inserts[0][1][3] == "daily_reminder"
