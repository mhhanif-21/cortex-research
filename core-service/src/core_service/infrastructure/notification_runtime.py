"""Durable inbox adapter; push delivery is intentionally best-effort."""
from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4


class AsyncpgNotificationRepository:
    """Reads and writes tenant-scoped in-app notification events."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def list(self, tenant_id: str, user_id: str) -> list[dict[str, Any]]:
        rows = await self._pool.fetch(
            "SELECT id,event_type,title,body,deep_link,read_at,correlation_id,created_at "
            "FROM notifications WHERE tenant_id=$1 AND user_id=$2 ORDER BY created_at DESC,id DESC",
            UUID(tenant_id), UUID(user_id),
        )
        return [{"notification_id": str(row["id"]), "event_type": row["event_type"], "title": row["title"], "body": row["body"], "deep_link": row["deep_link"], "read_at": row["read_at"], "correlation_id": row["correlation_id"], "created_at": row["created_at"]} for row in rows]

    async def mark_read(self, tenant_id: str, user_id: str, notification_id: UUID) -> None:
        result = await self._pool.execute(
            "UPDATE notifications SET read_at=COALESCE(read_at,now()),updated_at=now(),version=version+1 "
            "WHERE id=$1 AND tenant_id=$2 AND user_id=$3", notification_id, UUID(tenant_id), UUID(user_id)
        )
        if result == "UPDATE 0":
            raise LookupError("notification not found")

    async def persist_before_push(self, tenant_id: str, user_id: str, *, event_type: str, title: str, body: str, deep_link: str | None, correlation_id: UUID | None) -> UUID:
        """Commit inbox event first. No push failure can roll this back."""
        notification_id = uuid4()
        await self._pool.execute(
            "INSERT INTO notifications(id,tenant_id,user_id,event_type,title,body,deep_link,correlation_id) VALUES($1,$2,$3,$4,$5,$6,$7,$8)",
            notification_id, UUID(tenant_id), UUID(user_id), event_type, title, body, deep_link, correlation_id,
        )
        return notification_id

    async def persist_daily_summary(self, tenant_id: str, user_id: str, count: int, correlation_id: UUID | None) -> UUID:
        if not 1 <= count <= 4:
            raise ValueError("daily summary count must be 1..4")
        return await self.persist_before_push(tenant_id, user_id, event_type="autonomous_summary_ready", title="Autonomous Summary Ready", body=f"{count} new autonomous summaries generated today", deep_link="/library?source=autonomous", correlation_id=correlation_id)


_repo: AsyncpgNotificationRepository | None = None
def set_notification_repo(repo: AsyncpgNotificationRepository | None) -> None:
    global _repo; _repo = repo
def get_notification_repo() -> AsyncpgNotificationRepository:
    if _repo is None: raise RuntimeError("NotificationRepository not configured")
    return _repo
