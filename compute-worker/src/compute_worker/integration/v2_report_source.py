"""Tenant-scoped source loading for the ``html_single_paper_v2`` worker route."""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
from collections.abc import Callable
from dataclasses import replace
from io import BytesIO
from uuid import UUID
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

from compute_worker.domain.job import Job
from compute_worker.domain.private_artifact import PrivateArtifactError, PrivateArtifactStore
from compute_worker.domain.report_asset_identity import (
    asset_id_for_visual,
    core_asset_path,
    report_id_for_job,
)
from compute_worker.integration.arxiv_html_acquirer import (
    ArxivFullTextHtmlAcquirer,
)
from compute_worker.integration.arxiv_pdf_visual_extractor import (
    ArxivPdfAcquirer,
    PdfFigureAsset,
    PdfFigureExtractor,
    PdfVisualError,
)
from compute_worker.service.html_paper_normalizer import (
    HtmlPaperNormalizer,
    NormalizedPaper,
    SourcePosition,
    VisualRecord,
)
from compute_worker.service.v2_report_execution import _paper_id_from_business_key


DEFAULT_ASSET_TIMEOUT_SECONDS = 15.0
DEFAULT_ASSET_MAX_BYTES = 4 * 1024 * 1024
_ALLOWED_ASSET_TYPES = frozenset(
    {
        "image/gif",
        "image/jpeg",
        "image/png",
        "image/svg+xml",
        "image/webp",
    }
)
_SAFE_DIGEST = re.compile(r"^[0-9a-f]{64}$")


class V2SourceStateError(RuntimeError):
    """The queued v2 job cannot use the current tenant-scoped paper state."""


class ControlledAssetMaterializer:
    """Fetch only normalizer-approved same-host image assets into private storage."""

    def __init__(
        self,
        store: PrivateArtifactStore,
        *,
        timeout_seconds: float = DEFAULT_ASSET_TIMEOUT_SECONDS,
        max_bytes: int = DEFAULT_ASSET_MAX_BYTES,
        opener: Callable[..., object] | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("asset timeout must be positive")
        if max_bytes < 1024:
            raise ValueError("asset max bytes must be at least 1024")
        self._store = store
        self._timeout_seconds = timeout_seconds
        self._max_bytes = max_bytes
        self._opener = opener or build_opener().open

    async def materialize(self, paper: NormalizedPaper) -> dict[str, str]:
        """Return local asset paths; failed optional figures are omitted safely."""

        controlled: dict[str, str] = {}
        for visual in paper.visual_manifest:
            if visual.kind != "figure":
                continue
            asset_url = next(
                (
                    asset.asset_url
                    for asset in visual.assets
                    if asset.status == "approved" and asset.asset_url
                ),
                None,
            )
            if asset_url is None:
                continue
            try:
                payload, content_type = await asyncio.to_thread(
                    self._fetch, asset_url, paper.source_url
                )
            except (HTTPError, OSError, URLError, TimeoutError, ValueError, PrivateArtifactError):
                # UC-004/A2 permits a report without an image that cannot be
                # safely extracted.  The source manifest remains private.
                continue
            asset_digest = hashlib.sha256(payload).hexdigest()
            source_digest = paper.source_hash.removeprefix("sha256:")
            if not _SAFE_DIGEST.fullmatch(source_digest):
                source_digest = hashlib.sha256(paper.source_hash.encode()).hexdigest()
            key = f"assets/{source_digest}/{asset_digest}"
            self._store.put_immutable(
                key=key,
                payload=payload,
                content_type=content_type,
                metadata={
                    "pipeline_version": paper.pipeline_version,
                    "source_hash": paper.source_hash,
                    "visual_id_hash": hashlib.sha256(visual.visual_id.encode()).hexdigest(),
                },
            )
            # The Core asset endpoint will resolve this private object in the
            # production runtime.  Raw source URLs never reach report HTML.
            controlled[visual.visual_id] = f"/assets/{source_digest}/{asset_digest}"
        return controlled

    def _fetch(self, asset_url: str, source_url: str) -> tuple[bytes, str]:
        self._validate_asset_url(asset_url, source_url)
        response = self._opener(
            Request(
                asset_url,
                headers={"Accept": "image/*", "User-Agent": "cortex-research/2.0"},
                method="GET",
            ),
            timeout=self._timeout_seconds,
        )
        with response:
            status = int(getattr(response, "status", 200) or 200)
            if status != 200:
                raise OSError("asset request did not succeed")
            headers = getattr(response, "headers", None)
            get_header = getattr(headers, "get", None)
            raw_content_type = str(get_header("Content-Type", "") if callable(get_header) else "")
            content_type = raw_content_type.split(";", 1)[0].strip().lower()
            if content_type not in _ALLOWED_ASSET_TYPES:
                raise ValueError("asset content type is not allowed")
            raw_length = str(get_header("Content-Length", "") if callable(get_header) else "")
            if raw_length and int(raw_length) > self._max_bytes:
                raise ValueError("asset is too large")
            read = getattr(response, "read", None)
            if not callable(read):
                raise ValueError("asset response is invalid")
            chunks: list[bytes] = []
            total = 0
            while total <= self._max_bytes:
                chunk = read(min(64 * 1024, self._max_bytes + 1 - total))
                if not chunk:
                    break
                if not isinstance(chunk, bytes):
                    raise ValueError("asset response is invalid")
                chunks.append(chunk)
                total += len(chunk)
                if total > self._max_bytes:
                    raise ValueError("asset is too large")
            payload = b"".join(chunks)
            if not payload:
                raise ValueError("asset is empty")
            return payload, content_type

    @staticmethod
    def _validate_asset_url(asset_url: str, source_url: str) -> None:
        asset = urlsplit(asset_url)
        source = urlsplit(source_url)
        if (
            asset.scheme != "https"
            or asset.username is not None
            or asset.password is not None
            or asset.port not in (None, 443)
            or not asset.hostname
            or asset.hostname.casefold() != (source.hostname or "").casefold()
        ):
            raise ValueError("asset URL is outside the normalized source host")


class AsyncpgV2NormalizedPaperLoader:
    """Load one processing paper under the exact queue tenant/user scope."""

    def __init__(
        self,
        pool,
        *,
        acquirer: ArxivFullTextHtmlAcquirer | None = None,
        pdf_acquirer: ArxivPdfAcquirer | None = None,
        pdf_figure_extractor: PdfFigureExtractor | None = None,
        normalizer: HtmlPaperNormalizer | None = None,
        asset_materializer: ControlledAssetMaterializer | None = None,
    ) -> None:
        self._pool = pool
        self._asset_materializer = asset_materializer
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
        paper_id = _paper_id_from_business_key(job.business_key)
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT id, tenant_id, user_id, arxiv_id, source_revision, status
                FROM papers
                WHERE id = $1 AND tenant_id = $2 AND user_id = $3
                """,
                paper_id,
                job.tenant_id,
                job.user_id,
            )
        if row is None:
            raise V2SourceStateError("paper is missing or outside the job scope")
        if str(row["status"]).casefold() != "processing":
            raise V2SourceStateError("paper is not in processing state")

        identifier = _source_identifier(row["arxiv_id"], row["source_revision"])
        acquired = await self._acquirer.acquire(identifier)
        normalized = self._normalizer.normalize(acquired)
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
        """Fetch approved figures from the HTML source and convert to deliverable JPEG assets."""

        report_id = report_id_for_job(job.id) if job is not None else None
        updated_visuals = []
        for visual in normalized.visual_manifest:
            if visual.kind != "figure":
                updated_visuals.append(visual)
                continue
            asset_url = next(
                (a.asset_url for a in visual.assets if a.status == "approved" and a.asset_url),
                None,
            )
            if not asset_url:
                continue
            try:
                payload, content_type = await asyncio.to_thread(self._fetch_html_asset, asset_url)
                try:
                    from PIL import Image

                    img = Image.open(BytesIO(payload))
                    if img.mode in ("RGBA", "LA", "P"):
                        img = img.convert("RGB")
                    elif img.mode not in ("RGB", "L"):
                        img = img.convert("RGB")
                    buf = BytesIO()
                    img.save(buf, format="JPEG", quality=90)
                    jpeg_payload = buf.getvalue()
                except Exception:
                    jpeg_payload = payload
                asset_hash = f"sha256:{hashlib.sha256(jpeg_payload).hexdigest()}"
                asset_id = str(asset_id_for_visual(report_id, visual.visual_id, asset_hash)) if report_id else None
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

    def _fetch_html_asset(self, url: str) -> tuple[bytes, str]:
        req = Request(
            url,
            headers={"User-Agent": "CortexResearch/2.0", "Accept": "image/*"},
            method="GET",
        )
        with build_opener().open(req, timeout=15.0) as resp:
            data = resp.read()
            ctype = resp.headers.get("Content-Type", "image/png").split(";")[0].strip()
            return data, ctype

    async def _attach_original_pdf_visuals(
        self,
        normalized: NormalizedPaper,
        identifier: str,
        job: Job | None = None,
    ) -> NormalizedPaper:
        """Prefer original-PDF figures; PDF failure remains a visible non-fatal limitation."""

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

        extraction = self._pdf_figure_extractor.extract(source)
        tables = tuple(visual for visual in normalized.visual_manifest if visual.kind == "table")
        source_section_id = normalized.reportable_outline[0].section_id
        report_id = report_id_for_job(job.id) if job is not None else None
        deliverable = tuple(figure for figure in extraction.figures if figure.mime_type == "image/jpeg")
        rejected_count = len(extraction.figures) - len(deliverable)
        findings = extraction.findings + (("unsupported_pdf_visual_mime",) if rejected_count else ())
        status = "partial" if rejected_count and extraction.status == "complete" else extraction.status
        pdf_visuals = tuple(
            _pdf_visual_record(figure, source_section_id, len(tables) + index, report_id)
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
    """Convert canonical database columns to the acquirer's strict identifier."""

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
) -> VisualRecord:
    """Expose only tool-owned PDF provenance; T13 owns durable byte delivery."""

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
        asset_id=(str(asset_id_for_visual(report_id, figure.figure_id, figure.asset_hash)) if report_id else None),
        asset_payload=figure.payload,
    )


__all__ = [
    "AsyncpgV2NormalizedPaperLoader",
    "ControlledAssetMaterializer",
    "DEFAULT_ASSET_MAX_BYTES",
    "DEFAULT_ASSET_TIMEOUT_SECONDS",
    "V2SourceStateError",
]
