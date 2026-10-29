"""Durable inbox adapter; push delivery is intentionally best-effort."""
from __future__ import annotations

import base64
import binascii
import json
from datetime import date, datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4
from core_service.infrastructure.runtime_bindings import get_runtime_binding, set_runtime_binding

NOTIFICATION_RETENTION_HOURS = 24
DEFAULT_NOTIFICATION_PAGE_SIZE = 25
MAX_NOTIFICATION_PAGE_SIZE = 100


class InvalidNotificationCursorError(ValueError):
    """The notification inbox cursor is malformed or no longer valid."""


def encode_notification_cursor(created_at: datetime, notification_id: UUID) -> str:
    """Encode the stable `(created_at, id)` keyset position of the inbox."""

    payload = json.dumps(
        {
            "v": 1,
            "created_at": created_at.astimezone(timezone.utc).isoformat(),
            "id": str(notification_id),
        },
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def decode_notification_cursor(value: str | None) -> tuple[datetime, UUID] | None:
    """Decode and validate an inbox cursor without accepting SQL fragments."""

    if value is None:
        return None
    if not value or len(value) > 512:
        raise InvalidNotificationCursorError("invalid notification cursor")
    try:
        padding = "=" * (-len(value) % 4)
        payload = json.loads(base64.urlsafe_b64decode((value + padding).encode("ascii")))
        if payload.get("v") != 1:
            raise ValueError("unsupported cursor version")
        created_at = datetime.fromisoformat(str(payload["created_at"]))
        if created_at.tzinfo is None:
            raise ValueError("cursor timestamp must include timezone")
        notification_id = UUID(str(payload["id"]))
    except (
        AttributeError,
        binascii.Error,
        UnicodeError,
        TypeError,
        ValueError,
        KeyError,
        json.JSONDecodeError,
    ) as exc:
        raise InvalidNotificationCursorError("invalid notification cursor") from exc
    return created_at.astimezone(timezone.utc), notification_id


def _daily_list_date(deep_link: object) -> str | None:
    """Extract the daily-list date marker used as the reminder idempotency key."""

    if not isinstance(deep_link, str):
        return None
    marker = "/daily-lists/"
    if marker not in deep_link:
        return None
    candidate = deep_link.split(marker, 1)[1].split("?", 1)[0].strip("/")
    return candidate or None


class AsyncpgNotificationRepository:
    """Reads and writes tenant-scoped in-app notification events."""

    def __init__(self, pool: Any) -> None:
        """Mengikat pool untuk operasi AsyncpgNotificationRepository."""
        self._pool = pool

    async def list_page(
        self,
        tenant_id: str,
        user_id: str,
        cursor: str | None = None,
        page_size: int = DEFAULT_NOTIFICATION_PAGE_SIZE,
    ) -> dict[str, Any]:
        """Return one keyset page enriched with age routing and LLM selection titles."""

        if not 1 <= page_size <= MAX_NOTIFICATION_PAGE_SIZE:
            raise ValueError("page_size must be 1..100")
        cursor_value = decode_notification_cursor(cursor)
        tenant, user = UUID(tenant_id), UUID(user_id)
        args: list[object] = [tenant, user]
        cursor_clause = ""
        if cursor_value is not None:
            args.extend([cursor_value[0], cursor_value[1]])
            cursor_clause = "AND (n.created_at, n.id) < ($3, $4)"
        # Duplikat pengingat harian lama disembunyikan; satu pengingat per tanggal.
        query = f"""
            SELECT n.id, n.event_type, n.title, n.body, n.deep_link, n.read_at,
                   n.correlation_id, n.created_at
            FROM notifications n
            WHERE n.tenant_id = $1 AND n.user_id = $2
              {cursor_clause}
              AND (
                n.event_type <> 'daily_reminder'
                OR n.id = (
                    SELECT newest.id FROM notifications newest
                    WHERE newest.tenant_id = n.tenant_id AND newest.user_id = n.user_id
                      AND newest.event_type = 'daily_reminder'
                      AND newest.deep_link IS NOT DISTINCT FROM n.deep_link
                    ORDER BY newest.created_at DESC, newest.id DESC
                    LIMIT 1
                )
              )
            ORDER BY n.created_at DESC, n.id DESC
            LIMIT ${len(args) + 1}
        """
        args.append(page_size + 1)
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(query, *args)
            titles = await self._llm_selected_titles(conn, tenant, user, rows)
            skipped = await self._llm_selected_titles(conn, tenant, user, rows, selected=False)
            windows = await self._daily_windows(conn, tenant, user, rows)
            unread_count = await conn.fetchval(
                "SELECT count(*) FROM notifications WHERE tenant_id=$1 AND user_id=$2 AND read_at IS NULL",
                tenant, user,
            )

        has_more = len(rows) > page_size
        selected = rows[:page_size]
        now = datetime.now(timezone.utc)
        items = [self._serialize(row, titles, now, skipped) for row in selected]
        for item in items:
            window = windows.get(_daily_list_date(item["deep_link"]))
            if window is not None:
                item["daily_list_can_select"] = window["can_select"]
                item["selection_expires_at"] = window["expires_at"]
                item["is_expired"] = not window["can_select"]
        next_cursor = None
        if has_more and selected:
            last = selected[-1]
            next_cursor = encode_notification_cursor(last["created_at"], last["id"])
        return {"items": items, "next_cursor": next_cursor, "unread_count": int(unread_count or 0)}

    async def _llm_selected_titles(
        self, conn: Any, tenant: UUID, user: UUID, rows: list[Any], *, selected: bool = True
    ) -> dict[str, list[str]]:
        """Load every LLM-selected paper title for inactivity notifications on this page."""

        relevant = [row for row in rows if str(row["event_type"]) == "inactivity_papers_selected"]
        if not relevant:
            return {}
        correlation_ids = [
            row["correlation_id"] for row in relevant if row["correlation_id"] is not None
        ]
        local_dates = [
            date.fromisoformat(date_value)
            for date_value in (_daily_list_date(row["deep_link"]) for row in relevant)
            if date_value is not None
        ]
        if not correlation_ids and not local_dates:
            return {}
        title_rows = await conn.fetch(
            """
            SELECT run.correlation_id, run.local_date, paper.title, item.selection_rank
            FROM inactivity_generation_items item
            JOIN inactivity_generation_runs run ON run.id = item.run_id
            JOIN papers paper ON paper.id = item.paper_id
            WHERE item.tenant_id = $1 AND item.user_id = $2 AND item.selected = $5
              AND (
                run.correlation_id = ANY($3::uuid[])
                OR run.local_date = ANY($4::date[])
              )
            ORDER BY run.local_date, item.selection_rank, paper.title
            """,
            tenant,
            user,
            correlation_ids,
            local_dates,
            selected,
        )
        titles: dict[str, list[str]] = {}
        for row in title_rows:
            for key in (
                str(row["correlation_id"]) if row["correlation_id"] is not None else None,
                str(row["local_date"]) if row["local_date"] is not None else None,
            ):
                if key is None:
                    continue
                bucket = titles.setdefault(key, [])
                title = str(row["title"]).strip()
                if title and title not in bucket:
                    bucket.append(title)
        return titles

    @staticmethod
    def _serialize(row: Any, titles: dict[str, list[str]], now: datetime, skipped: dict[str, list[str]] | None = None) -> dict[str, Any]:
        """Shape one notification with canonical id and 24-hour routing metadata."""

        created_at = row["created_at"]
        age = now - created_at.astimezone(timezone.utc)
        item: dict[str, Any] = {
            "id": str(row["id"]),
            "event_type": row["event_type"],
            "title": row["title"],
            "body": row["body"],
            "deep_link": row["deep_link"],
            "read_at": row["read_at"],
            "correlation_id": row["correlation_id"],
            "created_at": created_at,
            "age_hours": int(age.total_seconds() // 3600),
            "is_expired": age >= timedelta(hours=NOTIFICATION_RETENTION_HOURS),
        }
        if str(row["event_type"]) == "inactivity_papers_selected":
            item["paper_titles"] = titles.get(
                str(row["correlation_id"]) if row["correlation_id"] is not None else "",
                titles.get(str(_daily_list_date(row["deep_link"])), []),
            )
            skipped = skipped or {}
            item["skipped_paper_titles"] = skipped.get(
                str(row["correlation_id"]), skipped.get(str(_daily_list_date(row["deep_link"])), []),
            )
        return item

    async def _daily_windows(self, conn, tenant, user, rows) -> dict:
        """Membaca deadline daftar scoped agar umur notifikasi tidak menentukan hak memilih."""
        dates = {date.fromisoformat(value) for row in rows
                 if (value := _daily_list_date(row["deep_link"])) is not None}
        if not dates:
            return {}
        windows = await conn.fetch("""SELECT local_date, expires_at,
            (finalized_at IS NULL AND expires_at IS NOT NULL AND now()<expires_at
             AND status='active') AS can_select FROM daily_lists
            WHERE tenant_id=$1 AND user_id=$2 AND local_date=ANY($3::date[])""",
            tenant, user, list(dates))
        return {str(row["local_date"]): row for row in windows}

    async def mark_read(self, tenant_id: str, user_id: str, notification_id: UUID) -> None:
        """Menandai notifikasi sebagai telah dibaca."""
        result = await self._pool.execute(
            "UPDATE notifications SET read_at=COALESCE(read_at,now()),updated_at=now(),version=version+1 "
            "WHERE id=$1 AND tenant_id=$2 AND user_id=$3", notification_id, UUID(tenant_id), UUID(user_id)
        )
        if result == "UPDATE 0":
            raise LookupError("notification not found")

    async def mark_all_read(self, tenant_id: str, user_id: str) -> dict[str, int]:
        """Mark currently existing scoped unread events and preserve later arrivals."""
        tenant, user = UUID(tenant_id), UUID(user_id)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                cutoff = await conn.fetchval("SELECT statement_timestamp()")
                marked = await conn.fetch(
                    """
                    UPDATE notifications
                    SET read_at = $3, updated_at = $3, version = version + 1
                    WHERE tenant_id = $1 AND user_id = $2
                      AND read_at IS NULL AND created_at <= $3
                    RETURNING id
                    """,
                    tenant, user, cutoff,
                )
                unread_count = await conn.fetchval(
                    "SELECT count(*) FROM notifications WHERE tenant_id=$1 AND user_id=$2 AND read_at IS NULL",
                    tenant, user,
                )
        return {"marked_count": len(marked), "unread_count": int(unread_count or 0)}

    async def persist_before_push(self, tenant_id: str, user_id: str, *, event_type: str, title: str, body: str, deep_link: str | None, correlation_id: UUID | None) -> UUID:
        """Commit inbox event first. No push failure can roll this back."""
        notification_id = uuid4()
        await self._pool.execute(
            "INSERT INTO notifications(id,tenant_id,user_id,event_type,title,body,deep_link,correlation_id) VALUES($1,$2,$3,$4,$5,$6,$7,$8)",
            notification_id, UUID(tenant_id), UUID(user_id), event_type, title, body, deep_link, correlation_id,
        )
        return notification_id

    async def persist_daily_reminder_once(
        self, tenant_id: str, user_id: str, *, local_date: str, title: str, body: str, correlation_id: UUID | None
    ) -> UUID | None:
        """Insert one daily reminder per local date under an advisory lock, else return None."""

        tenant, user = UUID(tenant_id), UUID(user_id)
        deep_link = f"/daily-lists/{local_date}"
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtext($1), hashtext($2))",
                    f"daily_reminder:{tenant}",
                    str(user),
                )
                existing = await conn.fetchval(
                    "SELECT id FROM notifications WHERE tenant_id=$1 AND user_id=$2 "
                    "AND event_type='daily_reminder' AND deep_link=$3 LIMIT 1",
                    tenant, user, deep_link,
                )
                if existing is not None:
                    return None
                notification_id = uuid4()
                await conn.execute(
                    "INSERT INTO notifications(id,tenant_id,user_id,event_type,title,body,deep_link,correlation_id) "
                    "VALUES($1,$2,$3,'daily_reminder',$4,$5,$6,$7)",
                    notification_id, tenant, user, title, body, deep_link, correlation_id,
                )
                return notification_id

    async def persist_daily_summary(self, tenant_id: str, user_id: str, count: int, correlation_id: UUID | None) -> UUID:
        """Menyimpan notifikasi ringkasan harian autonomous."""
        if not 1 <= count <= 4:
            raise ValueError("daily summary count must be 1..4")
        return await self.persist_before_push(tenant_id, user_id, event_type="autonomous_summary_ready", title="Autonomous Summary Ready", body=f"{count} new autonomous summaries generated today", deep_link="/library?source=autonomous", correlation_id=correlation_id)


_repo: AsyncpgNotificationRepository | None = None
def set_notification_repo(repo: AsyncpgNotificationRepository | None) -> None:
    """Menetapkan repository notifikasi yang aktif."""
    global _repo
    if set_runtime_binding("notification_repo", repo):
        return
    _repo = repo
def get_notification_repo() -> AsyncpgNotificationRepository:
    """Mengambil repository notifikasi yang aktif."""
    repository = get_runtime_binding("notification_repo", _repo)
    if repository is None: raise RuntimeError("NotificationRepository not configured")
    return repository
