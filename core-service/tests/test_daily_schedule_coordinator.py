from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from uuid import uuid4
from unittest.mock import AsyncMock, patch
import pytest

from core_service.infrastructure.daily_schedule_coordinator import (
    calculate_next_schedule_times,
    resolve_user_timezone,
    sync_user_schedules,
)


def test_resolve_user_timezone_valid_and_fallback():
    tz = resolve_user_timezone("Asia/Jakarta")
    assert str(tz) == "Asia/Jakarta"

    tz_invalid = resolve_user_timezone("Invalid/Timezone")
    assert str(tz_invalid) == "Asia/Jakarta"

    tz_empty = resolve_user_timezone("")
    assert str(tz_empty) == "Asia/Jakarta"

    tz_utc = resolve_user_timezone("UTC")
    assert str(tz_utc) == "UTC"


def test_calculate_next_schedule_times_before_fetch_time():
    # Local time in Jakarta is 05:00 on 2026-09-14 (UTC 2026-09-13 22:00)
    now_utc = datetime(2026, 9, 13, 22, 0, 0, tzinfo=timezone.utc)
    fetch_time = time(6, 0)
    reminder_time = time(20, 0)
    tz_name = "Asia/Jakarta"

    schedules = calculate_next_schedule_times(
        fetch_time=fetch_time,
        reminder_time=reminder_time,
        user_timezone=tz_name,
        now_utc=now_utc,
    )

    # Inactivity mengambil alih daftar kemarin saat tenggat 06:00 WIB.
    inact_dt, inact_date = schedules["inactivity_autonomous_generation"]
    assert inact_date == date(2026, 9, 14)
    expected_inact_utc = datetime(2026, 9, 13, 23, 0, 0, tzinfo=timezone.utc)
    assert inact_dt == expected_inact_utc

    # daily_fetch: 06:00 WIB today (2026-09-14)
    fetch_dt, fetch_date = schedules["daily_fetch"]
    assert fetch_date == date(2026, 9, 14)
    expected_fetch_utc = datetime(2026, 9, 13, 23, 0, 0, tzinfo=timezone.utc)
    assert fetch_dt == expected_fetch_utc

    # daily_reminder: 20:00 WIB today (2026-09-14)
    remind_dt, remind_date = schedules["daily_reminder"]
    assert remind_date == date(2026, 9, 14)
    expected_remind_utc = datetime(2026, 9, 14, 13, 0, 0, tzinfo=timezone.utc)
    assert remind_dt == expected_remind_utc


def test_calculate_next_schedule_times_after_fetch_time_before_reminder():
    # Local time in Jakarta is 12:00 on 2026-09-14 (UTC 2026-09-14 05:00)
    now_utc = datetime(2026, 9, 14, 5, 0, 0, tzinfo=timezone.utc)
    fetch_time = time(6, 0)
    reminder_time = time(20, 0)
    tz_name = "Asia/Jakarta"

    schedules = calculate_next_schedule_times(
        fetch_time=fetch_time,
        reminder_time=reminder_time,
        user_timezone=tz_name,
        now_utc=now_utc,
    )

    # Inactivity and fetch for today have passed -> target tomorrow (2026-09-15)
    inact_dt, inact_date = schedules["inactivity_autonomous_generation"]
    assert inact_date == date(2026, 9, 15)
    expected_inact_utc = datetime(2026, 9, 14, 23, 0, 0, tzinfo=timezone.utc)
    assert inact_dt == expected_inact_utc

    fetch_dt, fetch_date = schedules["daily_fetch"]
    assert fetch_date == date(2026, 9, 15)
    expected_fetch_utc = datetime(2026, 9, 14, 23, 0, 0, tzinfo=timezone.utc)
    assert fetch_dt == expected_fetch_utc

    # Reminder for today is at 20:00, which has not passed yet -> target today (2026-09-14)
    remind_dt, remind_date = schedules["daily_reminder"]
    assert remind_date == date(2026, 9, 14)
    expected_remind_utc = datetime(2026, 9, 14, 13, 0, 0, tzinfo=timezone.utc)
    assert remind_dt == expected_remind_utc


def test_calculate_next_schedule_times_after_all_milestones():
    # Local time in Jakarta is 22:00 on 2026-09-14 (UTC 2026-09-14 15:00)
    now_utc = datetime(2026, 9, 14, 15, 0, 0, tzinfo=timezone.utc)
    fetch_time = time(6, 0)
    reminder_time = time(20, 0)
    tz_name = "Asia/Jakarta"

    schedules = calculate_next_schedule_times(
        fetch_time=fetch_time,
        reminder_time=reminder_time,
        user_timezone=tz_name,
        now_utc=now_utc,
    )

    # All milestones have passed today -> all target tomorrow (2026-09-15)
    assert schedules["inactivity_autonomous_generation"][1] == date(2026, 9, 15)
    assert schedules["daily_fetch"][1] == date(2026, 9, 15)
    assert schedules["daily_reminder"][1] == date(2026, 9, 15)


@pytest.mark.asyncio
async def test_sync_user_schedules_mock_conn():
    tenant_id = uuid4()
    user_id = uuid4()

    class FakeConn:
        def __init__(self):
            self.fetchrow_calls = []
            self.executed_inserts = []
            self.executed_deletes = []

        async def execute(self, query, *args):
            self.executed_deletes.append((query, args))

        async def fetchrow(self, query, *args):
            self.fetchrow_calls.append((query, args))
            if "SELECT timezone" in query:
                return {
                    "timezone": "Asia/Jakarta",
                    "fetch_time": time(7, 0),
                    "reminder_time": time(21, 0),
                }
            if "SELECT dl.local_date" in query:
                return None
            if "INSERT INTO job_queue" in query:
                self.executed_inserts.append(args)
                return {"job_id": args[0]}
            return None

    conn = FakeConn()
    with patch(
        "core_service.infrastructure.daily_schedule_coordinator.sync_arxiv_count_schedule",
        new_callable=AsyncMock,
    ) as counter_schedule:
        job_ids = await sync_user_schedules(conn, tenant_id, user_id)
    counter_schedule.assert_awaited_once()
    assert len(job_ids) == 3
    assert len(conn.executed_inserts) == 3
    job_types = [args[3] for args in conn.executed_inserts]
    assert "inactivity_autonomous_generation" in job_types
    assert "daily_fetch" in job_types
    assert "daily_reminder" in job_types


@pytest.mark.asyncio
async def test_sync_user_schedules_triggers_catchup_for_expired_daily_list():
    tenant_id = uuid4()
    user_id = uuid4()
    yesterday = date(2026, 9, 21)

    class FakeConnWithExpiredBatch:
        def __init__(self):
            self.fetchrow_calls = []
            self.executed_inserts = []

        async def execute(self, query, *args):
            pass

        async def fetchrow(self, query, *args):
            self.fetchrow_calls.append((query, args))
            if "SELECT timezone" in query:
                return {
                    "timezone": "Asia/Jakarta",
                    "fetch_time": time(6, 0),
                    "reminder_time": time(20, 0),
                }
            if "SELECT dl.local_date" in query:
                return {"local_date": yesterday}
            if "INSERT INTO job_queue" in query:
                self.executed_inserts.append(args)
                return {"job_id": args[0]}
            return None

    conn = FakeConnWithExpiredBatch()
    now_utc = datetime(2026, 9, 22, 10, 0, 0, tzinfo=timezone.utc)
    with patch(
        "core_service.infrastructure.daily_schedule_coordinator.sync_arxiv_count_schedule",
        new_callable=AsyncMock,
    ) as counter_schedule:
        job_ids = await sync_user_schedules(conn, tenant_id, user_id, now_utc=now_utc)
    counter_schedule.assert_awaited_once()
    # 3 regular schedules + 1 catchup schedule = 4
    assert len(job_ids) == 4
    assert len(conn.executed_inserts) == 4

    catchup_insert = conn.executed_inserts[-1]
    # args enqueue kanonik: [job_id, tenant, user, job_type, business_key, idempotency,
    #                        payload_ref, contract_version, priority, next_attempt_at, correlation]
    scheduled = yesterday + timedelta(days=1)
    assert catchup_insert[4] == f"inactivity_autonomous_generation:{scheduled.isoformat()}"
    assert catchup_insert[6] == f"postgres://inactivity_autonomous_generation/{scheduled.isoformat()}"
    assert catchup_insert[9] == now_utc  # next_attempt_at is immediate!

