"""Parser dan pembangun ulang Markdown Format 09 (Telaah Kritis)."""

from __future__ import annotations

import json
import re
from typing import Sequence

from compute_worker.service.report_formats.critical_review import (
    AUTHOR_LIMITS_HEADING,
    CriticalReviewFormatGateError,
    NOT_STATED,
    OPEN_QUESTIONS_HEADING,
    ParsedReview,
    ParsedReviewRow,
    READER_NOTES_HEADING,
    ReviewAnswer,
    ReviewClaim,
    ReviewSections,
    RUBRIC_CODES,
    TABLE_HEADER,
    VERDICT_HEADING,
    reason_with_rubric_codes,
    score_cell,
)


def _split_table_row(line: str) -> list[str]:
    """Memecah baris tabel Markdown menjadi sel sesuai aturan parser format."""
    if not line.startswith("|") or not line.endswith("|"):
        raise CriticalReviewFormatGateError(f"baris tabel tidak valid: {line}")
    return [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", line[1:-1])]


def _bullets(lines: Sequence[str]) -> list[str]:
    """Membaca daftar bullet dari satu bagian keluaran telaah kritis."""
    items: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("- "):
            items.append(stripped[2:].strip())
        elif stripped and re.match(r"^\d+[.)]\s+", stripped):
            items.append(re.sub(r"^\d+[.)]\s+", "", stripped))
    return items


def parse_review_markdown(text: str) -> ParsedReview:
    """Memecah fixed_output V kembali menjadi tabel klaim dan empat seksi."""

    rows: list[ParsedReviewRow] = []
    blocks: dict[str, list[str]] = {
        AUTHOR_LIMITS_HEADING: [],
        READER_NOTES_HEADING: [],
        OPEN_QUESTIONS_HEADING: [],
        VERDICT_HEADING: [],
    }
    current_heading = ""
    for raw_line in text.strip().splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("###"):
            current_heading = stripped
            continue
        if current_heading in blocks:
            blocks[current_heading].append(raw_line)
            continue
        if stripped.startswith("|"):
            if stripped == TABLE_HEADER or set(stripped) <= set("|-: "):
                continue
            cells = _split_table_row(stripped)
            if len(cells) != 10:
                raise CriticalReviewFormatGateError(f"baris tabel telaah harus 10 sel: {stripped}")
            rows.append(
                ParsedReviewRow(
                    claim=cells[0],
                    evidence=cells[1],
                    answers=tuple(cells[2:8]),
                    score=cells[8],
                    reason=cells[9],
                )
            )
    if not rows:
        raise CriticalReviewFormatGateError("fixed_output tidak memuat tabel klaim")
    verdict_lines = [line.strip() for line in blocks[VERDICT_HEADING] if line.strip()]
    if not verdict_lines:
        raise CriticalReviewFormatGateError("fixed_output tidak memuat seksi Verdict")
    return ParsedReview(
        rows=tuple(rows),
        author_limits=tuple(_bullets(blocks[AUTHOR_LIMITS_HEADING])),
        reader_notes=tuple(_bullets(blocks[READER_NOTES_HEADING])),
        open_questions=tuple(_bullets(blocks[OPEN_QUESTIONS_HEADING])),
        verdict=" ".join(verdict_lines),
    )


def build_table_text(claims: Sequence[ReviewClaim], answers: Sequence[ReviewAnswer]) -> str:
    """Menyusun teks tabel klaim dan skor untuk masukan tahap seksi."""

    ordered = sorted(answers, key=lambda answer: answer.claim_index)
    rows = []
    for answer in ordered:
        claim = claims[answer.claim_index - 1]
        rows.append(
            {
                "claim": claim.claim,
                "evidence": claim.evidence,
                "answers": dict(zip(RUBRIC_CODES, answer.answers)),
                "score": score_cell(answer.answers),
                "reason": reason_with_rubric_codes(answer.answers, answer.reason),
            }
        )
    return json.dumps({"table": rows}, ensure_ascii=False, indent=2)


def rebuild_review(
    parsed: ParsedReview, explanations: Sequence[str]
) -> tuple[list[ReviewClaim], list[ReviewAnswer], ReviewSections]:
    """Membangun ulang struktur telaah dari hasil parsing fixed_output V."""

    claims = [
        ReviewClaim(
            claim=row.claim,
            evidence=row.evidence,
            explanation=explanations[index] if index < len(explanations) else NOT_STATED,
        )
        for index, row in enumerate(parsed.rows)
    ]
    answers = [
        ReviewAnswer(claim_index=index + 1, answers=row.answers, reason=row.reason)
        for index, row in enumerate(parsed.rows)
    ]
    sections = ReviewSections(
        author_limits=parsed.author_limits,
        reader_notes=parsed.reader_notes,
        open_questions=parsed.open_questions,
        verdict=parsed.verdict,
    )
    return claims, answers, sections
