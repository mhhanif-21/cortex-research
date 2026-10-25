"""Pemuatan sumber paper ternormalisasi yang terikat tenant untuk route v2."""

from __future__ import annotations

import os
from dataclasses import replace
from uuid import UUID

from compute_worker.domain.digests import sha256_bytes
from compute_worker.domain.job import Job
from compute_worker.domain.report_asset_identity import (
    asset_id_for_visual,
    core_asset_path,
    report_id_for_job,
)
from compute_worker.domain.report_keys import require_report_paper_id
from compute_worker.integration.arxiv_html_acquirer import (
    ArxivFullTextHtmlAcquirer,
)
from compute_worker.integration.arxiv_pdf_visual_extractor import (
    ArxivPdfAcquirer,
    PdfFigureAsset,
    PdfFigureExtractor,
    PdfVisualError,
)
from compute_worker.integration.controlled_image_fetch import ControlledImageFetcher
from compute_worker.service.bounded_execution import run_blocking
from compute_worker.service.html_paper_normalizer import (
    HtmlPaperNormalizer,
    NormalizedPaper,
    SourcePosition,
    VisualRecord,
)



class V2SourceStateError(RuntimeError):
    """Job v2 dalam antrean tidak dapat memakai status paper terikat tenant."""


class V2ReportAlreadyCommittedError(RuntimeError):
    """Job v2 duplikat menemukan paper yang sudah memiliki report committed."""


class AsyncpgV2NormalizedPaperLoader:
    """Memuat satu paper pemrosesan di bawah lingkup tenant/user antrean persis."""

    def __init__(
        self,
        pool,
        *,
        acquirer: ArxivFullTextHtmlAcquirer | None = None,
        pdf_acquirer: ArxivPdfAcquirer | None = None,
        pdf_figure_extractor: PdfFigureExtractor | None = None,
        normalizer: HtmlPaperNormalizer | None = None,
        image_fetcher: ControlledImageFetcher | None = None,
    ) -> None:
        """Mengikat pool, acquirer, pdf_acquirer, pdf_figure_extractor, normalizer, image_fetcher untuk operasi AsyncpgV2NormalizedPaperLoader."""
        self._pool = pool
        self._image_fetcher = image_fetcher or ControlledImageFetcher()
        self._acquirer = acquirer or ArxivFullTextHtmlAcquirer(
            timeout_seconds=float(os.getenv("REPORT_SOURCE_TIMEOUT_SECONDS", "20")),
            max_bytes=int(os.getenv("REPORT_SOURCE_MAX_BYTES", str(8 * 1024 * 1024))),
        )
        self._normalizer = normalizer or HtmlPaperNormalizer()
        self._pdf_acquirer = pdf_acquirer or ArxivPdfAcquirer(
            timeout_seconds=float(os.getenv("REPORT_PDF_TIMEOUT_SECONDS", "20")),
            max_bytes=int(os.getenv("REPORT_PDF_MAX_BYTES", str(20 * 1024 * 1024))),
        )
        self._pdf_figure_extractor = pdf_figure_extractor or PdfFigureExtractor(
            max_asset_bytes=int(os.getenv("REPORT_FIGURE_MAX_BYTES", str(4 * 1024 * 1024)))
        )

    async def load(self, job: Job) -> tuple[NormalizedPaper, dict[str, str]]:
        """Memuat paper ternormalisasi beserta aset terkontrol untuk job laporan v2."""
        paper_id = require_report_paper_id(job.business_key)
        from contracts.report_formats import pipeline_version_from_business_key

        pipeline_version = pipeline_version_from_business_key(job.business_key)
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT p.id, p.tenant_id, p.user_id, p.arxiv_id, p.source_revision, p.status,
                       EXISTS(SELECT 1 FROM reports r WHERE r.paper_id=p.id
                         AND r.tenant_id=p.tenant_id AND r.user_id=p.user_id
                         AND r.pipeline_version=$4 AND r.deleted_at IS NULL
                         AND r.status='report_ready') AS format_committed
                FROM papers p
                WHERE p.id = $1 AND p.tenant_id = $2 AND p.user_id = $3
                """,
                paper_id,
                job.tenant_id,
                job.user_id,
                pipeline_version,
            )
        if row is None:
            raise V2SourceStateError("paper is missing or outside the job scope")
        # Status paper mencakup semua format; hanya format job yang sudah tersimpan ditolak.
        if row["format_committed"]:
            raise V2ReportAlreadyCommittedError("paper already has a committed report for this format")
        if str(row["status"]).casefold() not in {"processing", "report_ready"}:
            raise V2SourceStateError("paper is not eligible for report generation")

        identifier = _source_identifier(row["arxiv_id"], row["source_revision"])
        acquired = await self._acquirer.acquire(identifier)
        normalized = await run_blocking(self._normalizer.normalize, acquired)
        if normalized.paper_identifier != identifier:
            raise V2SourceStateError("normalized source identity does not match the queued paper")
        has_html_figures = any(
            v.kind == "figure" and any(a.status == "approved" and a.asset_url for a in v.assets)
            for v in normalized.visual_manifest
        )
        if has_html_figures:
            normalized = await self._attach_html_visuals(normalized, job)
        else:
            normalized = await self._attach_original_pdf_visuals(normalized, identifier, job)
        controlled = {
            visual.visual_id: core_asset_path(report_id_for_job(job.id), UUID(visual.asset_id))
            for visual in normalized.visual_manifest
            if visual.asset_status == "pending_durable_delivery" and visual.asset_id
        }
        available_visuals = tuple(
            visual
            for visual in normalized.visual_manifest
            if (
                visual.kind == "table"
                or visual.visual_id in controlled
            )
        )
        if available_visuals != normalized.visual_manifest:
            normalized = replace(normalized, visual_manifest=available_visuals)
        return normalized, controlled

    async def _attach_html_visuals(
        self,
        normalized: NormalizedPaper,
        job: Job | None = None,
    ) -> NormalizedPaper:
        """Mengambil gambar disetujui dari HTML dan mengubahnya menjadi aset JPEG."""

        report_id = report_id_for_job(job.id) if job is not None else None
        updated_visuals = []
        asset_bytes = 0
        asset_count = 0
        for visual in normalized.visual_manifest:
            if visual.kind != "figure":
                updated_visuals.append(visual)
                continue
            asset_url = next(
                (a.asset_url for a in visual.assets if a.status == "approved" and a.asset_url),
                None,
            )
            if not asset_url or asset_count >= 24 or asset_bytes >= 16 * 1024 * 1024:
                continue
            try:
                jpeg_payload, _content_type = await run_blocking(
                    self._image_fetcher.fetch, asset_url, normalized.source_url
                )
                asset_bytes += len(jpeg_payload)
                if asset_bytes > 16 * 1024 * 1024:
                    continue
                asset_count += 1
                asset_hash = sha256_bytes(jpeg_payload)
                asset_id = str(asset_id_for_visual(report_id, visual.visual_id, asset_hash, attempt_number=job.attempt_count)) if report_id else None
                updated_visuals.append(
                    replace(
                        visual,
                        mime_type="image/jpeg",
                        asset_status="pending_durable_delivery",
                        asset_id=asset_id,
                        asset_payload=jpeg_payload,
                        asset_hash=asset_hash,
                    )
                )
            except Exception:
                continue
        return replace(
            normalized,
            visual_manifest=tuple(updated_visuals),
            all_visuals=tuple(updated_visuals),
        )

    async def _attach_original_pdf_visuals(
        self,
        normalized: NormalizedPaper,
        identifier: str,
        job: Job | None = None,
    ) -> NormalizedPaper:
        """Mengutamakan gambar PDF asli; kegagalan PDF menjadi batasan non-fatal."""

        try:
            source = await self._pdf_acquirer.acquire(identifier)
        except PdfVisualError:
            tables = tuple(visual for visual in normalized.visual_manifest if visual.kind == "table")
            return replace(
                normalized,
                visual_manifest=tables,
                all_visuals=tables,
                pdf_visual_extraction_status="failed",
                pdf_visual_limitations=("original_pdf_unavailable",),
            )

        extraction = await run_blocking(self._pdf_figure_extractor.extract, source)
        tables = tuple(visual for visual in normalized.visual_manifest if visual.kind == "table")
        source_section_id = normalized.reportable_outline[0].section_id
        report_id = report_id_for_job(job.id) if job is not None else None
        deliverable = tuple(figure for figure in extraction.figures if figure.mime_type == "image/jpeg")
        rejected_count = len(extraction.figures) - len(deliverable)
        findings = extraction.findings + (("unsupported_pdf_visual_mime",) if rejected_count else ())
        status = "partial" if rejected_count and extraction.status == "complete" else extraction.status
        pdf_visuals = tuple(
            _pdf_visual_record(figure, source_section_id, len(tables) + index, report_id, job.attempt_count if job else 0)
            for index, figure in enumerate(deliverable, start=1)
        )
        return replace(
            normalized,
            source_mode="original_arxiv_pdf",
            source_url=source.final_url,
            source_hash=source.source_hash,
            visual_manifest=(*tables, *pdf_visuals),
            all_visuals=(*tables, *pdf_visuals),
            pdf_visual_extraction_status=status,
            pdf_visual_limitations=findings,
        )


def _source_identifier(arxiv_id: object, source_revision: object) -> str:
    """Mengubah kolom basis data kanonik menjadi identifier ketat acquirer."""

    identifier = str(arxiv_id or "").strip()
    if identifier.casefold().startswith("arxiv:"):
        identifier = identifier.split(":", 1)[1]
    if identifier.casefold().startswith("https://arxiv.org/abs/"):
        identifier = identifier.rsplit("/", 1)[-1]
    revision = str(source_revision or "").strip()
    if revision and not revision.casefold().startswith("v"):
        revision = f"v{revision}"
    return f"{identifier}{revision}"


def _pdf_visual_record(
    figure: PdfFigureAsset,
    source_section_id: str,
    source_order: int,
    report_id=None,
    attempt_number=0,
) -> VisualRecord:
    """Mengekspos hanya provenans PDF milik alat; pengiriman byte dimiliki T13."""

    return VisualRecord(
        visual_id=figure.figure_id,
        kind="figure",
        source_section_id=source_section_id,
        source_order=source_order,
        caption=figure.caption or "Caption PDF asli tidak tersedia.",
        assets=(),
        table_rows=(),
        has_inline_svg=False,
        source_position=SourcePosition(line=0, column=0),
        page_number=figure.page_number,
        source_hash=figure.source_hash,
        asset_hash=figure.asset_hash,
        mime_type=figure.mime_type,
        asset_status="pending_durable_delivery",
        asset_id=(str(asset_id_for_visual(report_id, figure.figure_id, figure.asset_hash, attempt_number=attempt_number)) if report_id else None),
        asset_payload=figure.payload,
    )
