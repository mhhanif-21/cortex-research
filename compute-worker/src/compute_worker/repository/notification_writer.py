"""Helper kanonik penulisan notifikasi in-app pada transaksi pemanggil."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4


async def insert_notification(
    connection: Any,
    *,
    tenant_id: UUID,
    user_id: UUID,
    event_type: str,
    title: str,
    body: str,
    deep_link: str | None = None,
    correlation_id: UUID | None = None,
    read_at: datetime | None = None,
    created_at: datetime | None = None,
    notification_id: UUID | None = None,
) -> UUID:
    """Menyisipkan satu notifikasi kanonik dan mengembalikan identifier barisnya.

    Pemanggil menyediakan koneksi yang sudah berada di dalam transaksinya agar
    semantik atomik setiap jalur notifikasi tetap sama.
    """

    row_id = notification_id or uuid4()
    created = created_at or datetime.now(timezone.utc)
    await connection.execute(
        """
        INSERT INTO notifications
            (id, tenant_id, user_id, event_type, title, body, deep_link,
             read_at, correlation_id, created_at, updated_at, version)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $10, 1)
        ON CONFLICT (id) DO NOTHING
        """,
        row_id,
        tenant_id,
        user_id,
        event_type,
        title,
        body,
        deep_link,
        read_at,
        correlation_id,
        created,
    )
    return row_id


__all__ = ["insert_notification"]
