"""Docker/PostgreSQL S5-E03 audit and notification redaction regression."""

from __future__ import annotations

import json
import logging
from uuid import uuid4

import pytest

from compute_worker.domain.job import JobOutcome
from compute_worker.domain.notification import (
    Notification,
    NotificationDelivery,
    NotificationRepository,
    PushDeliveryPort,
)
from compute_worker.repository.job_repository import WorkerJobRepository
from compute_worker.service.lease_manager import LeaseManager
from compute_worker.service.notification_service import NotificationService

from test_job_repository import setup_job


SENSITIVE_MARKER = "synthetic-secret-prompt-response-cot"


class _ThrowingRouter:
    async def route_and_handle(self, job, context):
        raise RuntimeError(f"provider payload {SENSITIVE_MARKER} api_key=synthetic")


class _FakeNotificationRepository(NotificationRepository):
    def __init__(self):
        self.notifications = {}
        self.deliveries = []
        self.attempt_counts = {}

    async def save_notification(self, notification: Notification) -> None:
        self.notifications[notification.id] = notification
        self.attempt_counts.setdefault(notification.id, 0)

    async def get_delivery_attempt_count(self, notification_id) -> int:
        return self.attempt_counts.get(notification_id, 0)

    async def save_delivery_attempt(self, delivery: NotificationDelivery) -> None:
        self.deliveries.append(delivery)
        self.attempt_counts[delivery.notification_id] = delivery.attempt_count


class _ThrowingPush(PushDeliveryPort):
    async def send_push(self, notification: Notification) -> bool:
        raise RuntimeError(f"push payload {SENSITIVE_MARKER} api_key=synthetic")


def _notification() -> Notification:
    return Notification(
        tenant_id=uuid4(),
        user_id=uuid4(),
        event_type="report_failed",
        title="Synthetic report failed",
        body="A synthetic report failed.",
        correlation_id=str(uuid4()),
    )


@pytest.mark.asyncio
async def test_s5_e03_worker_exception_does_not_enter_logs_or_job_event(db_pool, caplog):
    """Worker logs and persisted job events contain typed reason only."""
    caplog.set_level(logging.ERROR)
    repository = WorkerJobRepository(db_pool)
    job_id = await setup_job(db_pool, status="queued")

    processed = await LeaseManager(
        repository,
        _ThrowingRouter(),
        "worker-s5-e03",
    ).execute_bounded_loop(max_jobs=1)

    assert processed == 1
    assert SENSITIVE_MARKER not in caplog.text

    async with db_pool.acquire() as conn:
        job_row = await conn.fetchrow(
            "SELECT status, error_reason FROM job_queue WHERE job_id = $1",
            job_id,
        )
        event_row = await conn.fetchrow(
            "SELECT payload FROM job_events WHERE job_id = $1 ORDER BY created_at DESC LIMIT 1",
            job_id,
        )

    payload = event_row["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)
    assert job_row["status"] == "failed"
    assert job_row["error_reason"] == "worker_exception"
    assert payload["error_reason"] == "worker_exception"
    assert SENSITIVE_MARKER not in json.dumps(payload)


@pytest.mark.asyncio
async def test_s5_e03_push_exception_does_not_enter_log_or_delivery_reason(caplog):
    """Push failure remains non-fatal without retaining provider exception text."""
    caplog.set_level(logging.ERROR)
    repository = _FakeNotificationRepository()
    service = NotificationService(repository, _ThrowingPush())

    await service.dispatch_notification(_notification())

    assert SENSITIVE_MARKER not in caplog.text
    assert len(repository.deliveries) == 1
    assert repository.deliveries[0].last_error == "provider_exception"
