"""Layanan pembuatan dan pengiriman notifikasi pengguna."""

import logging

from compute_worker.domain.notification import (
    Notification,
    NotificationDelivery,
    NotificationRepository,
    PushDeliveryPort
)

logger = logging.getLogger(__name__)

class NotificationService:
    """Layanan pengiriman notifikasi beserta kebijakan percobaan ulang."""
    def __init__(self, repository: NotificationRepository, push_port: PushDeliveryPort):
        self.repository = repository
        self.push_port = push_port
        self.MAX_ATTEMPTS = 3

    async def dispatch_notification(self, notification: Notification) -> None:
        """
        Dispatches a notification by first persisting it to ensure fallback existence, 
        and then attempting best-effort push delivery.
        Provider failures do not crash or propagate upstream.
        """
        
        # 1. Validation (SA-003)
        if not notification.correlation_id:
            raise ValueError("correlation_id is required for audit traceability")

        # 2. Persist before push (IC-NOTIF-001)
        await self.repository.save_notification(notification)

        # 3. Check bounded retry limit
        attempt_count = await self.repository.get_delivery_attempt_count(notification.id)
        if attempt_count >= self.MAX_ATTEMPTS:
            logger.warning(f"Notification {notification.id} reached max push attempts ({self.MAX_ATTEMPTS}). Skipping.")
            return

        # 4. Best-effort push attempt
        delivery = NotificationDelivery(
            notification_id=notification.id,
            attempt_count=attempt_count + 1
        )
        
        try:
            success = await self.push_port.send_push(notification)
            if success:
                delivery = NotificationDelivery(
                    id=delivery.id,
                    notification_id=delivery.notification_id,
                    status="success",
                    attempt_count=delivery.attempt_count
                )
            else:
                delivery = NotificationDelivery(
                    id=delivery.id,
                    notification_id=delivery.notification_id,
                    status="failed",
                    last_error="Provider returned False",
                    attempt_count=delivery.attempt_count
                )
        except Exception:
            # Isolate provider failures to not crash domain job
            logger.error(
                "Push delivery failed",
                extra={
                    "notification_id": str(notification.id),
                    "error_category": "provider_exception",
                },
            )
            delivery = NotificationDelivery(
                id=delivery.id,
                notification_id=delivery.notification_id,
                status="failed",
                last_error="provider_exception",
                attempt_count=delivery.attempt_count
            )

        # Record delivery attempt
        await self.repository.save_delivery_attempt(delivery)
