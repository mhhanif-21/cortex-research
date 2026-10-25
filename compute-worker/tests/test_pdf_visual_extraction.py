from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from io import BytesIO

import pytest
from pypdf import PdfWriter
from PIL import Image

from contracts.report_pipeline_v2 import ContentPlanOutput, SectionBodiesOutput, StructurePlanOutput
from compute_worker.integration.arxiv_pdf_visual_extractor import (
    AcquiredPdfSource,
    ArxivPdfAcquirer,
    PdfFigureExtractor,
    PdfVisualError,
    PdfVisualExtractionResult,
)
from compute_worker.integration.v2_report_source import AsyncpgV2NormalizedPaperLoader
from compute_worker.service.html_paper_normalizer import (
    NormalizedPaper,
    SourcePosition,
    SourceSection,
)
from compute_worker.service.report_materializer import HtmlReportMaterializer, ReportMaterializationError
from compute_worker.service.safe_report_renderer import SafeReportHtmlRenderer


class _Response:
    status = 200

    def __init__(self, payload: bytes, url: str) -> None:
        self._payload = payload
        self.headers = {"Content-Type": "application/pdf", "Content-Length": str(len(payload))}
        self._url = url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size: int = -1) -> bytes:
        if size < 0:
            return self._payload
        chunk, self._payload = self._payload[:size], self._payload[size:]
        return chunk

    def geturl(self) -> str:
        return self._url


def _blank_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def _jpeg(color="white") -> bytes:
    """Membuat JPEG sah agar uji PDF memeriksa decoder gambar produksi."""
    output = BytesIO()
    with Image.new("RGB", (16, 16), color) as image:
        image.save(output, format="JPEG")
    return output.getvalue()


def _pdf_source(payload: bytes = b"%PDF-1.7\n") -> AcquiredPdfSource:
    return AcquiredPdfSource(
        paper_identifier="2401.12345v3",
        requested_url="https://arxiv.org/pdf/2401.12345v3.pdf",
        final_url="https://arxiv.org/pdf/2401.12345v3.pdf",
        content_type="application/pdf",
        payload=payload,
        source_hash=f"sha256:{hashlib.sha256(payload).hexdigest()}",
    )


class _ImageObject(dict):
    def __init__(self, payload: bytes, *, supported: bool = True) -> None:
        super().__init__(
            {
                "/Subtype": "/Image",
                "/Filter": "/DCTDecode" if supported else "/FlateDecode",
                "/Width": 2,
                "/Height": 3,
            }
        )
        self._payload = payload

    def get_data(self) -> bytes:
        return self._payload


class _Reference:
    def __init__(self, image: _ImageObject) -> None:
        self._image = image

    def get_object(self) -> _ImageObject:
        return self._image


class _Page(dict):
    def __init__(self, images: list[_ImageObject], text: str = "Figure 1: Original PDF caption") -> None:
        super().__init__({"/Resources": {"/XObject": {f"/Im{index}": _Reference(image) for index, image in enumerate(images)}}})
        self._text = text

    def extract_text(self) -> str:
        return self._text


class _Reader:
    def __init__(self, pages: list[_Page]) -> None:
        self.pages = pages


def _paper(**changes) -> NormalizedPaper:
    section = SourceSection(
        section_id="abstract",
        heading="Abstract",
        source_heading_level=2,
        heading_level=2,
        parent_section_id=None,
        source_order=1,
        direct_text="Source-backed abstract.",
        kind="content_section",
        excluded_reason=None,
        source_position=SourcePosition(line=1, column=0),
    )
    values = dict(
        schema_id="normalized-paper",
        schema_version="2.0",
        pipeline_version="html_single_paper_v2",
        paper_identifier="2401.12345v3",
        title="Original PDF Paper",
        source_mode="native_arxiv_html",
        source_url="https://arxiv.org/html/2401.12345v3",
        source_hash="sha256:" + "a" * 64,
        source_outline=(section,),
        reportable_outline=(section,),
        visual_manifest=(),
        all_visuals=(),
        formulas=(),
        excluded_section_ids=(),
        source_text="Source-backed abstract.",
    )
    values.update(changes)
    return NormalizedPaper(**values)


@pytest.mark.asyncio
async def test_original_pdf_acquisition_has_allowlisted_revision_and_hash_provenance() -> None:
    payload = _blank_pdf()
    acquirer = ArxivPdfAcquirer(
        opener=lambda request, timeout: _Response(payload, request.full_url)
    )

    source = await acquirer.acquire("2401.12345v3")

    assert source.final_url.endswith("2401.12345v3.pdf")
    assert source.source_hash == f"sha256:{hashlib.sha256(payload).hexdigest()}"


@pytest.mark.asyncio
async def test_original_pdf_acquisition_rejects_oversize_and_arbitrary_redirects() -> None:
    payload = _blank_pdf()
    oversized = ArxivPdfAcquirer(max_bytes=1024, opener=lambda request, timeout: _Response(payload * 100, request.full_url))
    with pytest.raises(PdfVisualError, match="size limit"):
        await oversized.acquire("2401.12345v3")

    redirected = ArxivPdfAcquirer(
        opener=lambda request, timeout: _Response(payload, "https://example.com/pdf/2401.12345v3.pdf")
    )
    with pytest.raises(PdfVisualError, match="allowlist"):
        await redirected.acquire("2401.12345v3")


def test_pdf_fixture_statuses_cover_normal_no_figure_corrupt_partial_and_multiple() -> None:
    normal = PdfFigureExtractor(
        reader_factory=lambda stream, strict: _Reader([_Page([_ImageObject(_jpeg())])])
    ).extract(_pdf_source())
    multiple = PdfFigureExtractor(
        reader_factory=lambda stream, strict: _Reader([_Page([_ImageObject(_jpeg()), _ImageObject(_jpeg("black"))])])
    ).extract(_pdf_source())
    partial = PdfFigureExtractor(
        reader_factory=lambda stream, strict: _Reader([_Page([_ImageObject(_jpeg()), _ImageObject(b"raw" , supported=False)])])
    ).extract(_pdf_source())
    no_figure = PdfFigureExtractor().extract(_pdf_source(_blank_pdf()))
    corrupt = PdfFigureExtractor().extract(_pdf_source(b"%PDF-corrupt"))

    assert normal.status == "complete" and normal.figures[0].figure_id == "pdf-figure-1"
    assert normal.figures[0].source_hash == _pdf_source().source_hash
    assert len(multiple.figures) == 2 and multiple.figures[1].figure_id == "pdf-figure-2"
    assert partial.status == "partial" and len(partial.figures) == 1
    assert no_figure.status == "empty"
    assert corrupt.status == "failed"


def test_pdf_bad_image_does_not_hide_following_valid_image() -> None:
    """JPEG rusak ditolak dan gambar sah berikutnya tetap dapat dikirim."""
    result = PdfFigureExtractor(
        reader_factory=lambda stream, strict: _Reader([_Page([_ImageObject(b"invalid JPEG"), _ImageObject(_jpeg())])])
    ).extract(_pdf_source())
    assert result.status == "partial" and len(result.figures) == 1
    with Image.open(BytesIO(result.figures[0].payload)) as image:
        assert image.format == "JPEG"


@pytest.mark.asyncio
async def test_loader_attaches_only_pdf_tool_owned_figure_ids_and_preserves_partial_limitation() -> None:
    source = _pdf_source(b"%PDF-fake")
    extraction = PdfVisualExtractionResult(
        status="partial",
        figures=PdfFigureExtractor(
            reader_factory=lambda stream, strict: _Reader([_Page([_ImageObject(_jpeg())])])
        ).extract(source).figures,
        findings=("page_2_extraction_failed",),
    )

    class _PdfAcquirer:
        async def acquire(self, identifier):
            assert identifier == "2401.12345v3"
            return source

    class _Extractor:
        def extract(self, received):
            assert received == source
            return extraction

    loader = AsyncpgV2NormalizedPaperLoader(
        None,
        pdf_acquirer=_PdfAcquirer(),
        pdf_figure_extractor=_Extractor(),
    )
    attached = await loader._attach_original_pdf_visuals(_paper(), "2401.12345v3")

    assert attached.source_mode == "original_arxiv_pdf"
    assert attached.source_hash == source.source_hash
    assert attached.visual_manifest[0].visual_id == "pdf-figure-1"
    assert attached.visual_manifest[0].asset_status == "pending_durable_delivery"
    assert attached.pdf_visual_limitations == ("page_2_extraction_failed",)

    content_plan = ContentPlanOutput(key_findings=[{
        "finding_id": "finding-1", "source_section_ids": ["abstract"],
        "evidence_refs": ["source:abstract"], "summary": "Ringkasan sumber.",
    }], visual_plan=[{
        "visual_id": "pdf-figure-1", "reason": "Relevan.", "evidence_refs": ["source:abstract"],
    }])
    structure_plan = StructurePlanOutput(report_sections=[{
        "source_section_id": "abstract", "heading": "Abstract", "heading_level": 2,
        "section_kind": "content_section", "purpose_id": "abstract_summary",
        "key_point_ids": ["finding-1"],
        "visual_placements": [{"visual_id": "pdf-figure-1", "placement_intent": "after_summary", "needs_interpretation": False}],
    }])
    bodies = SectionBodiesOutput(section_bodies=[{
        "source_section_id": "abstract", "prose_indonesian": "Bagian ini merangkum sumber.",
        "visual_leads": [{"visual_id": "pdf-figure-1", "lead_indonesian": "Figur asli.", "evidence_refs": ["source:abstract"]}],
        "evidence_refs": ["source:abstract"],
    }])
    report = HtmlReportMaterializer().materialize(
        paper=attached, content_plan=content_plan, structure_plan=structure_plan, section_bodies=bodies
    )
    rendered = SafeReportHtmlRenderer().render(report=report, paper=attached, controlled_asset_urls={})

    assert "Keterbatasan visual" in report.markdown_content
    assert "pending-durable-delivery" in rendered.html_content
    assert "https://" not in rendered.html_content

    unknown = ContentPlanOutput(key_findings=content_plan.key_findings, visual_plan=[{
        "visual_id": "https://evil.example/x", "reason": "bad", "evidence_refs": ["source:abstract"],
    }])
    with pytest.raises(ReportMaterializationError, match="unknown source visual"):
        HtmlReportMaterializer().materialize(
            paper=attached, content_plan=unknown, structure_plan=structure_plan, section_bodies=bodies
        )
