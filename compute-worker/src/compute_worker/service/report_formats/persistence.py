"""Batas publikasi atomik untuk laporan format non-v2."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping
from uuid import UUID, uuid4

from compute_worker.domain.job import Job, JobOutcome
from compute_worker.service.report_formats.artifacts import FormatArtifacts
from compute_worker.service.report_formats.errors import ReportFormatError


@dataclass(frozen=True)
class FormatPublication:
    """Payload siap tulis untuk satu laporan format beserta lineage-nya."""

    tenant_id: UUID
    user_id: UUID
    paper_id: UUID
    pipeline_version: str
    graph_version: str
    source_hash: str
    artifacts: FormatArtifacts


def _sha256(text: str) -> str:
    """Menghitung hash sha256 berformat kanonik untuk satu teks Markdown."""

    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


class AsyncpgFormatArtifactWriter:
    """Menulis laporan format dan artefaknya dalam satu transaksi PostgreSQL."""

    def __init__(self, pool) -> None:
        self._pool = pool

    async def persist_success(
        self, publication: FormatPublication, job: Job, worker_id: str, now: datetime
    ) -> JobOutcome:
        """Menyimpan laporan format baru atau mengembalikan hasil idempoten."""

        if job.id is None:
            raise ReportFormatError("job tanpa id tidak dapat dipublikasikan")
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                job_row = await conn.fetchrow(
                    "SELECT * FROM job_queue WHERE job_id = $1 FOR UPDATE", job.id
                )
                if job_row is None:
                    raise ReportFormatError("job tidak ditemukan")
                if str(job_row["status"]) == "succeeded":
                    return await self._duplicate_success(conn, publication, job.id)
                self._assert_job_scope_and_lease(job_row, job, worker_id, now)

                paper_row = await conn.fetchrow(
                    "SELECT id, tenant_id, user_id, status FROM papers WHERE id = $1 FOR UPDATE",
                    publication.paper_id,
                )
                if paper_row is None:
                    raise ReportFormatError("paper tidak ditemukan")
                if (
                    paper_row["tenant_id"] != publication.tenant_id
                    or paper_row["user_id"] != publication.user_id
                ):
                    raise ReportFormatError("scope paper tidak sesuai publikasi")
                if str(paper_row["status"]) not in {"processing", "report_ready"}:
                    raise ReportFormatError(
                        f"paper tidak dalam status siap laporan: {paper_row['status']}"
                    )

                report_id = uuid4()
                artifact_id = uuid4()
                markdown_hash = _sha256(publication.artifacts.final_markdown)
                await conn.execute(
                    """
                    INSERT INTO reports
                        (id, tenant_id, user_id, paper_id, job_id, pipeline_version,
                         content_markdown, content_hash, status, generated_at,
                         created_at, updated_at, version)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'report_ready',
                            $9, $9, $9, 1)
                    """,
                    report_id,
                    publication.tenant_id,
                    publication.user_id,
                    publication.paper_id,
                    job.id,
                    publication.pipeline_version,
                    publication.artifacts.final_markdown,
                    markdown_hash,
                    now,
                )
                await conn.execute(
                    """
                    INSERT INTO report_pipeline_artifacts
                        (id, report_id, tenant_id, user_id, job_id, run_id,
                         pipeline_version, graph_version, source_hash,
                         format_payload, created_at, updated_at, version)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10::jsonb, $11, $11, 1)
                    """,
                    artifact_id,
                    report_id,
                    publication.tenant_id,
                    publication.user_id,
                    job.id,
                    uuid4(),
                    publication.pipeline_version,
                    publication.graph_version,
                    publication.source_hash,
                    json.dumps(self._format_payload(publication), ensure_ascii=False, sort_keys=True),
                    now,
                )
                updated = await conn.execute(
                    """
                    UPDATE papers SET status = 'report_ready', updated_at = $2, version = version + 1
                    WHERE id = $1 AND tenant_id = $3 AND user_id = $4
                      AND status IN ('processing', 'report_ready')
                    """,
                    publication.paper_id,
                    now,
                    publication.tenant_id,
                    publication.user_id,
                )
                self._assert_affected(updated, "paper status update")
                await conn.execute(
                    """
                    INSERT INTO exclusions
                        (id, tenant_id, user_id, paper_id, reason, created_at, updated_at, version)
                    VALUES ($1, $2, $3, $4, 'report_generated', $5, $5, 1)
                    ON CONFLICT (user_id, paper_id) DO NOTHING
                    """,
                    uuid4(),
                    publication.tenant_id,
                    publication.user_id,
                    publication.paper_id,
                    now,
                )
                updated = await conn.execute(
                    """
                    UPDATE job_queue
                    SET status = 'succeeded', error_reason = NULL, lease_owner = NULL,
                        lease_expires_at = NULL, updated_at = $2, version = version + 1
                    WHERE job_id = $1 AND tenant_id = $3 AND user_id = $4 AND status = 'running'
                      AND lease_owner = $5 AND lease_expires_at > $2
                    """,
                    job.id,
                    now,
                    publication.tenant_id,
                    publication.user_id,
                    worker_id,
                )
                self._assert_affected(updated, "job terminal update")
                await conn.execute(
                    """
                    UPDATE job_attempts
                    SET status = 'succeeded', finished_at = $3,
                        error_code = NULL, updated_at = $3, version = version + 1
                    WHERE job_id = $1 AND attempt_number = $2 AND finished_at IS NULL
                    """,
                    job.id,
                    job.attempt_count,
                    now,
                )
                event = {
                    "outcome": JobOutcome.SUCCEEDED.value,
                    "report_id": str(report_id),
                    "artifact_id": str(artifact_id),
                    "pipeline_version": publication.pipeline_version,
                }
                await conn.execute(
                    """
                    INSERT INTO job_events
                        (id, job_id, event_type, payload, correlation_id, created_at, updated_at)
                    VALUES ($1, $2, 'job_succeeded', $3::jsonb, $4, $5, $5)
                    """,
                    uuid4(),
                    job.id,
                    json.dumps(event, ensure_ascii=False),
                    job.correlation_id,
                    now,
                )
        return JobOutcome.SUCCEEDED

    @staticmethod
    def _format_payload(publication: FormatPublication) -> dict[str, Any]:
        """Menyusun payload JSONB berisi gate, model, dan tahapan format."""

        artifacts = publication.artifacts
        return {
            "gate": dict(artifacts.gate),
            "models": dict(artifacts.models),
            "stages": dict(artifacts.stage_payloads),
            "logical_calls": artifacts.logical_calls,
            "verification_issues": list(artifacts.verification_issues),
        }

    async def _duplicate_success(self, conn, publication: FormatPublication, job_id: UUID) -> JobOutcome:
        row = await conn.fetchrow(
            """
            SELECT r.content_hash, a.pipeline_version
            FROM reports r JOIN report_pipeline_artifacts a ON a.report_id = r.id
            WHERE r.job_id = $1 AND r.deleted_at IS NULL
            """,
            job_id,
        )
        if (
            row is None
            or row["pipeline_version"] != publication.pipeline_version
            or row["content_hash"] != _sha256(publication.artifacts.final_markdown)
        ):
            raise ReportFormatError("job sukses tanpa laporan format yang cocok")
        return JobOutcome.SUCCEEDED

    @staticmethod
    def _assert_job_scope_and_lease(row, job: Job, worker_id: str, now: datetime) -> None:
        if row["tenant_id"] != job.tenant_id or row["user_id"] != job.user_id:
            raise ReportFormatError("scope job tidak sesuai pemanggil")
        if str(row["status"]) != "running":
            raise ReportFormatError(f"job tidak berjalan: {row['status']}")
        if row["lease_owner"] != worker_id:
            raise ReportFormatError("worker bukan pemilik lease job")
        if row["lease_expires_at"] is None or row["lease_expires_at"] <= now:
            raise ReportFormatError("lease job sudah kedaluwarsa")

    @staticmethod
    def _assert_affected(status: str, operation: str) -> None:
        if int(status.split()[-1]) != 1:
            raise ReportFormatError(f"{operation} tidak mengubah tepat satu baris")


__all__ = [
    "AsyncpgFormatArtifactWriter",
    "FormatPublication",
]
