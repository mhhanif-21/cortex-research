"""Gerbang kualitas deterministik untuk pipeline laporan berbasis HTML."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Sequence

from pydantic import ValidationError

from contracts.report_pipeline_v2 import (
    ContentPlanOutput,
    QualityFindingV2,
    QualityResultOutput,
    SectionBodiesOutput,
    StructurePlanOutput,
)
from compute_worker.service.html_paper_normalizer import NormalizedPaper
from compute_worker.service.report_materializer import (
    CanonicalMarkdownReport,
    VISUAL_MARKER_PREFIX,
    VISUAL_MARKER_SUFFIX,
)


_HEADING_PATTERN = re.compile(r"^(#{1,6}) (.+)$")
_MARKER_PATTERN = re.compile(
    r"^" + re.escape(VISUAL_MARKER_PREFIX) + r"([A-Za-z0-9._:-]+)" + re.escape(VISUAL_MARKER_SUFFIX) + r"$"
)


@dataclass(frozen=True)
class V2QualityGateResult:
    """Safe quality output and the only body sections a repair can target."""

    quality: QualityResultOutput
    repairable_section_ids: tuple[str, ...]
    persist_allowed: bool


class V2DeterministicQualityGate:
    """Verify canonical report invariants independently from model outputs."""

    def evaluate(
        self,
        *,
        paper: NormalizedPaper,
        content_plan: ContentPlanOutput,
        structure_plan: StructurePlanOutput,
        section_bodies: SectionBodiesOutput,
        report: CanonicalMarkdownReport,
        evaluator_findings: Sequence[QualityFindingV2] = (),
    ) -> V2QualityGateResult:
        """Menjalankan pemeriksaan kualitas deterministik atas rencana laporan v2."""
        findings: list[QualityFindingV2] = []
        reportable_ids = tuple(section.section_id for section in paper.reportable_outline)
        source_by_id = {section.section_id: section for section in paper.reportable_outline}
        expected_visual_ids = tuple(
            placement.visual_id
            for section in structure_plan.report_sections
            for placement in section.visual_placements
        )

        findings.extend(self._contract_findings(section_bodies, structure_plan))
        findings.extend(self._source_and_plan_findings(
            paper=paper,
            content_plan=content_plan,
            structure_plan=structure_plan,
            reportable_ids=reportable_ids,
            source_by_id=source_by_id,
        ))
        findings.extend(self._canonical_markdown_findings(
            paper=paper,
            report=report,
            expected_section_ids=reportable_ids,
            expected_visual_ids=expected_visual_ids,
        ))
        findings.extend(self._evaluator_target_findings(evaluator_findings, set(reportable_ids)))

        all_findings = [*findings, *evaluator_findings]
        passed = not any(finding.severity == "error" for finding in all_findings)
        quality = QualityResultOutput(
            passed=passed,
            deterministic_findings=findings,
            evaluator_findings=list(evaluator_findings),
            materialized_hash=_hash_markdown(report.markdown_content),
        )
        repairable = tuple(
            dict.fromkeys(
                section_id
                for finding in evaluator_findings
                if finding.severity == "error"
                for section_id in finding.repairable_section_ids
                if section_id in source_by_id
            )
        )
        return V2QualityGateResult(
            quality=quality,
            repairable_section_ids=repairable,
            persist_allowed=passed,
        )

    @staticmethod
    def _contract_findings(
        section_bodies: SectionBodiesOutput,
        structure_plan: StructurePlanOutput | None = None,
    ) -> list[QualityFindingV2]:
        """Revalidate dumped content to catch unsafe ``model_construct`` callers and placeholders."""

        try:
            SectionBodiesOutput.model_validate(section_bodies.model_dump())
        except ValidationError:
            return [_finding(
                code="SECTION_BODY_CONTRACT_INVALID",
                category="schema",
                message="Section bodies failed the canonical writer contract.",
            )]

        findings: list[QualityFindingV2] = []
        body_by_id = {b.source_section_id: b for b in section_bodies.section_bodies}

        if structure_plan is not None:
            for sec in structure_plan.report_sections:
                if sec.section_kind == "content_section":
                    b = body_by_id.get(sec.source_section_id)
                    if not b or len(b.prose_indonesian.strip()) < 20:
                        findings.append(_finding(
                            code="SECTION_PROSE_TOO_SHORT",
                            category="grounding",
                            message=f"Content section '{sec.source_section_id}' has missing or insufficient prose.",
                        ))

        for body in section_bodies.section_bodies:
            prose = body.prose_indonesian.strip()
            if "Bagian ini membahas ringkasan dan analisis mengenai" in prose:
                findings.append(_finding(
                    code="PLACEHOLDER_BOILERPLATE_DETECTED",
                    category="grounding",
                    message=f"Section '{body.source_section_id}' contains detected placeholder boilerplate text.",
                ))
            for lead in body.visual_leads:
                if "menyajikan visualisasi data atau arsitektur yang relevan dengan bagian ini" in lead.lead_indonesian:
                    findings.append(_finding(
                        code="PLACEHOLDER_BOILERPLATE_DETECTED",
                        category="grounding",
                        message=f"Visual lead for '{lead.visual_id}' contains detected placeholder boilerplate text.",
                    ))
        return findings

    @staticmethod
    def _source_and_plan_findings(
        *,
        paper: NormalizedPaper,
        content_plan: ContentPlanOutput,
        structure_plan: StructurePlanOutput,
        reportable_ids: tuple[str, ...],
        source_by_id: dict[str, object],
    ) -> list[QualityFindingV2]:
        """Mencocokkan sumber, rencana dan body laporan untuk menemukan referensi tidak sah."""
        findings: list[QualityFindingV2] = []
        structure_ids = tuple(section.source_section_id for section in structure_plan.report_sections)
        if structure_ids != reportable_ids:
            findings.append(_finding(
                code="SOURCE_SECTION_MAPPING_INVALID",
                category="section_mapping",
                message="Structure plan does not preserve the reportable source order.",
            ))
        finding_ids = {finding.finding_id for finding in content_plan.key_findings}
        visual_ids = {item.visual_id for item in content_plan.visual_plan}
        source_visual_ids = {visual.visual_id for visual in paper.visual_manifest}
        for section in structure_plan.report_sections:
            source = source_by_id.get(section.source_section_id)
            if source is None:
                continue
            if (
                section.heading != getattr(source, "heading")
                or section.heading_level != getattr(source, "heading_level")
                or section.section_kind != getattr(source, "kind")
            ):
                findings.append(_finding(
                    code="SOURCE_HEADING_MUTATED",
                    category="hierarchy",
                    message="A planned heading, level, or kind differs from the normalized source.",
                ))
            if any(point not in finding_ids for point in section.key_point_ids):
                findings.append(_finding(
                    code="CONTENT_PLAN_REFERENCE_UNKNOWN",
                    category="grounding",
                    message="A structure section references an unknown content-plan finding.",
                ))
            if any(
                placement.visual_id not in visual_ids or placement.visual_id not in source_visual_ids
                for placement in section.visual_placements
            ):
                findings.append(_finding(
                    code="VISUAL_PLAN_REFERENCE_UNKNOWN",
                    category="visual",
                    message="A visual placement is not selected by the content plan and source manifest.",
                ))
        if any(
            section_id not in set(reportable_ids)
            for finding in content_plan.key_findings
            for section_id in finding.source_section_ids
        ):
            findings.append(_finding(
                code="CONTENT_PLAN_EXCLUDED_SOURCE",
                category="grounding",
                message="Content plan references an excluded or unknown source section.",
            ))
        return findings

    @staticmethod
    def _canonical_markdown_findings(
        *,
        paper: NormalizedPaper,
        report: CanonicalMarkdownReport,
        expected_section_ids: tuple[str, ...],
        expected_visual_ids: tuple[str, ...],
    ) -> list[QualityFindingV2]:
        """Memeriksa Markdown kanonik terhadap struktur dan ketentuan renderer laporan."""
        findings: list[QualityFindingV2] = []
        lines = report.markdown_content.splitlines()
        headings = [
            (len(match.group(1)), match.group(2))
            for line in lines
            if (match := _HEADING_PATTERN.match(line)) is not None
        ]
        expected_headings = [(1, paper.title)] + [
            (section.heading_level, section.heading) for section in paper.reportable_outline
        ]
        if headings != expected_headings:
            findings.append(_finding(
                code="CANONICAL_HIERARCHY_INVALID",
                category="hierarchy",
                message="Markdown must contain only the exact source H1/H2-H6 hierarchy.",
            ))
        if report.source_section_ids != expected_section_ids:
            findings.append(_finding(
                code="CANONICAL_SECTION_IDS_INVALID",
                category="section_mapping",
                message="Canonical report section lineage differs from the reportable source outline.",
            ))
        marker_ids: list[str] = []
        for line in lines:
            if "<!--" not in line:
                continue
            marker = _MARKER_PATTERN.match(line)
            if marker is None:
                findings.append(_finding(
                    code="VISUAL_MARKER_INVALID",
                    category="visual",
                    message="Canonical report contains an unrecognised visual marker.",
                ))
            else:
                marker_ids.append(marker.group(1))
        if tuple(marker_ids) != expected_visual_ids or report.visual_ids != expected_visual_ids:
            findings.append(_finding(
                code="VISUAL_MARKER_MAPPING_INVALID",
                category="visual",
                message="Visual markers must match the planned source visual order exactly once.",
            ))
        return findings

    @staticmethod
    def _evaluator_target_findings(
        evaluator_findings: Sequence[QualityFindingV2],
        source_section_ids: set[str],
    ) -> list[QualityFindingV2]:
        """Memverifikasi target temuan evaluator mengacu pada bagian atau visual yang tersedia."""
        findings: list[QualityFindingV2] = []
        for finding in evaluator_findings:
            if any(section_id not in source_section_ids for section_id in finding.repairable_section_ids):
                findings.append(_finding(
                    code="EVALUATOR_REPAIR_TARGET_UNKNOWN",
                    category="schema",
                    message="Evaluator supplied a repair target outside the reportable source outline.",
                ))
        return findings


def _finding(*, code: str, category: str, message: str) -> QualityFindingV2:
    """Membangun temuan kualitas deterministik dengan lokasi dan kode pelanggaran."""
    return QualityFindingV2(
        finding_id=f"deterministic:{code.casefold()}",
        code=code,
        severity="error",
        category=category,  # type: ignore[arg-type]
        message=message,
    )


def _hash_markdown(markdown: str) -> str:
    """Menghitung hash isi Markdown untuk identitas artefak laporan."""
    return f"sha256:{hashlib.sha256(markdown.encode('utf-8')).hexdigest()}"


__all__ = ["V2DeterministicQualityGate", "V2QualityGateResult"]
