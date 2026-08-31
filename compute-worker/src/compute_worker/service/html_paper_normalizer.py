"""Deterministic normalization for trusted Native/ar5iv full-text HTML.

The acquirer owns network policy. This module treats the resulting HTML as
untrusted inert data and produces source-grounded structure for later report
planning. It does not call an LLM, fetch assets, render HTML, or persist data.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Literal
from urllib.parse import urljoin, urlsplit

from compute_worker.integration.arxiv_html_acquirer import AcquiredHtmlSource


SectionKind = Literal["content_section", "container_only"]
VisualKind = Literal["figure", "table"]

_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)
_SKIP_TAGS = frozenset(
    {
        "script",
        "style",
        "noscript",
        "template",
        "iframe",
        "object",
        "embed",
        "nav",
        "footer",
        "header",
    }
)
_APPENDIX_PATTERN = re.compile(r"^(appendix|appendices)(?:\b|\s|:)", re.IGNORECASE)
_SUPPLEMENTARY_TITLES = frozenset(
    {
        "supplementary material",
        "supplementary materials",
        "supplementary information",
        "supporting information",
        "online appendix",
    }
)


class HtmlNormalizationError(ValueError):
    """Raised when a previously acquired document cannot form a safe source model."""


@dataclass(frozen=True)
class SourcePosition:
    """One source position from HTMLParser's one-based line/zero-based column."""

    line: int
    column: int


@dataclass(frozen=True)
class AssetReference:
    """An inert, validated asset reference; the normalizer never downloads it."""

    source_path: str
    asset_url: str | None
    status: Literal[
        "approved",
        "missing",
        "unsafe_scheme",
        "untrusted_host",
        "unsafe_url",
    ]


@dataclass(frozen=True)
class FormulaRecord:
    """A source formula with its owning section and location."""

    formula_id: str
    latex: str
    source_section_id: str
    source_order: int
    source_position: SourcePosition


@dataclass(frozen=True)
class VisualRecord:
    """A figure/table and its source-grounded context."""

    visual_id: str
    kind: VisualKind
    source_section_id: str
    source_order: int
    caption: str
    assets: tuple[AssetReference, ...]
    table_rows: tuple[tuple[str, ...], ...]
    has_inline_svg: bool
    source_position: SourcePosition
    page_number: int | None = None
    source_hash: str | None = None
    asset_hash: str | None = None
    mime_type: str | None = None
    asset_status: Literal["available", "pending_durable_delivery"] = "available"
    asset_id: str | None = None
    # Bytes exist only for the active Worker invocation.  Persistence removes
    # this field from the canonical JSON artifact after Storage accepts it.
    asset_payload: bytes | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class SourceSection:
    """One source heading, preserved even when excluded from the report."""

    section_id: str
    heading: str
    source_heading_level: int
    heading_level: int
    parent_section_id: str | None
    source_order: int
    direct_text: str
    kind: SectionKind
    excluded_reason: str | None
    source_position: SourcePosition


@dataclass(frozen=True)
class NormalizedPaper:
    """Versioned deterministic source model consumed by later pipeline batches."""

    schema_id: Literal["normalized-paper"]
    schema_version: Literal["2.0"]
    pipeline_version: Literal["html_single_paper_v2"]
    paper_identifier: str
    title: str
    source_mode: str
    source_url: str
    source_hash: str
    source_outline: tuple[SourceSection, ...]
    reportable_outline: tuple[SourceSection, ...]
    visual_manifest: tuple[VisualRecord, ...]
    all_visuals: tuple[VisualRecord, ...]
    formulas: tuple[FormulaRecord, ...]
    excluded_section_ids: tuple[str, ...]
    source_text: str
    pdf_visual_extraction_status: Literal["not_requested", "complete", "partial", "empty", "failed"] = "not_requested"
    pdf_visual_limitations: tuple[str, ...] = ()


@dataclass
class _SectionBuilder:
    section_id: str
    heading: str
    source_heading_level: int
    heading_level: int
    parent_section_id: str | None
    source_order: int
    source_position: SourcePosition
    direct_parts: list[str]
    visual_count: int = 0


def _normalize_space(value: str) -> str:
    return " ".join(value.split())


def _heading_key(value: str) -> str:
    return _normalize_space(value).casefold().rstrip(":")


def _direct_exclusion_reason(heading: str) -> str | None:
    key = _heading_key(heading)
    if key in {"keywords", "index terms"}:
        return "keyword_metadata"
    if key.startswith("acknowledg"):
        return "acknowledgment"
    if key in {"references", "bibliography"}:
        return "references"
    if _APPENDIX_PATTERN.match(key) or key in _SUPPLEMENTARY_TITLES:
        return "appendix_or_supplementary"
    return None


def _sanitize_asset_url(source_url: str, source_path: str) -> AssetReference:
    candidate = source_path.strip()
    if not candidate:
        return AssetReference(source_path=source_path, asset_url=None, status="missing")

    try:
        resolved = urljoin(source_url, candidate)
        parsed = urlsplit(resolved)
        source = urlsplit(source_url)
        port = parsed.port
    except ValueError:
        return AssetReference(source_path=source_path, asset_url=None, status="unsafe_url")

    if parsed.scheme != "https":
        return AssetReference(source_path=source_path, asset_url=None, status="unsafe_scheme")
    if (
        parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or not parsed.hostname
    ):
        return AssetReference(source_path=source_path, asset_url=None, status="unsafe_url")
    if parsed.hostname.casefold() != (source.hostname or "").casefold():
        return AssetReference(source_path=source_path, asset_url=None, status="untrusted_host")
    return AssetReference(source_path=source_path, asset_url=resolved, status="approved")


class _PaperHtmlParser(HTMLParser):
    """Parse one inert document root into source sections and visual context."""

    def __init__(self, source_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self._source_url = source_url
        self._in_document = False
        self._article_depth = 0
        self._skip_depth = 0
        self._title: str | None = None
        self._heading: dict[str, object] | None = None
        self._section_stack: dict[int, str] = {}
        self._sections: list[_SectionBuilder] = []
        self._sections_by_id: dict[str, _SectionBuilder] = {}
        self._current_section_id: str | None = None
        self._visual: dict[str, object] | None = None
        self._visual_records: list[VisualRecord] = []
        self._formulas: list[FormulaRecord] = []
        self._math_capture: dict[str, object] | None = None

    @property
    def title(self) -> str | None:
        return self._title

    @property
    def sections(self) -> tuple[_SectionBuilder, ...]:
        return tuple(self._sections)

    @property
    def visuals(self) -> tuple[VisualRecord, ...]:
        return tuple(self._visual_records)

    @property
    def formulas(self) -> tuple[FormulaRecord, ...]:
        return tuple(self._formulas)

    @property
    def source_text(self) -> str:
        return "\n".join(
            section_text
            for section_text in (
                _normalize_space("".join(section.direct_parts)) for section in self._sections
            )
            if section_text
        )

    def _position(self) -> SourcePosition:
        line, column = self.getpos()
        return SourcePosition(line=line, column=column)

    def _current_section(self) -> _SectionBuilder | None:
        if self._current_section_id is None:
            return None
        return self._sections_by_id.get(self._current_section_id)

    def _start_visual(self, tag: str, attrs: Mapping[str, str]) -> None:
        class_names = set(attrs.get("class", "").split())
        kind: VisualKind = "table" if tag == "table" or "ltx_table" in class_names else "figure"
        visual_id = attrs.get("id") or f"{kind}-{len(self._visual_records) + 1}"
        self._visual = {
            "root_tag": tag,
            "kind": kind,
            "visual_id": visual_id,
            "source_section_id": self._current_section_id or "unsectioned",
            "source_position": self._position(),
            "caption_parts": [],
            "caption_depth": 0,
            "assets": [],
            "has_inline_svg": False,
            "nested_figure_depth": 0,
            "rows": [],
            "row": None,
            "cell": None,
            "pending_rowspans": {},
        }

    @staticmethod
    def _positive_span(value: str | None) -> int:
        try:
            return max(1, int(value or "1"))
        except ValueError:
            return 1

    def _finish_table_row(self) -> None:
        if self._visual is None or self._visual["row"] is None:
            return
        row = self._visual["row"]
        assert isinstance(row, list)
        if self._visual["cell"] is not None:
            row.append(self._visual["cell"])
            self._visual["cell"] = None

        occupied: dict[int, str] = {}
        pending = self._visual["pending_rowspans"]
        assert isinstance(pending, dict)
        for column, span in list(pending.items()):
            remaining, value = span
            occupied[column] = value
            if remaining <= 1:
                del pending[column]
            else:
                pending[column] = (remaining - 1, value)

        cursor = 0
        for cell in row:
            assert isinstance(cell, dict)
            while cursor in occupied:
                cursor += 1
            value = _normalize_space("".join(cell["parts"]))
            for offset in range(cell["colspan"]):
                column = cursor + offset
                occupied[column] = value
                if cell["rowspan"] > 1:
                    pending[column] = (cell["rowspan"] - 1, value)
            cursor += cell["colspan"]
        if occupied:
            rows = self._visual["rows"]
            assert isinstance(rows, list)
            rows.append(tuple(occupied.get(index, "") for index in range(max(occupied) + 1)))
        self._visual["row"] = None

    def _finish_visual(self) -> None:
        assert self._visual is not None
        self._finish_table_row()
        visual = self._visual
        caption = _normalize_space("".join(visual["caption_parts"]))
        assets = tuple(visual["assets"])
        if not caption and assets:
            caption = next(
                (
                    asset.source_path
                    for asset in assets
                    if isinstance(asset, AssetReference) and asset.source_path
                ),
                "(tanpa caption)",
            )
        record = VisualRecord(
            visual_id=str(visual["visual_id"]),
            kind=visual["kind"],
            source_section_id=str(visual["source_section_id"]),
            source_order=len(self._visual_records) + 1,
            caption=caption or "(tanpa caption)",
            assets=assets,
            table_rows=tuple(visual["rows"]),
            has_inline_svg=bool(visual["has_inline_svg"]),
            source_position=visual["source_position"],
        )
        self._visual_records.append(record)
        section = self._sections_by_id.get(record.source_section_id)
        if section is not None:
            section.visual_count += 1
        self._visual = None

    def _start_math(self, attrs: Mapping[str, str], target: list[str]) -> None:
        self._math_capture = {
            "depth": 1,
            "raw": [],
            "tex": [],
            "annotation_depth": None,
            "alttext": attrs.get("alttext") or attrs.get("aria-label"),
            "target": target,
            "source_position": self._position(),
            "source_section_id": self._current_section_id or "unsectioned",
        }

    def _continue_math(self, tag: str, attrs: Mapping[str, str]) -> None:
        assert self._math_capture is not None
        self._math_capture["depth"] = int(self._math_capture["depth"]) + 1
        if tag == "annotation" and attrs.get("encoding", "").lower() in {
            "application/x-tex",
            "application/x-latex",
        }:
            self._math_capture["annotation_depth"] = self._math_capture["depth"]

    def _finish_math(self, tag: str) -> bool:
        assert self._math_capture is not None
        capture = self._math_capture
        if tag == "annotation" and capture["annotation_depth"] == capture["depth"]:
            capture["annotation_depth"] = None
        capture["depth"] = int(capture["depth"]) - 1
        if tag != "math" or capture["depth"] != 0:
            return False

        formula = (
            str(capture["alttext"] or "")
            or _normalize_space("".join(capture["tex"]))
            or _normalize_space("".join(capture["raw"]))
        )
        if formula:
            target = capture["target"]
            assert isinstance(target, list)
            target.append(f"\\({formula}\\)")
            self._formulas.append(
                FormulaRecord(
                    formula_id=f"formula-{len(self._formulas) + 1}",
                    latex=formula,
                    source_section_id=str(capture["source_section_id"]),
                    source_order=len(self._formulas) + 1,
                    source_position=capture["source_position"],
                )
            )
        self._math_capture = None
        return True

    def _finish_heading(self) -> None:
        assert self._heading is not None
        heading = self._heading
        text = _normalize_space("".join(heading["parts"]))
        source_level = int(heading["source_level"])
        position = heading["source_position"]
        self._heading = None
        if not text:
            return

        if source_level == 1:
            if self._title is not None:
                raise HtmlNormalizationError("multiple H1 source titles are not supported")
            self._title = text
            self._section_stack.clear()
            self._current_section_id = None
            return
        if self._title is None:
            raise HtmlNormalizationError("source title H1 is required before report headings")

        section_id = str(heading["section_id"])
        if section_id in self._sections_by_id:
            section_id = f"{section_id}-{len(self._sections) + 1}"
        parent_candidates = [
            (level, candidate_id)
            for level, candidate_id in self._section_stack.items()
            if level < source_level
        ]
        parent_section_id = max(parent_candidates)[1] if parent_candidates else None
        for level in [level for level in self._section_stack if level >= source_level]:
            del self._section_stack[level]
        self._section_stack[source_level] = section_id
        section = _SectionBuilder(
            section_id=section_id,
            heading=text,
            source_heading_level=source_level,
            heading_level=2 if _heading_key(text) == "abstract" else source_level,
            parent_section_id=parent_section_id,
            source_order=len(self._sections) + 1,
            source_position=position,
            direct_parts=[],
        )
        self._sections.append(section)
        self._sections_by_id[section_id] = section
        self._current_section_id = section_id

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        normalized_tag = tag.lower()
        attributes = {name.lower(): value or "" for name, value in attrs}

        if not self._in_document:
            if normalized_tag == "article":
                self._in_document = True
                self._article_depth = 1
            return

        if normalized_tag == "article":
            self._article_depth += 1
        if normalized_tag in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if self._math_capture is not None:
            self._continue_math(normalized_tag, attributes)
            return
        if self._visual is not None:
            if normalized_tag == "figure":
                self._visual["nested_figure_depth"] = int(self._visual["nested_figure_depth"]) + 1
            elif normalized_tag in {"figcaption", "caption"}:
                if int(self._visual["nested_figure_depth"]) == 0:
                    self._visual["caption_depth"] = int(self._visual["caption_depth"]) + 1
            elif normalized_tag == "img":
                assets = self._visual["assets"]
                assert isinstance(assets, list)
                assets.append(_sanitize_asset_url(self._source_url, attributes.get("src", "")))
            elif normalized_tag == "svg":
                self._visual["has_inline_svg"] = True
            elif normalized_tag == "tr":
                self._finish_table_row()
                self._visual["row"] = []
            elif normalized_tag in {"td", "th"}:
                if self._visual["row"] is None:
                    self._visual["row"] = []
                self._visual["cell"] = {
                    "parts": [],
                    "colspan": self._positive_span(attributes.get("colspan")),
                    "rowspan": self._positive_span(attributes.get("rowspan")),
                }
            elif normalized_tag == "math":
                target: list[str] | None = None
                if int(self._visual["caption_depth"]) > 0:
                    target = self._visual["caption_parts"]
                elif self._visual["cell"] is not None:
                    target = self._visual["cell"]["parts"]
                if target is not None:
                    self._start_math(attributes, target)
            return

        if normalized_tag == "figure" or normalized_tag == "table":
            self._start_visual(normalized_tag, attributes)
            return
        if normalized_tag == "math":
            target: list[str] | None = None
            if self._heading is not None:
                target = self._heading["parts"]
            else:
                section = self._current_section()
                if section is not None:
                    target = section.direct_parts
            if target is not None:
                self._start_math(attributes, target)
            return
        if len(normalized_tag) == 2 and normalized_tag[0] == "h" and normalized_tag[1] in "123456":
            if self._heading is not None:
                raise HtmlNormalizationError("nested source headings are invalid")
            self._heading = {
                "source_level": int(normalized_tag[1]),
                "section_id": attributes.get("id") or f"section-{len(self._sections) + 1}",
                "parts": [],
                "source_position": self._position(),
            }

    def handle_endtag(self, tag: str) -> None:
        normalized_tag = tag.lower()
        if not self._in_document:
            return
        if normalized_tag in _SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth:
            return
        if self._math_capture is not None:
            self._finish_math(normalized_tag)
            return
        if self._visual is not None:
            if normalized_tag in {"figcaption", "caption"}:
                self._visual["caption_depth"] = max(0, int(self._visual["caption_depth"]) - 1)
            elif normalized_tag in {"td", "th"} and self._visual["cell"] is not None:
                row = self._visual["row"]
                assert isinstance(row, list)
                row.append(self._visual["cell"])
                self._visual["cell"] = None
            elif normalized_tag == "tr":
                self._finish_table_row()
            elif normalized_tag == "figure":
                if int(self._visual["nested_figure_depth"]) > 0:
                    self._visual["nested_figure_depth"] = int(self._visual["nested_figure_depth"]) - 1
                elif self._visual["root_tag"] == "figure":
                    self._finish_visual()
            elif normalized_tag == "table" and self._visual["root_tag"] == "table":
                self._finish_visual()
        elif (
            self._heading is not None
            and len(normalized_tag) == 2
            and normalized_tag[0] == "h"
            and normalized_tag[1] in "123456"
        ):
            self._finish_heading()

        if normalized_tag == "article":
            self._article_depth -= 1
            if self._article_depth == 0:
                self._in_document = False

    def handle_data(self, data: str) -> None:
        if not self._in_document or self._skip_depth:
            return
        if self._math_capture is not None:
            target_name = "tex" if self._math_capture["annotation_depth"] is not None else "raw"
            target = self._math_capture[target_name]
            assert isinstance(target, list)
            target.append(data)
            return
        if self._visual is not None:
            if int(self._visual["caption_depth"]) > 0:
                caption = self._visual["caption_parts"]
                assert isinstance(caption, list)
                caption.append(data)
            elif self._visual["cell"] is not None:
                parts = self._visual["cell"]["parts"]
                assert isinstance(parts, list)
                parts.append(data)
            return
        if self._heading is not None:
            parts = self._heading["parts"]
            assert isinstance(parts, list)
            parts.append(data)
            return
        section = self._current_section()
        if section is not None:
            section.direct_parts.append(data)

    def finalize(self) -> tuple[str, tuple[_SectionBuilder, ...], tuple[VisualRecord, ...], tuple[FormulaRecord, ...]]:
        if self._visual is not None:
            raise HtmlNormalizationError("source figure/table container is not closed")
        if self._heading is not None:
            raise HtmlNormalizationError("source heading is not closed")
        if self._in_document:
            raise HtmlNormalizationError("source article container is not closed")
        if self._title is None:
            raise HtmlNormalizationError("source title H1 is required")
        if not self._sections:
            raise HtmlNormalizationError("source paper has no report headings")
        return self._title, self.sections, self.visuals, self.formulas


class HtmlPaperNormalizer:
    """Convert an acquired full-text source into a deterministic source model."""

    def normalize(self, source: AcquiredHtmlSource) -> NormalizedPaper:
        if not source.html.strip():
            raise HtmlNormalizationError("acquired HTML source is empty")

        parser = _PaperHtmlParser(source.final_url)
        try:
            parser.feed(source.html)
            parser.close()
        except HtmlNormalizationError:
            raise
        except Exception as exc:
            raise HtmlNormalizationError("source HTML could not be parsed safely") from exc
        title, builders, visuals, formulas = parser.finalize()

        direct_reasons = {
            section.section_id: reason
            for section in builders
            if (reason := _direct_exclusion_reason(section.heading)) is not None
        }
        exclusion_by_id: dict[str, str | None] = {}
        source_sections: list[SourceSection] = []
        by_id = {section.section_id: section for section in builders}
        for section in builders:
            exclusion_reason = direct_reasons.get(section.section_id)
            parent_id = section.parent_section_id
            while exclusion_reason is None and parent_id is not None:
                parent_reason = exclusion_by_id.get(parent_id)
                if parent_reason is not None:
                    exclusion_reason = parent_reason
                    break
                parent = by_id.get(parent_id)
                parent_id = parent.parent_section_id if parent is not None else None

            direct_text = _normalize_space("".join(section.direct_parts))
            kind: SectionKind = (
                "content_section" if direct_text or section.visual_count else "container_only"
            )
            source_sections.append(
                SourceSection(
                    section_id=section.section_id,
                    heading=section.heading,
                    source_heading_level=section.source_heading_level,
                    heading_level=section.heading_level,
                    parent_section_id=section.parent_section_id,
                    source_order=section.source_order,
                    direct_text=direct_text,
                    kind=kind,
                    excluded_reason=exclusion_reason,
                    source_position=section.source_position,
                )
            )
            exclusion_by_id[section.section_id] = exclusion_reason

        reportable = tuple(section for section in source_sections if section.excluded_reason is None)
        if not reportable:
            raise HtmlNormalizationError("source paper has no reportable sections")
        reportable_ids = {section.section_id for section in reportable}
        reportable_visuals = tuple(
            visual for visual in visuals if visual.source_section_id in reportable_ids
        )
        return NormalizedPaper(
            schema_id="normalized-paper",
            schema_version="2.0",
            pipeline_version="html_single_paper_v2",
            paper_identifier=source.paper_identifier,
            title=title,
            source_mode=source.source_mode,
            source_url=source.final_url,
            source_hash=source.content_hash,
            source_outline=tuple(source_sections),
            reportable_outline=reportable,
            visual_manifest=reportable_visuals,
            all_visuals=visuals,
            formulas=formulas,
            excluded_section_ids=tuple(
                section.section_id for section in source_sections if section.excluded_reason is not None
            ),
            source_text=parser.source_text,
        )


def normalize_html_source(source: AcquiredHtmlSource) -> NormalizedPaper:
    """Convenience function for one-shot worker integrations."""

    return HtmlPaperNormalizer().normalize(source)


__all__ = [
    "AssetReference",
    "FormulaRecord",
    "HtmlNormalizationError",
    "HtmlPaperNormalizer",
    "NormalizedPaper",
    "SourcePosition",
    "SourceSection",
    "VisualRecord",
    "normalize_html_source",
]
