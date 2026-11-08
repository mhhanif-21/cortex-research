"""Repository PostgreSQL untuk room, command asinkron dan format custom berversi."""

import json
from uuid import UUID, uuid4

from contracts.format_studio import FormatSpecification
from contracts.format_studio_identity import canonical_hash as digest, preview_hash
from persistence.job_queue_enqueue import enqueue_job


class StudioNotFoundError(LookupError):
    """Resource tidak tersedia di scope tenant dan pengguna pemanggil."""


class StudioConflictError(ValueError):
    """Versi, idempotency atau state resource bertentangan dengan command."""


def decode(value):
    """Mendukung JSONB asyncpg standar maupun codec JSON yang sudah didekode."""
    return json.loads(value) if isinstance(value, str) else value


def empty_room(owner: UUID, identifier: UUID) -> dict:
    """Membuat state kosong dengan bentuk yang dipakai mesin Studio bersama."""
    return {"id": str(identifier), "owner_id": str(owner), "version": 1, "spec_version": 0,
            "state": "drafting", "specification": None, "messages": [], "examples": [],
            "sources": {}, "runs": {}, "active_run": None, "summary": None, "published": None}


class StudioRepository:
    """Menggunakan transaksi pendek untuk command, checkpoint dan publikasi revisi."""

    def __init__(self, pool, tenant_id, user_id):
        """Mengikat scope eksplisit sehingga semua query memeriksa tenant dan pemilik."""
        self.pool = pool
        self.tenant = UUID(str(tenant_id))
        self.user = UUID(str(user_id))

    async def create(self, identifier: UUID) -> dict:
        """Membuat room secara idempoten memakai UUID request sebagai identitas room."""
        state = empty_room(self.user, identifier)
        await self.pool.execute(
            """INSERT INTO format_studio_rooms(id,tenant_id,user_id,state_json)
               VALUES($1,$2,$3,$4::jsonb) ON CONFLICT(id) DO NOTHING""",
            identifier, self.tenant, self.user, json.dumps(state),
        )
        return await self.room(identifier)

    async def ensure_worker_warm(self) -> None:
        """Mengantrekan job pemanasan ringan di production bila belum ada worker aktif."""
        import os
        if os.getenv("CORE_RUNTIME_MODE", "").strip().casefold() != "production":
            return
        async with self.pool.acquire() as conn:
            active = await conn.fetchval(
                "SELECT 1 FROM job_queue WHERE status IN ('queued','running') LIMIT 1"
            )
            if active:
                return
            job_id = uuid4()
            await enqueue_job(
                conn,
                tenant_id=self.tenant,
                user_id=self.user,
                job_id=job_id,
                job_type="format_studio",
                business_key="studio:warmup",
                idempotency_key=str(job_id),
                correlation_id=job_id,
                payload_ref="warmup",
            )

    async def room(self, identifier: UUID, *, executor=None, lock=False) -> dict:
        """Membaca state dan versi aktual; penguncian hanya dipakai dalam transaksi pendek."""
        row = await (executor or self.pool).fetchrow(
            "SELECT state_json,version FROM format_studio_rooms WHERE id=$1 AND tenant_id=$2 AND user_id=$3"
            + (" FOR UPDATE" if lock else ""), identifier, self.tenant, self.user,
        )
        if row is None:
            raise StudioNotFoundError("Studio room not found")
        state = decode(row["state_json"])
        state["version"] = row["version"]
        return state

    async def rooms(self, *, limit=30, offset=0) -> list[dict]:
        """Membaca daftar ringkas tanpa menyalin isi sumber dan checkpoint besar."""
        rows = await self.pool.fetch(
            """SELECT id,version,state_json->>'state' AS state,COALESCE(state_json->>'name',state_json->'specification'->>'name') AS name,
                      created_at,updated_at FROM format_studio_rooms WHERE tenant_id=$1 AND user_id=$2
               ORDER BY updated_at DESC,id LIMIT $3 OFFSET $4""", self.tenant, self.user, limit, offset,
        )
        return [dict(row) for row in rows]

    async def remove_example(self, identifier: UUID, reference: str, expected_version: int) -> dict:
        """Menghapus pilihan aktif tanpa menghapus sumber dan aset yang dirujuk riwayat."""
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                room = await self.room(identifier, executor=conn, lock=True)
                if reference not in room["examples"]:
                    return room
                if room["version"] != expected_version:
                    raise StudioConflictError("Room changed; reload it before removing an example")
                busy = await conn.fetchval(
                    """SELECT 1 FROM format_studio_commands c JOIN job_queue j ON j.job_id=c.id
                       WHERE c.room_id=$1 AND c.status IN ('queued','running')
                         AND j.status NOT IN ('failed','cancelled')""", identifier,
                )
                if busy or room.get("pending_chat"):
                    raise StudioConflictError("Finish or continue the pending command first")
                room["examples"].remove(reference)
                for run_id in room.get("preview_run_ids", []):
                    run = room["runs"][run_id]
                    if run["status"] in {"running", "paused_quota", "paused_provider"}:
                        run["status"] = "superseded"
                room.update(summary=None, state="drafting", preview_run_ids=[], preview_queue=[], active_run=None, previews_invalidated=True)
                room["version"] = await conn.fetchval(
                    """UPDATE format_studio_rooms SET state_json=$1::jsonb,version=version+1,updated_at=now()
                       WHERE id=$2 AND tenant_id=$3 AND user_id=$4 RETURNING version""",
                    json.dumps(room), identifier, self.tenant, self.user,
                )
                return room

    async def client_snapshot(self, identifier: UUID) -> tuple[dict, dict | None]:
        """Membaca room dan command aktif dari snapshot transaksi yang konsisten."""
        async with self.pool.acquire() as conn:
            async with conn.transaction(isolation="repeatable_read", readonly=True):
                room = await self.room(identifier, executor=conn)
                command_id = await conn.fetchval(
                    """SELECT c.id FROM format_studio_commands c JOIN job_queue j ON j.job_id=c.id
                       WHERE c.room_id=$1 AND c.tenant_id=$2 AND c.user_id=$3
                         AND c.status IN ('queued','running') AND j.status NOT IN ('failed','cancelled')
                       ORDER BY c.created_at DESC,c.id LIMIT 1""",
                    identifier, self.tenant, self.user,
                )
                command = await self.command(command_id, executor=conn) if command_id else None
                return room, command

    async def command(self, identifier: UUID, *, executor=None) -> dict:
        """Membaca command hanya ketika scope dan identitas job cocok."""
        row = await (executor or self.pool).fetchrow(
            """SELECT c.*,j.status AS job_status FROM format_studio_commands c JOIN job_queue j ON j.job_id=c.id
               WHERE c.id=$1 AND c.tenant_id=$2 AND c.user_id=$3""",
            identifier, self.tenant, self.user,
        )
        if row is None:
            raise StudioNotFoundError("Studio command not found")
        result = dict(row)
        result["payload"] = decode(result["payload"])
        result["result"] = decode(result["result"])
        if result["status"] in {"queued", "running"} and str(result["job_status"]) in {"failed", "cancelled"}:
            result.update(status="failed", failure_code="WORKER_INTERRUPTED")
        return result

    async def enqueue(self, room_id: UUID, kind: str, payload: dict, *, request_id: UUID,
                      expected_version: int, correlation_id: UUID) -> dict:
        """Menulis command dan job atomik; replay tidak menjalankan provider lagi."""
        request_hash = digest({"room_id": str(room_id), "kind": kind, "payload": payload})
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended($1,0))", f"studio:{self.user}:{request_id}")
                existing = await conn.fetchval(
                    "SELECT id FROM format_studio_commands WHERE tenant_id=$1 AND user_id=$2 AND idempotency_key=$3",
                    self.tenant, self.user, request_id,
                )
                if existing:
                    command = await self.command(existing, executor=conn)
                    if command["request_hash"] != request_hash:
                        raise StudioConflictError("Request ID is already used for a different command")
                    return command
                room = await self.room(room_id, executor=conn, lock=True)
                if room["version"] != expected_version:
                    raise StudioConflictError("Room changed; reload it before submitting")
                await conn.execute(
                    """UPDATE format_studio_commands c SET status='failed',failure_code='WORKER_INTERRUPTED',updated_at=now()
                       FROM job_queue j WHERE c.id=j.job_id AND c.room_id=$1 AND c.tenant_id=$2 AND c.user_id=$3
                         AND c.status IN ('queued','running') AND j.status IN ('failed','cancelled')""",
                    room_id, self.tenant, self.user,
                )
                if await conn.fetchval(
                    "SELECT 1 FROM format_studio_commands WHERE room_id=$1 AND status IN ('queued','running')", room_id,
                ):
                    raise StudioConflictError("Room is processing another command")
                identifier = uuid4()
                await self._insert_command(conn, identifier, room_id, kind, payload, request_id, request_hash)
                await enqueue_job(conn, tenant_id=self.tenant, user_id=self.user, job_id=identifier,
                    job_type="format_studio", business_key=f"studio:{room_id}", idempotency_key=str(request_id),
                    correlation_id=correlation_id, payload_ref=str(identifier))
                return await self.command(identifier, executor=conn)

    async def _insert_command(self, conn, identifier, room_id, kind, payload, request_id, request_hash):
        """Menyimpan envelope input immutable sebelum job dapat diklaim worker."""
        await conn.execute(
            """INSERT INTO format_studio_commands(id,tenant_id,user_id,room_id,kind,idempotency_key,request_hash,payload)
               VALUES($1,$2,$3,$4,$5,$6,$7,$8::jsonb)""",
            identifier, self.tenant, self.user, room_id, kind, request_id, request_hash, json.dumps(payload),
        )

    async def publish(self, room: dict, *, specification_hash: str, summary_hash: str, executor=None) -> dict:
        """Menerbitkan snapshot yang sudah dicoba dan diringkas dengan hash persetujuan tepat."""
        summary = room.get("summary") or {}
        spec = FormatSpecification.model_validate(room["specification"])
        if (digest(spec.model_dump()) != specification_hash or summary.get("spec_hash") != specification_hash
                or summary.get("summary_hash") != summary_hash or summary.get("spec_version") != room["spec_version"]):
            raise StudioConflictError("Approval does not match the current format summary")
        if room.get("previews_invalidated"):
            raise StudioConflictError("Preview the updated examples before publishing")
        if room.get("preview_run_ids") and summary.get("preview_hash") != preview_hash(room):
            raise StudioConflictError("Approval does not match the latest preview results")
        if not any(run["status"] == "ready" and run["spec_version"] == room["spec_version"] for run in room["runs"].values()):
            raise StudioConflictError("Preview the current format before publishing")
        if executor is None:
            async with self.pool.acquire() as conn:
                async with conn.transaction():
                    return await self.publish(room, specification_hash=specification_hash, summary_hash=summary_hash, executor=conn)
        identifier, revision = UUID(room["id"]), room["spec_version"]
        previous = await executor.fetchrow(
            """SELECT f.latest_revision,r.specification_hash FROM report_formats f
               JOIN report_format_revisions r ON r.format_id=f.id AND r.revision=f.latest_revision
               WHERE f.id=$1 AND f.tenant_id=$2 AND f.user_id=$3 FOR UPDATE OF f""",
            identifier, self.tenant, self.user,
        )
        if previous:
            if previous["specification_hash"] == specification_hash:
                return {"format_id": str(identifier), "revision": previous["latest_revision"], "name": spec.name}
            revision = max(revision, previous["latest_revision"] + 1)
        await executor.execute(
            """INSERT INTO report_formats(id,tenant_id,user_id,name,latest_revision) VALUES($1,$2,$3,$4,$5)
               ON CONFLICT(id) DO UPDATE SET name=EXCLUDED.name,latest_revision=GREATEST(report_formats.latest_revision,EXCLUDED.latest_revision),archived_at=NULL,updated_at=now()
               WHERE report_formats.tenant_id=$2 AND report_formats.user_id=$3""",
            identifier, self.tenant, self.user, spec.name, revision,
        )
        await executor.execute(
            """INSERT INTO report_format_revisions(format_id,tenant_id,user_id,revision,specification,specification_hash,summary_hash)
               VALUES($1,$2,$3,$4,$5::jsonb,$6,$7) ON CONFLICT(format_id,revision) DO NOTHING""",
            identifier, self.tenant, self.user, revision, json.dumps(spec.model_dump()), specification_hash, summary_hash,
        )
        saved = await self.revision(identifier, revision, executor=executor, include_archived=True)
        if saved["specification_hash"] != specification_hash:
            raise StudioConflictError("Published revision differs from the approved snapshot")
        return {"format_id": str(identifier), "revision": revision, "name": spec.name}

    async def revision(self, identifier: UUID, revision: int, *, executor=None, include_archived=False) -> dict:
        """Mengambil revisi immutable tanpa memperbolehkan penggunaan format arsip baru."""
        row = await (executor or self.pool).fetchrow(
            """SELECT r.*,r.specification->>'name' AS name FROM report_format_revisions r JOIN report_formats f ON f.id=r.format_id
               WHERE r.format_id=$1 AND r.revision=$2 AND r.tenant_id=$3 AND r.user_id=$4"""
            + ("" if include_archived else " AND f.archived_at IS NULL"), identifier, revision, self.tenant, self.user,
        )
        if row is None:
            raise StudioNotFoundError("Published format revision not found")
        result = dict(row)
        result["specification"] = decode(result["specification"])
        return result

    async def formats(self) -> list[dict]:
        """Mendaftar hanya format custom yang sudah diterbitkan dan masih aktif."""
        rows = await self.pool.fetch(
            "SELECT id AS format_id,name,latest_revision AS revision FROM report_formats WHERE tenant_id=$1 AND user_id=$2 AND archived_at IS NULL ORDER BY name,id",
            self.tenant, self.user,
        )
        return [dict(row) for row in rows]

    async def archive(self, identifier: UUID) -> None:
        """Mengarsipkan pilihan generasi tanpa merusak revisi atau laporan yang sudah ada."""
        from persistence.report_admission import lock_report_account
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                await lock_report_account(conn, self.tenant, self.user)
                current = await conn.fetchval("""SELECT generation_config->'default_format'->>'format_id'
                    FROM user_settings WHERE tenant_id=$1 AND user_id=$2""", self.tenant, self.user)
                if current == str(identifier):
                    raise StudioConflictError("Choose another default format before archiving this one")
                result = await conn.execute(
                    "UPDATE report_formats SET archived_at=COALESCE(archived_at,now()),updated_at=now() WHERE id=$1 AND tenant_id=$2 AND user_id=$3",
                    identifier, self.tenant, self.user,
                )
        if result != "UPDATE 1":
            raise StudioNotFoundError("Format not found")
