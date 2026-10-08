"""Pengujian kontrak, skor, parser, dan gate deterministik Format 09 (Telaah Kritis)."""

from __future__ import annotations

import pytest

from compute_worker.service.report_formats.errors import SchemaValidationError
from compute_worker.service.report_formats.critical_review import (
    FORMAT_ID,
    RUBRIC_CODES,
    CriticalReviewFormatGateError,
    ParsedReview,
    ParsedReviewRow,
    ReviewAnswer,
    ReviewClaim,
    ReviewSections,
    answer_index_findings,
    reason_with_rubric_codes,
    render_review_markdown,
    score_answers,
    score_cell,
    validate_answers,
    validate_claims,
    validate_sections,
)
from compute_worker.service.report_formats.critical_review_parsing import (
    build_table_text,
    parse_review_markdown,
    rebuild_review,
)
from compute_worker.service.report_formats.critical_review_verify import (
    build_critical_review_gate,
    review_number_findings,
    review_structural_findings,
)

DEFAULT_REASON = "R3: baseline dijalankan sama; R4: ada ablasi"
DEFAULT_VERDICT = "[MY NOTE] Arah temuan konsisten. [MY NOTE] Bukti terbatas. [MY NOTE] Perlu replikasi."


def _answers(values: tuple[str, ...] = ("YES", "NO", "YES", "YES", "NO", "N/A")) -> ReviewAnswer:
    return ReviewAnswer(claim_index=1, answers=values, reason=DEFAULT_REASON)


def _claims() -> list[ReviewClaim]:
    return [
        ReviewClaim(claim="C1 unggul", evidence="Tabel 2: 83.00", explanation="NOT STATED"),
        ReviewClaim(claim="C2 dua tahap", evidence="Tabel 4: 79.33", explanation="Sebab analisis lebih banyak"),
    ]


def _sections() -> ReviewSections:
    return ReviewSections(
        author_limits=("Tiga prinsip belum mencakup semua keterampilan",),
        reader_notes=("[MY NOTE] R2: NOT STATED; hanya satu run dilaporkan",),
        open_questions=("Apakah hasil bertahan pada keluarga model lain?",),
        verdict=DEFAULT_VERDICT,
    )


def _canonical_inputs() -> tuple[list[ReviewClaim], list[ReviewAnswer], ReviewSections]:
    claims = _claims()
    answers = [
        ReviewAnswer(claim_index=1, answers=("YES", "NO", "YES", "YES", "NO", "N/A"), reason=DEFAULT_REASON),
        ReviewAnswer(
            claim_index=2,
            answers=("NO", "NOT STATED", "YES", "YES", "NO", "NO"),
            reason="R2: NOT STATED; R3: baseline sama",
        ),
    ]
    return claims, answers, _sections()


def test_format_identity_and_score_boundaries() -> None:
    assert FORMAT_ID == "critical_review_v1"
    assert len(RUBRIC_CODES) == 6

    assert score_answers(("YES", "YES", "YES", "YES", "YES", "N/A")) == (100, "Kuat")
    assert score_answers(("YES", "YES", "YES", "NO", "NO", "N/A")) == (60, "Sedang")
    assert score_answers(("YES", "YES", "NO", "NO", "NO", "N/A")) == (40, "Sedang")
    assert score_answers(("YES", "NO", "NO", "NO", "NO", "N/A")) == (20, "Lemah")
    assert score_answers(("YES", "YES", "YES", "NO", "N/A", "N/A")) == (75, "Kuat")
    assert score_answers(("YES", "NO", "NO", "N/A", "N/A", "N/A")) == (33, "Lemah")
    assert score_cell(("YES", "YES", "YES", "NO", "NO", "N/A")) == "Sedang (60%)"


def test_validators_accept_and_reject() -> None:
    validated = validate_claims(
        {"claims": [{"claim": "C1", "evidence": "83.00", "explanation": "NOT STATED"}]}
    )
    assert validated["claims"][0]["claim"] == "C1"
    with pytest.raises(SchemaValidationError, match="1-8"):
        validate_claims({"claims": []})

    valid_answers = {
        "answers": [
            {"claim_index": 1, "r1": "yes", "r2": "NO", "r3": "YES", "r4": "YES", "r5": "NO", "r6": "N/A", "reason": "R3"}
        ]
    }
    normalized = validate_answers(valid_answers)
    assert normalized["answers"][0]["answers"] == ["YES", "NO", "YES", "YES", "NO", "N/A"]
    with pytest.raises(SchemaValidationError, match="R1"):
        validate_answers(
            {
                "answers": [
                    {"claim_index": 1, "r1": "MAYBE", "r2": "NO", "r3": "YES", "r4": "YES", "r5": "NO", "r6": "N/A", "reason": "R3"}
                ]
            }
        )

    sections = {
        "author_limits": ["Batas A"],
        "reader_notes": ["[MY NOTE] R2: NOT STATED"],
        "open_questions": ["Apakah X?"],
        "verdict": DEFAULT_VERDICT,
    }
    assert validate_sections(sections)["author_limits"] == ["Batas A"]
    with pytest.raises(SchemaValidationError, match="1-5"):
        validate_sections({**sections, "reader_notes": [f"catatan {i}" for i in range(6)]})


def test_reason_with_rubric_codes_augments_missing_codes() -> None:
    answers = ("YES", "NO", "YES", "YES", "NO", "N/A")
    assert reason_with_rubric_codes(answers, "baseline sama") == "R1, R3, R4: baseline sama"
    assert reason_with_rubric_codes(answers, "R2: sudah ada kode") == "R2: sudah ada kode"
    weak = ("NO", "NO", "NO", "NO", "NO", "N/A")
    assert reason_with_rubric_codes(weak, "bukti lemah") == "R1, R2, R3, R4, R5: bukti lemah"


def test_answer_index_findings_detect_r6_rules() -> None:
    claims = _claims()
    answers = [
        ReviewAnswer(claim_index=1, answers=("YES", "NO", "YES", "YES", "NO", "N/A"), reason=DEFAULT_REASON),
        ReviewAnswer(
            claim_index=2,
            answers=("NO", "NO", "YES", "YES", "NO", "N/A"),
            reason=DEFAULT_REASON,
        ),
    ]
    findings = answer_index_findings(claims, answers)
    assert findings == [
        {
            "location": "klaim 2",
            "kind": "r6",
            "detail": "R6 tidak boleh N/A karena klaim memuat penjelasan",
        }
    ]

    mismatch = answer_index_findings(claims, answers[:1])
    assert mismatch[0]["kind"] == "count"


def test_render_parse_round_trip_and_errors() -> None:
    claims, answers, sections = _canonical_inputs()
    markdown = render_review_markdown(claims, answers, sections)
    parsed = parse_review_markdown(markdown)
    assert [row.claim for row in parsed.rows] == ["C1 unggul", "C2 dua tahap"]
    assert parsed.rows[0].answers == ("YES", "NO", "YES", "YES", "NO", "N/A")
    assert parsed.rows[0].score == score_cell(answers[0].answers)
    assert parsed.author_limits == sections.author_limits
    assert parsed.reader_notes == sections.reader_notes
    assert parsed.open_questions == sections.open_questions
    assert parsed.verdict == sections.verdict

    with pytest.raises(CriticalReviewFormatGateError, match="tabel klaim"):
        parse_review_markdown("### Verdict\n[MY NOTE] A. [MY NOTE] B. [MY NOTE] C.")
    row_line = "| C1 | 83.00 | YES | NO | YES | YES | NO | N/A | Sedang (40%) | R3: baseline |"
    with pytest.raises(CriticalReviewFormatGateError, match="Verdict"):
        parse_review_markdown(f"| Klaim | Bukti | R1 | R2 | R3 | R4 | R5 | R6 | Skor | Alasan |\n({'|' + '---|' * 10})\n{row_line}")


def test_build_table_text_and_rebuild_review() -> None:
    claims, answers, _ = _canonical_inputs()
    table = build_table_text(claims, answers)
    assert '"score": "Sedang (60%)"' in table
    assert '"R1": "YES"' in table

    parsed = ParsedReview(
        rows=(
            ParsedReviewRow(
                claim="C1 baru",
                evidence="83.00",
                answers=("YES", "YES", "YES", "NO", "NO", "N/A"),
                score="Sedang (60%)",
                reason=DEFAULT_REASON,
            ),
        ),
        author_limits=("Batas",),
        reader_notes=("[MY NOTE] R1: 300 sampel",),
        open_questions=("Apakah X?",),
        verdict=DEFAULT_VERDICT,
    )
    rebuilt_claims, rebuilt_answers, rebuilt_sections = rebuild_review(parsed, ["NOT STATED"])
    assert rebuilt_claims[0].claim == "C1 baru"
    assert rebuilt_answers[0].answers[3] == "NO"
    assert rebuilt_sections.reader_notes == ("[MY NOTE] R1: 300 sampel",)


def test_structural_gate_detects_violations() -> None:
    claims, answers, sections = _canonical_inputs()
    parsed = parse_review_markdown(render_review_markdown(claims, answers, sections))
    assert review_structural_findings(parsed) == []

    bad_row = ParsedReviewRow(
        claim="C1",
        evidence="83.00",
        answers=("YES", "NO", "YES", "YES", "NO", "N/A"),
        score="Lemah (0%)",
        reason="tanpa kode",
    )
    broken = ParsedReview(
        rows=(bad_row,),
        author_limits=(),
        reader_notes=("tanpa penanda",),
        open_questions=("bukan pertanyaan",),
        verdict="[MY NOTE] A. [MY NOTE] B.",
    )
    kinds = {finding["kind"] for finding in review_structural_findings(broken)}
    assert {"score", "reason", "empty", "note_marker", "question", "sentence_count"} <= kinds


def test_number_and_final_gate() -> None:
    claims, answers, sections = _canonical_inputs()
    markdown = render_review_markdown(claims, answers, sections)
    parsed = parse_review_markdown(markdown)
    gate = build_critical_review_gate(parsed, markdown, "hasil Tabel 2 dan Tabel 4: 83.00 dan 79.33")
    assert gate["passed"] is True
    assert gate["scores"] == ["Sedang (60%)", "Lemah (33%)"]

    invented = markdown.replace("83.00", "99.99")
    invented_parsed = parse_review_markdown(invented)
    gate = build_critical_review_gate(invented_parsed, invented, "hasil Tabel 2 dan Tabel 4: 83.00 dan 79.33")
    assert gate["passed"] is False
    assert gate["number_findings"][0]["number"] == "99.99"
    assert review_number_findings("angka 99.99", "83.00") == [
        {"number": "99.99", "detail": "angka tidak ada di FACT SHEET"}
    ]
