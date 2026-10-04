"""Post-commit report notification orchestration.

This module separates paper identity lookup from event construction and push
delivery.  Callers invoke it only after the source job transaction commits;
delivery or context failures are allowed to be handled by the caller without
changing the already-recorded report/job outcome.
"""

from __future__ import annotations

from typing import Protocol

from compute_worker.domain.job import Job
from compute_worker.domain.report_notification import (
    ReportNotificationDetails,
    ReportNotificationFactory,
)
from compute_worker.domain.notification import Notification
from compute_worker.service.artifact_writer import ValidatedReport
from compute_worker.service.notification_service import NotificationService


class ReportNotificationDetailsProvider(Protocol):
    """Resolve canonical paper identity within the current tenant/user scope."""

    async def for_completion(
        self, outcome: ValidatedReport, job: Job
    ) -> ReportNotificationDetails:
        """Return identity for a committed report completion."""

    async def for_failure(self, job: Job) -> ReportNotificationDetails:
        """Return identity for a terminal report failure."""


class ReportNotificationService:
    """Create and dispatch report events through the existing notification port."""

    def __init__(
        self,
        notification_service: NotificationService,
        details_provider: ReportNotificationDetailsProvider,
    ) -> None:
        self._notification_service = notification_service
        self._details_provider = details_provider

    async def notify_report_complete(
        self, outcome: ValidatedReport, job: Job
    ) -> Notification:
        """Persist and best-effort deliver a completion event after report commit."""
        details = await self._details_provider.for_completion(outcome, job)
        notification = ReportNotificationFactory.complete(details)
        await self._notification_service.dispatch_notification(notification)
        return notification

    async def notify_report_failed(self, job: Job) -> Notification:
        """Persist and best-effort deliver a terminal-failure event after job commit."""
        details = await self._details_provider.for_failure(job)
        notification = ReportNotificationFactory.failed(details)
        await self._notification_service.dispatch_notification(notification)
        return notification


__all__ = ["ReportNotificationDetailsProvider", "ReportNotificationService"]
