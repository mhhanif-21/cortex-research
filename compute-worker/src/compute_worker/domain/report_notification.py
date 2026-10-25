"""Pabrik peristiwa penyelesaian dan kegagalan terminal laporan yang aman privasi."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
from uuid import NAMESPACE_URL, UUID, uuid5

from compute_worker.domain.notification import Notification

REPORT_COMPLETE_EVENT = "report_complete"
REPORT_FAILED_EVENT = "report_failed"


@dataclass(frozen=True)
class ReportNotificationDetails:
    """Identitas paper dan scope pemilik untuk menyusun notifikasi outcome laporan."""

    tenant_id: UUID
    user_id: UUID
    job_id: UUID
    arxiv_id: str
    title: str
    correlation_id: UUID
    report_id: Optional[UUID] = None

    def __post_init__(self) -> None:
        """Memvalidasi field dan invariant ReportNotificationDetails setelah objek dibentuk."""
        if not self.arxiv_id.strip():
            raise ValueError("arxiv_id is required")
        if not self.title.strip():
            raise ValueError("title is required")


class ReportNotificationFactory:
    """Create contract-shaped notifications for terminal report outcomes."""

    _NAMESPACE = NAMESPACE_URL

    @classmethod
    def complete(cls, details: ReportNotificationDetails) -> Notification:
        """Build a completion event without including report content or signal data."""
        return cls._build(
            details,
            event_type=REPORT_COMPLETE_EVENT,
            title="Laporan selesai",
            body=(
                f'Laporan untuk paper "{details.title}" '
                f"({details.arxiv_id}) selesai dibuat."
            ),
            deep_link=f"/reports/{details.report_id}" if details.report_id else None,
        )

    @classmethod
    def failed(cls, details: ReportNotificationDetails) -> Notification:
        """Build a terminal-failure event with the exact paper identity required by FR-GEN-011."""
        return cls._build(
            details,
            event_type=REPORT_FAILED_EVENT,
            title="Pembuatan laporan gagal",
            body=(
                f'Pembuatan laporan untuk paper "{details.title}" '
                f"({details.arxiv_id}) gagal."
            ),
            deep_link=f"/papers/{details.arxiv_id}",
        )

    @classmethod
    def _build(
        cls,
        details: ReportNotificationDetails,
        *,
        event_type: str,
        title: str,
        body: str,
        deep_link: Optional[str],
    ) -> Notification:
        """Membangun notifikasi laporan dengan identitas paper dan scope pemilik tervalidasi."""
        notification_id = uuid5(
            cls._NAMESPACE,
            f"cortex-research:{event_type}:{details.job_id}",
        )
        return Notification(
            id=notification_id,
            tenant_id=details.tenant_id,
            user_id=details.user_id,
            event_type=event_type,
            title=title,
            body=body,
            deep_link=deep_link,
            correlation_id=str(details.correlation_id),
        )


__all__ = [
    "REPORT_COMPLETE_EVENT",
    "REPORT_FAILED_EVENT",
    "ReportNotificationDetails",
    "ReportNotificationFactory",
]
