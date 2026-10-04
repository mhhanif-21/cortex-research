"""Deterministic normalization for trusted Native/ar5iv full-text HTML.

The acquirer owns network policy. This module treats the resulting HTML as
untrusted inert data and produces source-grounded structure for later report
planning. It does not call an LLM, fetch assets, render HTML, or persist data.
"""

from __future__ import annotations

from compute_worker.integration.arxiv_html_acquirer import AcquiredHtmlSource
from compute_worker.service.html_paper_normalizer_models import (
    AssetReference,
    FormulaRecord,
    HtmlNormalizationError,
    NormalizedPaper,
    SectionKind,
    SourcePosition,
    SourceSection,
    VisualRecord,
    _direct_exclusion_reason,
    _normalize_space,
)
from compute_worker.service.html_paper_normalizer_parser import _PaperHtmlParser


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
