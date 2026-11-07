"""Runtime eksekusi satu format laporan produksi dari sumber ternormalisasi."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping, Protocol
from uuid import UUID

from compute_worker.domain.job import Job, JobExecutionResult, JobOutcome
from compute_worker.service.attempt_budget import bounded_report_attempt
from compute_worker.service.report_provider_session import report_provider_session
from compute_worker.domain.report_keys import require_report_paper_id
from compute_worker.domain.router import JobContext
from compute_worker.service.html_paper_normalizer import NormalizedPaper
from compute_worker.service.report_formats.paper_text import build_paper_text
from compute_worker.service.report_formats.persistence import (
    AsyncpgFormatArtifactWriter,
    FormatPublication,
)
from compute_worker.service.report_formats.registry import get_format_generator


class FormatNormalizedPaperLoader(Protocol):
    """Memuat sumber ternormalisasi untuk satu job format laporan."""

    async def load(self, job: Job) -> tuple[NormalizedPaper, Mapping[str, str]]:
        """Mengembalikan model paper dan asset URL terkontrol."""


class FormatReportExecutionService:
    """Menjalankan generator format lalu mempublikasikan hasilnya secara atomik."""

    def __init__(
        self,
        *,
        source_loader: FormatNormalizedPaperLoader,
        provider: Any,
        artifact_writer: AsyncpgFormatArtifactWriter,
        worker_id: str,
    ) -> None:
        """Mengikat source_loader, provider, artifact_writer, worker_id untuk operasi FormatReportExecutionService."""
        if not worker_id.strip():
            raise ValueError("worker_id wajib diisi")
        self._source_loader = source_loader
        self._provider = provider
        self._artifact_writer = artifact_writer
        self._worker_id = worker_id

    @bounded_report_attempt
    async def handle(self, job: Job, context: JobContext) -> JobOutcome | JobExecutionResult:
        """Menjalankan satu format report dan menulis artefaknya dalam satu transaksi."""

        pipeline_version = _pipeline_version(job.business_key)
        paper_id = _paper_id(job.business_key)
        try:
            async with report_provider_session(self._source_loader, self._provider, job, context) as source:
                paper, _controlled = source
                paper_text, _table_text = build_paper_text(paper)
                artifacts = await get_format_generator(pipeline_version)(
                    provider=self._provider, paper_text=paper_text
                )
        except TimeoutError:
            return JobExecutionResult.retryable_failure(failure_code="PROVIDER_TIMEOUT")
        publication = FormatPublication(
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            paper_id=paper_id,
            pipeline_version=pipeline_version,
            graph_version=artifacts.graph_version,
            source_hash=paper.source_hash,
            artifacts=artifacts,
            source_identifier=paper.paper_identifier,
            paper_title=paper.title,
        )
        return await self._artifact_writer.persist_success(
            publication, job, self._worker_id, datetime.now(timezone.utc)
        )


def _pipeline_version(value: str | None) -> str:
    """Mengambil versi pipeline format dari business key job."""

    from contracts.report_formats import pipeline_version_from_business_key

    return pipeline_version_from_business_key(value)


def _paper_id(value: str | None) -> UUID:
    """Mengambil paper identifier dari business key job secara aman."""

    try:
        return require_report_paper_id(value)
    except ValueError as exc:
        raise ValueError("business key report memuat paper identifier tidak valid") from exc


__all__ = [
    "FormatNormalizedPaperLoader",
    "FormatReportExecutionService",
]
