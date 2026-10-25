"""Materializer Markdown deterministik untuk pipeline laporan v2."""

from __future__ import annotations

from dataclasses import dataclass

from contracts.report_pipeline_v2 import (
    ContentPlanOutput,
    SectionBodiesOutput,
    StructurePlanOutput,
)
from compute_worker.service.html_paper_normalizer import NormalizedPaper


VISUAL_MARKER_PREFIX = "<!-- cortex-visual:"
VISUAL_MARKER_SUFFIX = " -->"


class ReportMaterializationError(ValueError):
    """The structured output cannot become a canonical source-grounded report."""


@dataclass(frozen=True)
class CanonicalMarkdownReport:
    """One canonical Markdown artifact before safe HTML rendering."""

    pipeline_version: str
    markdown_content: str
    source_section_ids: tuple[str, ...]
    visual_ids: tuple[str, ...]


def visual_marker(visual_id: str) -> str:
    """Return the only visual marker syntax the deterministic renderer accepts."""

    return f"{VISUAL_MARKER_PREFIX}{visual_id}{VISUAL_MARKER_SUFFIX}"


class HtmlReportMaterializer:
    """Materialize exact source headings, Indonesian prose, and planned visuals."""

    def materialize(
        self,
        *,
        paper: NormalizedPaper,
        content_plan: ContentPlanOutput,
        structure_plan: StructurePlanOutput,
        section_bodies: SectionBodiesOutput,
    ) -> CanonicalMarkdownReport:
        """Reject every hierarchy/body/visual mismatch before Markdown exists."""

        reportable_sections = paper.reportable_outline
        reportable_ids = tuple(section.section_id for section in reportable_sections)
        reportable_by_id = {section.section_id: section for section in reportable_sections}
        visual_by_id = {visual.visual_id: visual for visual in paper.visual_manifest}
        self._validate_content_plan(content_plan, set(reportable_ids), set(visual_by_id))
        self._validate_structure_plan(
            structure_plan,
            reportable_ids,
            reportable_by_id,
            {finding.finding_id for finding in content_plan.key_findings},
            {visual.visual_id for visual in content_plan.visual_plan},
        )

        body_by_id = {body.source_section_id: body for body in section_bodies.section_bodies}
        if tuple(body_by_id) != reportable_ids or len(body_by_id) != len(section_bodies.section_bodies):
            raise ReportMaterializationError(
                "section bodies must represent each reportable source section exactly once in source order"
            )

        lines: list[str] = [f"# {paper.title}"]
        if paper.pdf_visual_extraction_status in {"partial", "failed"}:
            lines.extend((
                "",
                "Keterbatasan visual: sebagian visual dari PDF asli tidak dapat diekstrak; laporan tetap menggunakan teks dan tabel yang tervalidasi.",
            ))
        emitted_visual_ids: list[str] = []
        for planned_section in structure_plan.report_sections:
            source_section = reportable_by_id[planned_section.source_section_id]
            body = body_by_id[source_section.section_id]
            lines.extend(("", "#" * source_section.heading_level + " " + source_section.heading))
            expected_visual_ids = tuple(
                placement.visual_id for placement in planned_section.visual_placements
            )
            lead_by_visual_id = {lead.visual_id: lead for lead in body.visual_leads}
            if tuple(lead_by_visual_id) != expected_visual_ids or len(lead_by_visual_id) != len(body.visual_leads):
                raise ReportMaterializationError(
                    "visual leads must match the planned visual placement order exactly"
                )
            if source_section.kind == "container_only":
                if body.prose_indonesian.strip() or body.visual_leads:
                    raise ReportMaterializationError(
                        "container_only source sections must not generate prose or visual leads"
                    )
                continue
            if not body.prose_indonesian.strip():
                raise ReportMaterializationError(
                    "content_section source sections require Indonesian prose"
                )
            lines.extend(("", body.prose_indonesian.strip()))
            for visual_id in expected_visual_ids:
                if visual_id not in visual_by_id:
                    raise ReportMaterializationError("planned visual is absent from the source manifest")
                lines.extend(("", lead_by_visual_id[visual_id].lead_indonesian.strip(), visual_marker(visual_id)))
                emitted_visual_ids.append(visual_id)

        return CanonicalMarkdownReport(
            pipeline_version=paper.pipeline_version,
            markdown_content="\n".join(lines).strip() + "\n",
            source_section_ids=reportable_ids,
            visual_ids=tuple(emitted_visual_ids),
        )

    @staticmethod
    def _validate_content_plan(
        content_plan: ContentPlanOutput,
        reportable_ids: set[str],
        visual_ids: set[str],
    ) -> None:
        """Memvalidasi rencana konten sebelum materialisasi laporan dan visual."""
        if any(
            section_id not in reportable_ids
            for finding in content_plan.key_findings
            for section_id in finding.source_section_ids
        ):
            raise ReportMaterializationError("content plan references an excluded or unknown source section")
        if any(item.visual_id not in visual_ids for item in content_plan.visual_plan):
            raise ReportMaterializationError("content plan references an unknown source visual")

    @staticmethod
    def _validate_structure_plan(
        structure_plan: StructurePlanOutput,
        reportable_ids: tuple[str, ...],
        reportable_by_id: dict[str, object],
        finding_ids: set[str],
        planned_visual_ids: set[str],
    ) -> None:
        """Memvalidasi struktur bagian dan referensi visual sebelum laporan dirender."""
        structure_ids = tuple(section.source_section_id for section in structure_plan.report_sections)
        if structure_ids != reportable_ids:
            raise ReportMaterializationError(
                "structure plan must represent each reportable source section once in source order"
            )
        for planned_section in structure_plan.report_sections:
            source_section = reportable_by_id[planned_section.source_section_id]
            source_heading = getattr(source_section, "heading")
            source_level = getattr(source_section, "heading_level")
            source_kind = getattr(source_section, "kind")
            if (
                planned_section.heading != source_heading
                or planned_section.heading_level != source_level
                or planned_section.section_kind != source_kind
            ):
                raise ReportMaterializationError(
                    "structure plan must preserve exact source heading, level, and section kind"
                )
            if any(point_id not in finding_ids for point_id in planned_section.key_point_ids):
                raise ReportMaterializationError("structure plan references an unknown content-plan finding")
            if any(
                placement.visual_id not in planned_visual_ids
                for placement in planned_section.visual_placements
            ):
                raise ReportMaterializationError(
                    "structure plan may place only visuals selected by the content plan"
                )


__all__ = [
    "CanonicalMarkdownReport",
    "HtmlReportMaterializer",
    "ReportMaterializationError",
    "VISUAL_MARKER_PREFIX",
    "VISUAL_MARKER_SUFFIX",
    "visual_marker",
]
