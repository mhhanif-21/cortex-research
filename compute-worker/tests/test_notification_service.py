import pytest
from uuid import uuid4
from datetime import datetime, timezone

from compute_worker.domain.notification import (
    Notification,
    NotificationDelivery,
    NotificationRepository,
    PushDeliveryPort
)
from compute_worker.service.notification_service import NotificationService

class FakeNotificationRepository(NotificationRepository):
    def __init__(self):
        self.notifications = {}
        self.deliveries = {}
        self.attempt_counts = {}

    async def save_notification(self, notification: Notification) -> None:
        self.notifications[notification.id] = notification
        if notification.id not in self.attempt_counts:
            self.attempt_counts[notification.id] = 0

    async def get_delivery_attempt_count(self, notification_id) -> int:
        return self.attempt_counts.get(notification_id, 0)

    async def save_delivery_attempt(self, delivery: NotificationDelivery) -> None:
        self.deliveries[delivery.id] = delivery
        # increment simple counter for mock
        self.attempt_counts[delivery.notification_id] = delivery.attempt_count

class FakePushDeliveryPort(PushDeliveryPort):
    def __init__(self, fail_on_push=False, error_to_raise=None):
        self.fail_on_push = fail_on_push
        self.error_to_raise = error_to_raise
        self.called = False

    async def send_push(self, notification: Notification) -> bool:
        self.called = True
        if self.error_to_raise:
            raise self.error_to_raise
        if self.fail_on_push:
            return False
        return True

@pytest.fixture
def repo():
    return FakeNotificationRepository()

@pytest.fixture
def base_notification():
    return Notification(
        tenant_id=uuid4(),
        user_id=uuid4(),
        event_type="daily_ready",
        title="Your list is ready",
        body="Review your papers.",
        correlation_id="job-abc"
    )

@pytest.mark.asyncio
async def test_event_persisted_before_push(repo, base_notification):
    """TC-001: event persisted before push"""
    push_port = FakePushDeliveryPort()
    service = NotificationService(repo, push_port)

    await service.dispatch_notification(base_notification)

    assert base_notification.id in repo.notifications
    assert push_port.called is True

@pytest.mark.asyncio
async def test_push_failure_does_not_fail_domain_job(repo, base_notification):
    """TC-002: push failure does not fail domain job"""
    # Force an exception from push
    push_port = FakePushDeliveryPort(error_to_raise=Exception("Network Timeout"))
    service = NotificationService(repo, push_port)

    # Should not raise exception
    await service.dispatch_notification(base_notification)
    
    assert base_notification.id in repo.notifications
    assert repo.attempt_counts[base_notification.id] == 1
    
    # Check that a failed delivery was recorded
    deliveries = list(repo.deliveries.values())
    assert len(deliveries) == 1
    assert deliveries[0].status == "failed"
    assert deliveries[0].last_error == "provider_exception"

@pytest.mark.asyncio
async def test_retry_count_bounded(repo, base_notification):
    """TC-003: retry count bounded"""
    push_port = FakePushDeliveryPort()
    service = NotificationService(repo, push_port)

    # Artificially set attempt count to max
    repo.notifications[base_notification.id] = base_notification
    repo.attempt_counts[base_notification.id] = 3

    await service.dispatch_notification(base_notification)
    
    # Push should not have been called because limit is reached
    assert push_port.called is False
    assert repo.attempt_counts[base_notification.id] == 3

@pytest.mark.asyncio
async def test_correlation_id_required(repo):
    """TC-004: correlation ID required"""
    push_port = FakePushDeliveryPort()
    service = NotificationService(repo, push_port)

    invalid_notification = Notification(
        tenant_id=uuid4(),
        user_id=uuid4(),
        event_type="daily_ready",
        title="Title",
        body="Body",
        correlation_id=""
    )

    with pytest.raises(ValueError, match="correlation_id is required"):
        await service.dispatch_notification(invalid_notification)
