"""Admission laporan custom dengan snapshot revisi dan quota laporan bersama."""

from uuid import uuid4
from contracts.arxiv import parse_arxiv_reference
from persistence.format_studio import StudioRepository, StudioConflictError, StudioNotFoundError, digest
from persistence.job_queue_enqueue import enqueue_job
from persistence.report_admission import lock_report_account


class CustomReportRepository(StudioRepository):
    """Mengunci format dan paper sebelum job laporan biasa masuk antrean existing."""

    async def submit_report(self, request, correlation_id) -> dict:
        """Membedakan identitas format dari engine agar dua format custom tidak tertukar."""
        original = request.model_dump(mode="json")
        request_hash = digest({"kind": "report", "payload": original})
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                await lock_report_account(conn, self.tenant, self.user)
                existing = await conn.fetchval(
                    "SELECT id FROM format_studio_commands WHERE tenant_id=$1 AND user_id=$2 AND idempotency_key=$3",
                    self.tenant, self.user, request.request_id,
                )
                if existing:
                    command = await self.command(existing, executor=conn)
                    if command["request_hash"] != request_hash:
                        raise StudioConflictError("Request ID is already used for another command")
                    return command
                revision = await self.revision(request.format_id, request.revision, executor=conn)
                paper = await conn.fetchrow(
                    "SELECT * FROM papers WHERE id=$1 AND tenant_id=$2 AND user_id=$3 FOR UPDATE",
                    request.paper_id, self.tenant, self.user,
                )
                if paper is None:
                    raise StudioNotFoundError("Paper not found")
                if str(paper["status"]) not in {"accepted", "deferred", "report_failed", "report_ready"}:
                    raise StudioConflictError("Paper is not ready for another report")
                committed = await conn.fetchval(
                    "SELECT 1 FROM reports WHERE tenant_id=$1 AND user_id=$2 AND paper_id=$3 AND format_id=$4 AND deleted_at IS NULL",
                    self.tenant, self.user, request.paper_id, request.format_id,
                )
                if committed:
                    raise StudioConflictError("This paper already has a report in that format")
                reference = parse_arxiv_reference(paper["arxiv_id"])
                source_revision = reference.revision or str(paper["source_revision"]).strip()
                source_revision = source_revision if source_revision.startswith("v") else "v" + source_revision
                source_reference = reference.identifier + source_revision
                parse_arxiv_reference(source_reference)
                identifier = uuid4()
                payload = dict(original, specification=revision["specification"],
                               specification_hash=revision["specification_hash"], source_reference=source_reference)
                await self._insert_command(conn, identifier, None, "report", payload, request.request_id, request_hash)
                await enqueue_job(conn, tenant_id=self.tenant, user_id=self.user, job_id=identifier,
                    job_type="custom_format_report", business_key=f"custom:{request.format_id}:{request.paper_id}",
                    idempotency_key=str(request.request_id), correlation_id=correlation_id, payload_ref=str(identifier))
                await conn.execute(
                    "UPDATE papers SET status='processing',updated_at=now(),version=version+1 WHERE id=$1",
                    request.paper_id,
                )
                return await self.command(identifier, executor=conn)
