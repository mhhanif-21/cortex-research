"""Aturan deterministik quality gate untuk konten markdown report."""

from __future__ import annotations

import re

from contracts.report_schemas import QualityFinding

from compute_worker.service.report_quality_gate_models import (
    FindingCategory,
    FindingSeverity,
)


_UNSAFE_MARKDOWN_PATTERNS = (
    (re.compile(r"<\s*(script|style|iframe|object|embed)\b", re.IGNORECASE), "unsafe HTML tag"),
    (re.compile(r"\bon[a-z]+\s*=", re.IGNORECASE), "HTML event handler"),
    (re.compile(r"\b(?:javascript|vbscript|data):", re.IGNORECASE), "active URI scheme"),
)
_MARKDOWN_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+[^)]*)?\)")
_FIGURE_ID_RE = re.compile(r"\bfigure-[A-Za-z0-9._-]+\b")
_CODE_HOST_MARKERS = ("github.com/", "gitlab.com/", "bitbucket.org/", "codeberg.org/")
_MARKDOWN_HEADING_RE = re.compile(
    r"(?im)^\s{0,3}#{1,6}\s+(?P<title>[^\n]+?)\s*#*\s*$"
)
_NO_COMPARATOR_RE = re.compile(
    r"(?i)\b(?:tidak\s+(?:ada|tersedia|ditemukan)|belum\s+tersedia)\s+"
    r"(?:paper\s+)?(?:pembanding|komparator)|\bno\s+(?:comparator|comparison)\b"
)
_MANDATORY_SECTION_ALIASES = {
    "executive_summary": ("ringkasan eksekutif", "executive summary"),
    "context_and_motivation": (
        "konteks dan motivasi",
        "context and motivation",
        "background and motivation",
    ),
    "contribution_content": (
        "isi kontribusi",
        "kontribusi utama",
        "main contribution",
        "contribution content",
    ),
    "related_work_comparison": (
        "perbandingan paper sejenis",
        "perbandingan dengan paper sejenis",
        "perbandingan paper",
        "related work comparison",
        "comparison with related work",
    ),
    "closing_notes": (
        "catatan penutup",
        "closing notes",
        "conclusion and limitations",
    ),
}


def _finding(
    *,
    code: str,
    category: FindingCategory,
    target_path: str,
    reason: str,
    required_action: str,
    severity: FindingSeverity = FindingSeverity.ERROR,
    repairable: bool = False,
    hard_block: bool = False,
) -> QualityFinding:
    """Build one stable, serializable finding for logs and audit output."""
    return QualityFinding(
        finding_id=f"{code.lower()}:{target_path}",
        code=code,
        severity=severity.value,
        category=category.value,
        target_path=target_path,
        reason=reason,
        required_action=required_action,
        repairable=repairable,
        hard_block=hard_block,
    )


def _normalize_heading(title: str) -> str:
    """Normalize numbered/markdown headings without interpreting body text."""

    title = re.sub(r"^[\s\d.)-]+", "", title)
    return re.sub(r"[^a-z0-9]+", " ", title.casefold()).strip()


def mandatory_section_findings(
    markdown_content: str, *, comparator_available: bool
) -> list[QualityFinding]:
    """Return deterministic AID-005 findings for the report information architecture."""

    headings = list(_MARKDOWN_HEADING_RE.finditer(markdown_content))
    sections: dict[str, str] = {}
    for index, match in enumerate(headings):
        normalized_title = _normalize_heading(match.group("title"))
        section_id = next(
            (
                candidate_id
                for candidate_id, aliases in _MANDATORY_SECTION_ALIASES.items()
                if normalized_title in aliases
            ),
            None,
        )
        if section_id is None:
            continue
        body_start = match.end()
        body_end = (
            headings[index + 1].start()
            if index + 1 < len(headings)
            else len(markdown_content)
        )
        sections.setdefault(section_id, markdown_content[body_start:body_end].strip())

    findings: list[QualityFinding] = []
    for section_id in (
        "executive_summary",
        "context_and_motivation",
        "contribution_content",
        "closing_notes",
    ):
        body = sections.get(section_id)
        if body is None:
            findings.append(
                _finding(
                    code="REPORT_SECTION_MISSING",
                    category=FindingCategory.SECTION_MAPPING,
                    target_path=f"markdown_content.{section_id}",
                    reason=f"Section wajib {section_id} tidak ditemukan.",
                    required_action="Tambahkan heading canonical/equivalent beserta isi yang grounded.",
                    repairable=True,
                )
            )
        elif not body:
            findings.append(
                _finding(
                    code="REPORT_SECTION_EMPTY",
                    category=FindingCategory.SECTION_MAPPING,
                    target_path=f"markdown_content.{section_id}",
                    reason=f"Section wajib {section_id} tidak memiliki isi.",
                    required_action="Isi section dengan konten grounded yang tidak kosong.",
                    repairable=True,
                )
            )

    comparison_body = sections.get("related_work_comparison")
    if comparator_available:
        if comparison_body is None:
            findings.append(
                _finding(
                    code="REPORT_SECTION_MISSING",
                    category=FindingCategory.SECTION_MAPPING,
                    target_path="markdown_content.related_work_comparison",
                    reason="Section perbandingan paper wajib saat comparator tersedia.",
                    required_action="Tambahkan perbandingan grounded pada heading canonical/equivalent.",
                    repairable=True,
                )
            )
        elif not comparison_body:
            findings.append(
                _finding(
                    code="REPORT_SECTION_EMPTY",
                    category=FindingCategory.SECTION_MAPPING,
                    target_path="markdown_content.related_work_comparison",
                    reason="Section perbandingan paper tidak memiliki isi.",
                    required_action="Isi perbandingan dengan evidence comparator yang tersedia.",
                    repairable=True,
                )
            )
    elif not _NO_COMPARATOR_RE.search(markdown_content):
        findings.append(
            _finding(
                code="REPORT_COMPARATOR_NOTE_MISSING",
                category=FindingCategory.COMPLETENESS,
                target_path="markdown_content.related_work_comparison",
                reason="Run tanpa comparator harus menyatakan kondisi tersebut secara eksplisit.",
                required_action="Tambahkan explicit no-comparator note pada report.",
                repairable=True,
            )
        )
    return findings
