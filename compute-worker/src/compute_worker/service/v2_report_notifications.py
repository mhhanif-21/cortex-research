"""Notifikasi laporan v2 setelah commit yang didukung batas inbox yang ada."""

from __future__ import annotations

from uuid import UUID, uuid4

from compute_worker.domain.job import Job
from compute_worker.domain.notification import (
    Notification,
    NotificationDelivery,
    NotificationRepository,
    PushDeliveryPort,
)
from compute_worker.domain.report_keys import require_report_paper_id
from compute_worker.domain.report_notification import (
    ReportNotificationDetails,
)
from compute_worker.repository.notification_writer import insert_notification
from compute_worker.service.notification_service import NotificationService
from compute_worker.service.report_notification_service import ReportNotificationService
from compute_worker.service.v2_report_persistence import V2ReportPublication


class AsyncpgNotificationRepository(NotificationRepository):
    """Persist the in-app fallback event without requiring a push provider."""

    def __init__(self, pool) -> None:
        """Mengikat pool untuk operasi AsyncpgNotificationRepository."""
        self._pool = pool

    async def save_notification(self, notification: Notification) -> None:
        """Menyimpan notifikasi baru ke database."""
        async with self._pool.acquire() as conn:
            await insert_notification(
                conn,
                tenant_id=notification.tenant_id,
                user_id=notification.user_id,
                event_type=notification.event_type,
                title=notification.title,
                body=notification.body,
                deep_link=notification.deep_link,
                correlation_id=UUID(notification.correlation_id),
                read_at=notification.read_at,
                created_at=notification.created_at,
                notification_id=notification.id,
            )

    async def get_delivery_attempt_count(self, notification_id: UUID) -> int:
        """Mengambil jumlah percobaan pengiriman notifikasi dari database."""
        async with self._pool.acquire() as conn:
            count = await conn.fetchval(
                """
                SELECT COALESCE(MAX(attempt_count), 0)
                FROM notification_deliveries
                WHERE notification_id = $1
                """,
                notification_id,
            )
        return int(count or 0)

    async def save_delivery_attempt(self, delivery: NotificationDelivery) -> None:
        # The current Worker has no push adapter/device binding.  The inbox
        # row is already durable; T03 owns FCM/APNs delivery integration.
        """Menyimpan satu percobaan pengiriman notifikasi ke database."""
        if delivery.device_id is None:
            return
        now = delivery.updated_at
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO notification_deliveries
                    (id, notification_id, device_id, status, attempt_count,
                     next_attempt_at, last_error, created_at, updated_at, version)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $8, 1)
                ON CONFLICT (notification_id, device_id) DO UPDATE SET
                    status = EXCLUDED.status,
                    attempt_count = EXCLUDED.attempt_count,
                    next_attempt_at = EXCLUDED.next_attempt_at,
                    last_error = EXCLUDED.last_error,
                    updated_at = EXCLUDED.updated_at,
                    version = notification_deliveries.version + 1
                """,
                delivery.id,
                delivery.notification_id,
                delivery.device_id,
                delivery.status,
                delivery.attempt_count,
                delivery.next_attempt_at,
                delivery.last_error,
                now,
            )


class PersistOnlyPushDelivery(PushDeliveryPort):
    """Explicitly defer device push until the Android integration task."""

    async def send_push(self, notification: Notification) -> bool:
        """Mengirim push yang hanya mencatat percobaan tanpa adapter perangkat."""
        del notification
        return False


class AsyncpgV2ReportNotificationDetailsProvider:
    """Resolve only canonical paper identity for safe report notifications."""

    def __init__(self, pool) -> None:
        """Mengikat pool untuk operasi AsyncpgV2ReportNotificationDetailsProvider."""
        self._pool = pool

    async def for_completion(
        self, outcome: V2ReportPublication, job: Job
    ) -> ReportNotificationDetails:
        """Mengumpulkan detail notifikasi untuk laporan v2 yang berhasil."""
        paper_id = require_report_paper_id(job.business_key)
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT p.arxiv_id, p.title, r.id AS report_id
                FROM papers p
                LEFT JOIN reports r ON r.paper_id = p.id
                    AND r.job_id = $4 AND r.deleted_at IS NULL
                WHERE p.id = $1 AND p.tenant_id = $2 AND p.user_id = $3
                """,
                paper_id,
                job.tenant_id,
                job.user_id,
                job.id,
            )
        if row is None or row["report_id"] is None:
            raise ValueError("committed v2 report identity is unavailable")
        if outcome.paper_id != paper_id:
            raise ValueError("notification publication paper does not match job")
        return self._details(row, job, report_id=row["report_id"])

    async def for_failure(self, job: Job) -> ReportNotificationDetails:
        """Mengumpulkan detail notifikasi untuk kegagalan laporan v2."""
        paper_id = require_report_paper_id(job.business_key)
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT arxiv_id, title
                FROM papers
                WHERE id = $1 AND tenant_id = $2 AND user_id = $3
                """,
                paper_id,
                job.tenant_id,
                job.user_id,
            )
        if row is None:
            raise ValueError("failed v2 paper identity is unavailable")
        return self._details(row, job, report_id=None)

    @staticmethod
    def _details(row, job: Job, *, report_id: UUID | None) -> ReportNotificationDetails:
        """Membaca judul dan identitas paper untuk notifikasi laporan scoped."""
        return ReportNotificationDetails(
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            job_id=job.id,
            arxiv_id=str(row["arxiv_id"]),
            title=str(row["title"]),
            correlation_id=job.correlation_id or uuid4(),
            report_id=report_id,
        )


class AsyncpgV2ReportNotificationAdapter:
    """Use the existing report notification service after durable outcomes."""

    def __init__(self, pool) -> None:
        """Mengikat pool untuk operasi AsyncpgV2ReportNotificationAdapter."""
        notification_service = NotificationService(
            AsyncpgNotificationRepository(pool),
            PersistOnlyPushDelivery(),
        )
        self._service = ReportNotificationService(
            notification_service,
            AsyncpgV2ReportNotificationDetailsProvider(pool),
        )

    async def notify_report_complete(
        self, publication: V2ReportPublication, job: Job
    ) -> Notification:
        """Mengirim notifikasi penyelesaian laporan v2 melalui layanan notifikasi."""
        return await self._service.notify_report_complete(publication, job)

    async def notify_report_failed(self, job: Job) -> Notification | None:
        """Mengirim notifikasi kegagalan laporan v2 bila jenis job sesuai."""
        if job.type not in {"report_generation_v2", "custom_format_report"}:
            return None
        return await self._service.notify_report_failed(job)


__all__ = [
    "AsyncpgNotificationRepository",
    "AsyncpgV2ReportNotificationAdapter",
    "AsyncpgV2ReportNotificationDetailsProvider",
    "PersistOnlyPushDelivery",
]
