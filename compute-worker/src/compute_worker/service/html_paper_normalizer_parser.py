"""Parser inti HTML paper yang menggabungkan seluruh mixin normalisasi."""

from __future__ import annotations

from html.parser import HTMLParser

from compute_worker.service.html_paper_normalizer_models import (
    FormulaRecord,
    HtmlNormalizationError,
    SourcePosition,
    VisualRecord,
    _SKIP_TAGS,
    _SectionBuilder,
    _heading_key,
    _normalize_space,
    _sanitize_asset_url,
)
from compute_worker.service.html_paper_normalizer_parser_visual import (
    _PaperHtmlParserVisualMixin,
)


class _PaperHtmlParserCoreMixin:
    """State heading, section, dan event handler parser HTML inert."""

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

    def _finish_heading(self) -> None:
        if self._heading is None:
            raise HtmlNormalizationError("heading state is missing")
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
                if not isinstance(assets, list):
                    raise HtmlNormalizationError("visual asset accumulator is invalid")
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
                if not isinstance(row, list):
                    raise HtmlNormalizationError("visual table row is invalid")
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
            if not isinstance(target, list):
                raise HtmlNormalizationError("math capture target is invalid")
            target.append(data)
            return
        if self._visual is not None:
            if int(self._visual["caption_depth"]) > 0:
                caption = self._visual["caption_parts"]
                if not isinstance(caption, list):
                    raise HtmlNormalizationError("visual caption accumulator is invalid")
                caption.append(data)
            elif self._visual["cell"] is not None:
                parts = self._visual["cell"]["parts"]
                if not isinstance(parts, list):
                    raise HtmlNormalizationError("visual cell accumulator is invalid")
                parts.append(data)
            return
        if self._heading is not None:
            parts = self._heading["parts"]
            if not isinstance(parts, list):
                raise HtmlNormalizationError("heading accumulator is invalid")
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


class _PaperHtmlParser(_PaperHtmlParserVisualMixin, _PaperHtmlParserCoreMixin, HTMLParser):
    """Parse one inert document root into source sections and visual context."""
