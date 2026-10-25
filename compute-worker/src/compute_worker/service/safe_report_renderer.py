"""Renderer HTML offline yang aman untuk laporan Markdown v2 kanonik."""

from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from compute_worker.service.html_paper_normalizer import NormalizedPaper, VisualRecord
from compute_worker.service.report_materializer import (
    CanonicalMarkdownReport,
    VISUAL_MARKER_PREFIX,
    VISUAL_MARKER_SUFFIX,
)


_HEADING_PATTERN = re.compile(r"^(#{1,6}) (.+)$")
_MARKER_PATTERN = re.compile(
    r"^" + re.escape(VISUAL_MARKER_PREFIX) + r"([A-Za-z0-9._:-]+)" + re.escape(VISUAL_MARKER_SUFFIX) + r"$"
)
_INLINE_MATH_PATTERN = re.compile(r"\\\((.+?)\\\)")
_FORBIDDEN_HTML = re.compile(r"<\s*(?:script|iframe|object|embed)\b|\bon\w+\s*=", re.IGNORECASE)


class ReportRenderError(ValueError):
    """Canonical report cannot be safely rendered or validated offline."""


@dataclass(frozen=True)
class RenderedHtmlReport:
    """Safe final HTML plus a content hash for later atomic persistence."""

    pipeline_version: str
    html_content: str
    content_hash: str
    visual_ids: tuple[str, ...]


class SafeReportHtmlRenderer:
    """Render the v2 Markdown subset using static offline math markup."""

    def render(
        self,
        *,
        report: CanonicalMarkdownReport,
        paper: NormalizedPaper,
        controlled_asset_urls: dict[str, str],
    ) -> RenderedHtmlReport:
        """Render a validated canonical report without network-capable output."""

        self._validate_canonical_input(report, paper)
        visual_by_id = {visual.visual_id: visual for visual in paper.visual_manifest}
        parts = [
            '<article class="cortex-report" data-pipeline-version="html_single_paper_v2">',
            '<style data-katex-runtime="offline-static-v1">'
            '.cortex-report{line-height:1.55}.katex{font-family:serif}.report-visual{max-width:100%}'
            '</style>',
        ]
        paragraph_lines: list[str] = []
        emitted_visual_ids: list[str] = []

        def flush_paragraph() -> None:
            """Menyelesaikan buffer paragraf Markdown ke elemen HTML yang telah di-escape."""
            if paragraph_lines:
                text = " ".join(line.strip() for line in paragraph_lines).strip()
                if text:
                    parts.append(f"<p>{_render_inline_math(text)}</p>")
                paragraph_lines.clear()

        for line in report.markdown_content.splitlines():
            heading = _HEADING_PATTERN.match(line)
            marker = _MARKER_PATTERN.match(line)
            if heading is not None:
                flush_paragraph()
                level = len(heading.group(1))
                parts.append(f"<h{level}>{html.escape(heading.group(2), quote=False)}</h{level}>")
            elif marker is not None:
                flush_paragraph()
                visual_id = marker.group(1)
                visual = visual_by_id.get(visual_id)
                if visual is None:
                    raise ReportRenderError("visual marker is not present in the source manifest")
                parts.append(self._render_visual(visual, controlled_asset_urls))
                emitted_visual_ids.append(visual_id)
            elif not line.strip():
                flush_paragraph()
            else:
                paragraph_lines.append(line)
        flush_paragraph()
        parts.append("</article>")
        html_content = "".join(parts)
        rendered = RenderedHtmlReport(
            pipeline_version=report.pipeline_version,
            html_content=html_content,
            content_hash=f"sha256:{hashlib.sha256(html_content.encode('utf-8')).hexdigest()}",
            visual_ids=tuple(emitted_visual_ids),
        )
        self._validate_rendered_html(rendered, paper, report.visual_ids)
        return rendered

    @staticmethod
    def _validate_canonical_input(report: CanonicalMarkdownReport, paper: NormalizedPaper) -> None:
        """Memvalidasi masukan renderer sesuai rencana dan manifest laporan kanonik."""
        if report.pipeline_version != "html_single_paper_v2" or paper.pipeline_version != report.pipeline_version:
            raise ReportRenderError("renderer accepts only matching html_single_paper_v2 artifacts")
        expected_headings = [(1, paper.title)] + [
            (section.heading_level, section.heading) for section in paper.reportable_outline
        ]
        actual_headings = [
            (len(match.group(1)), match.group(2))
            for line in report.markdown_content.splitlines()
            if (match := _HEADING_PATTERN.match(line)) is not None
        ]
        if actual_headings != expected_headings:
            raise ReportRenderError("canonical Markdown hierarchy differs from the normalized source")
        marker_ids = [
            match.group(1)
            for line in report.markdown_content.splitlines()
            if (match := _MARKER_PATTERN.match(line)) is not None
        ]
        if tuple(marker_ids) != report.visual_ids:
            raise ReportRenderError("canonical Markdown visual markers do not match report lineage")

    @staticmethod
    def _render_visual(visual: VisualRecord, controlled_asset_urls: dict[str, str]) -> str:
        """Merender visual dengan referensi aset dan caption yang lolos validasi."""
        visual_id = html.escape(visual.visual_id, quote=True)
        caption = html.escape(visual.caption, quote=False)
        if visual.kind == "table":
            rows = visual.table_rows
            if not rows:
                raise ReportRenderError("source table has no safe cell rows")
            rendered_rows: list[str] = []
            for index, row in enumerate(rows):
                cell_tag = "th" if index == 0 else "td"
                cells = "".join(
                    f"<{cell_tag}>{html.escape(cell, quote=False)}</{cell_tag}>" for cell in row
                )
                rendered_rows.append(f"<tr>{cells}</tr>")
            return (
                f'<figure class="report-visual" data-visual-id="{visual_id}">'
                f"<table><tbody>{''.join(rendered_rows)}</tbody></table>"
                f"<figcaption>{caption}</figcaption></figure>"
            )

        asset_url = controlled_asset_urls.get(visual.visual_id)
        if asset_url is None and visual.asset_status == "pending_durable_delivery":
            return (
                f'<figure class="report-visual" data-visual-id="{visual_id}" '
                'data-asset-status="pending-durable-delivery">'
                f"<figcaption>{caption or 'Figure dari PDF asli'} — asset akan tersedia setelah delivery privat selesai.</figcaption>"
                "</figure>"
            )
        if asset_url is None or not _is_controlled_asset_url(asset_url):
            raise ReportRenderError("figure requires a controlled local asset URL")
        return (
            f'<figure class="report-visual" data-visual-id="{visual_id}">'
            f'<img src="{html.escape(asset_url, quote=True)}" alt="{caption}">'
            f"<figcaption>{caption}</figcaption></figure>"
        )

    @staticmethod
    def _validate_rendered_html(
        rendered: RenderedHtmlReport,
        paper: NormalizedPaper,
        expected_visual_ids: tuple[str, ...],
    ) -> None:
        """Memeriksa HTML hasil render terhadap allowlist tag, atribut dan referensi aset."""
        content = rendered.html_content
        if _FORBIDDEN_HTML.search(content):
            raise ReportRenderError("rendered HTML contains forbidden active content")
        if "http://" in content or "https://" in content or "//" in content:
            raise ReportRenderError("rendered HTML must not contain network-capable URLs")
        if 'data-katex-runtime="offline-static-v1"' not in content:
            raise ReportRenderError("offline math runtime marker is required")
        if rendered.visual_ids != expected_visual_ids:
            raise ReportRenderError("rendered visual sequence differs from canonical Markdown")
        if f"<h1>{html.escape(paper.title, quote=False)}</h1>" not in content:
            raise ReportRenderError("rendered HTML is missing the original source title")
        for visual_id in expected_visual_ids:
            escaped_id = html.escape(visual_id, quote=True)
            if content.count(f'data-visual-id="{escaped_id}"') != 1:
                raise ReportRenderError("every planned visual must render exactly once")


def _is_controlled_asset_url(value: str) -> bool:
    """Memeriksa apakah URL visual berasal dari rute aset privat yang dikendalikan aplikasi."""
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return (
        not parsed.scheme
        and not parsed.netloc
        and (
            parsed.path.startswith("/assets/")
            or re.fullmatch(r"/v1/reports/[0-9a-f-]{36}/assets/[0-9a-f-]{36}", parsed.path) is not None
        )
        and "/../" not in parsed.path
        and not parsed.path.endswith("/..")
        and "\\" not in parsed.path
    )


def _render_inline_math(value: str) -> str:
    """Escape prose and emit static MathML-like KaTeX-compatible markup."""

    parts: list[str] = []
    cursor = 0
    for match in _INLINE_MATH_PATTERN.finditer(value):
        parts.append(html.escape(value[cursor:match.start()], quote=False))
        formula = html.escape(match.group(1).strip(), quote=False)
        parts.append(
            '<span class="katex" data-katex-renderer="offline-static-v1">'
            f'<math><mtext>{formula}</mtext></math></span>'
        )
        cursor = match.end()
    parts.append(html.escape(value[cursor:], quote=False))
    return "".join(parts)


__all__ = ["RenderedHtmlReport", "ReportRenderError", "SafeReportHtmlRenderer"]
