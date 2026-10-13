"""Model domain notifikasi pengguna."""

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID, uuid4
from pydantic import BaseModel, Field, ConfigDict
from abc import ABC, abstractmethod

class Notification(BaseModel):
    """
    In-App Notification DTO mapping to the notifications table.
    """
    model_config = ConfigDict(frozen=True)
    
    id: UUID = Field(default_factory=uuid4)
    tenant_id: UUID
    user_id: UUID
    event_type: str
    title: str
    body: str
    deep_link: Optional[str] = None
    read_at: Optional[datetime] = None
    correlation_id: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class NotificationDelivery(BaseModel):
    """
    Tracking record for a push delivery attempt.
    """
    model_config = ConfigDict(frozen=True)
    
    id: UUID = Field(default_factory=uuid4)
    notification_id: UUID
    device_id: Optional[str] = None
    status: str = "pending"
    attempt_count: int = 0
    next_attempt_at: Optional[datetime] = None
    last_error: Optional[str] = None
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class NotificationRepository(ABC):
    """
    Port for persisting notifications and deliveries.
    """
    
    @abstractmethod
    async def save_notification(self, notification: Notification) -> None:
        """Menyimpan notifikasi baru ke penyimpanan."""
        pass

    @abstractmethod
    async def get_delivery_attempt_count(self, notification_id: UUID) -> int:
        """Mengambil jumlah percobaan pengiriman notifikasi yang sudah tercatat."""
        pass

    @abstractmethod
    async def save_delivery_attempt(self, delivery: NotificationDelivery) -> None:
        """Menyimpan satu percobaan pengiriman notifikasi ke penyimpanan."""
        pass

class PushDeliveryPort(ABC):
    """
    Port for external push notification services (e.g. FCM/APN).
    """
    
    @abstractmethod
    async def send_push(self, notification: Notification) -> bool:
        """
        Attempts to push a notification.
        Raises an exception or returns False on failure.
        Returns True on success.
        """
