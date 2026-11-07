"""Checkpoint Studio PostgreSQL dengan optimistic version dan fencing lease job existing."""

import json
from contextlib import contextmanager
from uuid import UUID

from persistence.format_studio import StudioConflictError, StudioNotFoundError, digest
from contracts.format_studio_identity import stamp_new_messages


class AsyncpgStudioStore:
    """Membawa satu snapshot room tanpa menahan transaksi selama panggilan provider."""

    def __init__(self, repository, room: dict, job, worker_id: str, provider):
        """Mengikat scope dan pemilik lease pada setiap penulisan checkpoint."""
        self.repository = repository
        self.room = room
        self.job = job
        self.worker_id = worker_id
        self.provider = provider
        self._busy = False
        self._message_count = len(room["messages"])

    def load(self, owner_id: str, room_id: str) -> dict:
        """Mengambil snapshot yang sudah diverifikasi oleh repository scoped."""
        if UUID(owner_id) != self.repository.user or UUID(room_id) != UUID(self.room["id"]):
            raise StudioNotFoundError("Studio room not found")
        return self.room

    @contextmanager
    def exclusive(self, owner_id, room_id):
        """Mencegah reentransi mesin; serialisasi lintas proses dijamin command dan lease DB."""
        self.load(owner_id, room_id)
        if self._busy:
            raise StudioConflictError("Studio room is busy")
        self._busy = True
        try:
            yield
        finally:
            self._busy = False

    async def checkpoint(self, room: dict) -> None:
        """Menyimpan hanya jika versi dan lease masih dimiliki worker ini."""
        stamp_new_messages(room, self._message_count)
        room["provider_health"] = {"cooldowns": self.provider.cooldowns, "failures": self.provider.failures,
                                   "failure_kinds": getattr(self.provider, "failure_kinds", {}),
                                   "last_request_at": getattr(self.provider, "last_request_at", 0.0)}
        publish = bool(room.get("published") and room.get("summary") and room["state"] == "published")
        stamp = digest(room["published"]) if publish else room.get("publication_stamp")
        publish = publish and stamp != room.get("publication_stamp")
        payload = json.dumps(dict(room, publication_stamp=stamp), ensure_ascii=False)
        if len(payload.encode()) > 16 * 1024 * 1024:
            raise StudioConflictError("Studio room reached its storage limit; create a new room")
        async with self.repository.pool.acquire() as conn:
            async with conn.transaction():
                await assert_job_lease(conn, self.job, self.worker_id)
                if publish:
                    summary = room["summary"]
                    saved = await self.repository.publish(room, specification_hash=summary["spec_hash"],
                                                          summary_hash=summary["summary_hash"], executor=conn)
                    room["published"]["revision"] = saved["revision"]
                    stamp = digest(room["published"])
                    payload = json.dumps(dict(room, publication_stamp=stamp), ensure_ascii=False)
                updated = await conn.fetchval(
                    """UPDATE format_studio_rooms SET state_json=$1::jsonb,version=version+1,updated_at=now()
                       WHERE id=$2 AND tenant_id=$3 AND user_id=$4 AND version=$5 RETURNING version""",
                    payload, UUID(room["id"]), self.repository.tenant, self.repository.user, room["version"],
                )
                if updated is None:
                    raise StudioConflictError("Studio checkpoint was replaced by another writer")
        self._message_count = len(room["messages"])
        room["version"] = updated
        room["publication_stamp"] = stamp

    async def save_preview(self, run: dict, html: str) -> None:
        """Menyimpan teks preview dalam checkpoint tanpa ketergantungan berkas container."""
        run["html_content"] = html


async def assert_job_lease(conn, job, worker_id: str) -> None:
    """Mengunci lease sebentar dan menolak hasil provider dari pemilik yang kedaluwarsa."""
    valid = await conn.fetchval(
        """SELECT job_id FROM job_queue WHERE job_id=$1 AND tenant_id=$2 AND user_id=$3
           AND status='running' AND lease_owner=$4 AND attempt_count=$5 AND lease_expires_at>clock_timestamp() FOR UPDATE""",
        job.id, job.tenant_id, job.user_id, worker_id, job.attempt_count,
    )
    if valid is None:
        raise StudioConflictError("Studio job lease is no longer owned")
