"""Batas publikasi atomik untuk laporan format non-v2."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4
from contracts.report_document import ReportDocument
from contracts.report_document_markdown import document_from_markdown, document_markdown
from compute_worker.service.report_assets import insert_report_assets, uncommitted_assets

from compute_worker.domain.digests import sha256_text as _sha256
from compute_worker.domain.job import Job, JobOutcome
from compute_worker.service.publication_transaction import (
    PublicationContext,
    PublicationMessages,
    PublicationTransactionSpec,
    run_publication_transaction,
)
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
    format_id: UUID | None = None
    format_revision: int | None = None
    document: ReportDocument | None = None
    report_id: UUID | None = None
    job_id: UUID | None = None
    asset_records: tuple = ()
    html_content: str | None = None
    source_identifier: str | None = None
    paper_title: str | None = None

    def private_assets(self) -> tuple:
        """Memakai lifecycle upload existing hanya untuk gambar sumber yang dipilih."""
        return self.asset_records

    def validate(self) -> None:
        """Mengikat publikasi custom ke dokumen, revisi dan scope aset sebelum upload."""
        if (self.document is None or self.format_id is None or self.format_revision is None
                or self.document.format_key != str(self.format_id)
                or self.document.format_revision != self.format_revision
                or document_markdown(self.document) != self.artifacts.final_markdown
                or not self.artifacts.gate.get("passed")):
            raise ReportFormatError("custom publication does not match its approved format and document")
        for asset in self.asset_records:
            asset.validate()
            if (asset.tenant_id, asset.user_id, asset.report_id) != (self.tenant_id, self.user_id, self.report_id):
                raise ReportFormatError("custom asset scope differs from publication")


_FORMAT_MESSAGES = PublicationMessages(
    job_missing="job tidak ditemukan",
    job_scope="scope job tidak sesuai pemanggil",
    job_not_running="job tidak berjalan: {status}",
    job_terminal=None,
    lease_owner="worker bukan pemilik lease job",
    lease_expired="lease job sudah kedaluwarsa",
    paper_missing="paper tidak ditemukan",
    paper_scope="scope paper tidak sesuai publikasi",
    paper_status="paper tidak dalam status siap laporan: {status}",
    paper_update="paper status update tidak mengubah tepat satu baris",
    job_update="job terminal update tidak mengubah tepat satu baris",
)

_FORMAT_SPEC = PublicationTransactionSpec(
    state_error=ReportFormatError,
    messages=_FORMAT_MESSAGES,
    accepted_paper_statuses=("processing", "report_ready"),
    close_attempt=True,
)


class AsyncpgFormatArtifactWriter:
    """Menulis laporan format dan artefaknya dalam satu transaksi PostgreSQL."""

    def __init__(self, pool) -> None:
        """Mengikat pool untuk operasi AsyncpgFormatArtifactWriter."""
        self._pool = pool

    async def uncommitted_assets(self, assets: tuple) -> tuple:
        """Menggunakan rekonsiliasi manifest yang sama dengan writer HTML bawaan."""
        return await uncommitted_assets(self._pool, assets)

    async def persist_success(
        self, publication: FormatPublication, job: Job, worker_id: str, now: datetime
    ) -> JobOutcome:
        """Menyimpan laporan format baru atau mengembalikan hasil idempoten."""

        if job.id is None:
            raise ReportFormatError("job tanpa id tidak dapat dipublikasikan")
        return await run_publication_transaction(
            self._pool,
            job=job,
            paper_id=publication.paper_id,
            worker_id=worker_id,
            now=now,
            spec=_FORMAT_SPEC,
            duplicate_success=lambda conn, job_id: self._duplicate_success(
                conn, job_id, publication
            ),
            build_event_payload=lambda context: self._build_payload(context, publication),
        )

    async def _duplicate_success(
        self, conn, job_id: UUID, publication: FormatPublication
    ) -> JobOutcome:
        """Memverifikasi hasil sukses yang sudah tersimpan sebelum menerima publikasi ulang."""
        row = await conn.fetchrow(
            """
            SELECT r.content_hash, a.pipeline_version, r.format_id, r.format_revision
            FROM reports r JOIN report_pipeline_artifacts a ON a.report_id = r.id
            WHERE r.job_id = $1 AND r.deleted_at IS NULL
            """,
            job_id,
        )
        if (
            row is None
            or row["pipeline_version"] != publication.pipeline_version
            or row["content_hash"] != _sha256(publication.artifacts.final_markdown)
            or (publication.format_id is not None and (row["format_id"], row["format_revision"]) != (publication.format_id, publication.format_revision))
        ):
            raise ReportFormatError("job sukses tanpa laporan format yang cocok")
        return JobOutcome.SUCCEEDED

    async def _build_payload(
        self, context: PublicationContext, publication: FormatPublication
    ) -> dict[str, object]:
        """Menulis laporan format dan payload artefaknya dalam transaksi terkunci."""

        conn = context.conn
        report_id = publication.report_id or context.report_id
        artifact_id = uuid4()
        now = context.now
        markdown_hash = _sha256(publication.artifacts.final_markdown)
        await conn.execute(
            """
            INSERT INTO reports
                (id, tenant_id, user_id, paper_id, job_id, pipeline_version,
                 content_markdown, content_hash, status, generated_at,
                 created_at, updated_at, version, format_id, format_revision)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'report_ready',
                    $9, $9, $9, 1, $10, $11)
            """,
            report_id,
            publication.tenant_id,
            publication.user_id,
            publication.paper_id,
            context.job.id,
            publication.pipeline_version,
            publication.artifacts.final_markdown,
            markdown_hash,
            now,
            publication.format_id,
            publication.format_revision,
        )
        await conn.execute(
            """
            INSERT INTO report_pipeline_artifacts
                (id, report_id, tenant_id, user_id, job_id, run_id,
                 pipeline_version, graph_version, source_hash,
                 format_payload, created_at, updated_at, version, rendered_html, rendered_html_hash)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10::jsonb, $11, $11, 1, $12, $13)
            """,
            artifact_id,
            report_id,
            publication.tenant_id,
            publication.user_id,
            context.job.id,
            uuid4(),
            publication.pipeline_version,
            publication.graph_version,
            publication.source_hash,
            json.dumps(self._format_payload(publication), ensure_ascii=False, sort_keys=True),
            now,
            publication.html_content,
            _sha256(publication.html_content) if publication.html_content else None,
        )
        await insert_report_assets(conn, publication.asset_records, report_id, now)
        if publication.format_id is not None:
            await conn.execute(
                "UPDATE format_studio_commands SET status='succeeded',result=$1::jsonb,updated_at=now() WHERE id=$2",
                json.dumps({"report_id": str(report_id), "format_id": str(publication.format_id), "revision": publication.format_revision}), context.job.id,
            )
        return {
            "outcome": JobOutcome.SUCCEEDED.value,
            "report_id": str(report_id),
            "artifact_id": str(artifact_id),
            "pipeline_version": publication.pipeline_version,
        }

    @staticmethod
    def _format_payload(publication: FormatPublication) -> dict[str, Any]:
        """Menyusun payload JSONB berisi gate, model, dan tahapan format."""

        artifacts = publication.artifacts
        document = publication.document or document_from_markdown(
            artifacts.final_markdown, title=publication.paper_title or artifacts.final_markdown.splitlines()[0].lstrip("# "),
            format_key=publication.pipeline_version, source_identifier=publication.source_identifier or str(publication.paper_id),
            source_hash=publication.source_hash,
        )
        return {
            "document": document.model_dump(mode="json"),
            "gate": dict(artifacts.gate),
            "models": dict(artifacts.models),
            "stages": dict(artifacts.stage_payloads),
            "logical_calls": artifacts.logical_calls,
            "verification_issues": list(artifacts.verification_issues),
        }


__all__ = [
    "AsyncpgFormatArtifactWriter",
    "FormatPublication",
]
