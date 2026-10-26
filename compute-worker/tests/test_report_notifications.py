"""Pengujian notifikasi laporan dan urutan hook setelah completion lease yang sah."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from compute_worker.domain.job import Job, JobOutcome, JobStatus
from compute_worker.domain.report_notification import (
    REPORT_COMPLETE_EVENT,
    REPORT_FAILED_EVENT,
    ReportNotificationDetails,
    ReportNotificationFactory,
)
from compute_worker.service.artifact_writer import ArtifactWriter
from compute_worker.service.lease_manager import LeaseManager
from compute_worker.service.report_notification_service import ReportNotificationService


def _job(*, job_type: str = "report_generation") -> Job:
    """Membentuk job notifikasi yang memiliki lease aktif milik worker penguji."""
    now = datetime.now(timezone.utc)
    return Job(
        job_id=uuid4(),
        tenant_id=uuid4(),
        user_id=uuid4(),
        job_type=job_type,
        business_key="2401.12345",
        status=JobStatus.RUNNING,
        lease_owner="worker-s5-t08",
        lease_expires_at=now + timedelta(minutes=30),
        heartbeat_at=now,
        correlation_id=uuid4(),
        created_at=now,
        updated_at=now,
    )


def _details(job: Job) -> ReportNotificationDetails:
    return ReportNotificationDetails(
        tenant_id=job.tenant_id,
        user_id=job.user_id,
        job_id=job.id,
        arxiv_id="2401.12345",
        title="A Paper With Exact Title",
        correlation_id=job.correlation_id,
    )


def test_factory_builds_privacy_safe_completion_event():
    job = _job()

    first = ReportNotificationFactory.complete(_details(job))
    second = ReportNotificationFactory.complete(_details(job))

    assert first.id == second.id
    assert first.event_type == REPORT_COMPLETE_EVENT
    assert "A Paper With Exact Title" in first.body
    assert "2401.12345" in first.body
    assert first.deep_link is None
    assert "prompt" not in first.body.lower()
    assert "signal" not in first.body.lower()


def test_factory_builds_terminal_failure_with_exact_paper_identity():
    job = _job()

    notification = ReportNotificationFactory.failed(_details(job))

    assert notification.event_type == REPORT_FAILED_EVENT
    assert "A Paper With Exact Title" in notification.body
    assert "2401.12345" in notification.body
    assert notification.deep_link == "/papers/2401.12345"


class RecordingNotificationService:
    def __init__(self):
        self.notifications = []

    async def dispatch_notification(self, notification):
        self.notifications.append(notification)


class StaticDetailsProvider:
    def __init__(self, details):
        self.details = details

    async def for_completion(self, outcome, job):
        return self.details

    async def for_failure(self, job):
        return self.details


@pytest.mark.asyncio
async def test_report_notification_service_dispatches_completion_and_failure():
    job = _job()
    recorder = RecordingNotificationService()
    service = ReportNotificationService(recorder, StaticDetailsProvider(_details(job)))

    await service.notify_report_complete(object(), job)
    await service.notify_report_failed(job)

    assert [item.event_type for item in recorder.notifications] == [
        REPORT_COMPLETE_EVENT,
        REPORT_FAILED_EVENT,
    ]


class FakeArtifactRepository:
    def __init__(self):
        self.committed = False

    async def persist_success(self, outcome, job, worker_id, now):
        self.committed = True
        return JobOutcome.SUCCEEDED


class CompletionHook:
    def __init__(self, repository):
        self.repository = repository
        self.called_after_commit = False

    async def notify_report_complete(self, outcome, job):
        self.called_after_commit = self.repository.committed


class StubValidatedOutcome:
    def __init__(self, job):
        self.job_id = job.id
        self.tenant_id = job.tenant_id
        self.user_id = job.user_id

    def validate(self):
        return None


@pytest.mark.asyncio
async def test_artifact_writer_notifies_only_after_success_commit():
    job = _job()
    repository = FakeArtifactRepository()
    hook = CompletionHook(repository)

    result = await ArtifactWriter(
        repository,
        "worker-s5-t08",
        report_notifier=hook,
    ).persist_report(StubValidatedOutcome(job), job)

    assert result == JobOutcome.SUCCEEDED
    assert hook.called_after_commit is True


class FakeJobRepository:
    def __init__(self, job):
        self.job = job
        self.completed = False

    async def reclaim_expired(self, now):
        return 0

    async def claim_next(self, worker_id, now):
        if self.job is None:
            return None
        job, self.job = self.job, None
        return job

    async def complete_atomically(self, job, outcome, error_reason=None):
        """Mencatat outcome dan mengembalikan keberhasilan completion untuk hook."""
        self.completed = outcome == JobOutcome.FAILED
        return True


class FailingRouter:
    async def route_and_handle(self, job, context):
        return JobOutcome.FAILED


class FailureHook:
    def __init__(self, repository):
        self.repository = repository
        self.called_after_commit = False

    async def notify_report_failed(self, job):
        self.called_after_commit = self.repository.completed


@pytest.mark.asyncio
async def test_lease_manager_notifies_terminal_report_failure_after_commit():
    """Notifikasi kegagalan hanya dipanggil setelah completion terminal tersimpan."""
    job = _job()
    repository = FakeJobRepository(job)
    hook = FailureHook(repository)

    processed = await LeaseManager(
        repository,
        FailingRouter(),
        "worker-s5-t08",
        report_notifier=hook,
    ).execute_bounded_loop(max_jobs=1)

    assert processed == 1
    assert hook.called_after_commit is True


@pytest.mark.asyncio
async def test_notification_hook_failure_does_not_change_terminal_outcome():
    """Kegagalan pengiriman notifikasi tidak mengganti outcome terminal tersimpan."""
    job = _job()
    repository = FakeJobRepository(job)

    class ExplodingHook:
        async def notify_report_failed(self, job):
            raise RuntimeError("provider unavailable")

    processed = await LeaseManager(
        repository,
        FailingRouter(),
        "worker-s5-t08",
        report_notifier=ExplodingHook(),
    ).execute_bounded_loop(max_jobs=1)

    assert processed == 1
    assert repository.completed is True
