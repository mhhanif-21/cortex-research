"""Kontrak, validator, renderer, dan parser Format 09 (Telaah Kritis).

Format ini menilai klaim paper dengan rubrik tetap R1-R6 dan menulis telaah
terstruktur sesuai docs/other-format/09_telaah_kritis.md.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping, Sequence

from compute_worker.service.report_formats.errors import (
    ReportFormatError,
    SchemaValidationError,
)
from compute_worker.service.report_formats.schema import schema_array, schema_object

PIPELINE_VERSION = "critical_review_v1"
FORMAT_ID = PIPELINE_VERSION
FORMAT_NAME = "Critical Review"
FORMAT_VERSION = "report-format-critical-review@1.0"

RUBRIC_CODES: tuple[str, ...] = ("R1", "R2", "R3", "R4", "R5", "R6")
RUBRIC_QUESTIONS: tuple[str, ...] = (
    "Apakah jumlah soal/trace yang diuji lebih dari 1000?",
    "Apakah ada pengulangan percobaan atau uji statistik?",
    "Apakah baseline terkuat yang relevan dijalankan di pengaturan yang sama?",
    "Apakah ada ablasi atau perbandingan terkontrol yang relevan dengan klaim?",
    "Apakah diuji pada lebih dari satu keluarga model dan lebih dari satu dataset?",
    "Jika klaim berisi penjelasan mengapa: apakah penjelasan itu diuji langsung?",
)
ANSWER_OPTIONS: tuple[str, ...] = ("YES", "NO", "NOT STATED", "N/A")
STRONG_THRESHOLD = 75
MODERATE_THRESHOLD = 40
MAX_CLAIMS = 8
MAX_READER_NOTES = 5
MAX_OPEN_QUESTIONS = 4
VERDICT_SENTENCES = 3
NOT_STATED = "NOT STATED"
MY_NOTE_PREFIX = "[MY NOTE]"
RUBRIC_CODE_RE = re.compile(r"\bR[1-6]\b")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
TABLE_HEADING = "### Tabel klaim dan skor"
AUTHOR_LIMITS_HEADING = "### Batas menurut penulis"
READER_NOTES_HEADING = "### Catatan pembaca"
OPEN_QUESTIONS_HEADING = "### Pertanyaan terbuka"
VERDICT_HEADING = "### Verdict"
TABLE_HEADER = "| Klaim | Bukti | R1 | R2 | R3 | R4 | R5 | R6 | Skor | Alasan |"
TABLE_SEPARATOR = "|" + "---|" * 10


class CriticalReviewFormatGateError(ReportFormatError):
    """Error gate akhir ketika Format 09 melanggar struktur atau angka FACT SHEET."""


@dataclass(frozen=True)
class ReviewClaim:
    """Satu klaim paper beserta bukti dan penjelasan penulisnya."""

    claim: str
    evidence: str
    explanation: str


@dataclass(frozen=True)
class ReviewAnswer:
    """Jawaban rubrik R1-R6 untuk satu klaim beserta alasannya."""

    claim_index: int
    answers: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class ReviewSections:
    """Empat seksi telaah: batas, catatan, pertanyaan, dan verdict."""

    author_limits: tuple[str, ...]
    reader_notes: tuple[str, ...]
    open_questions: tuple[str, ...]
    verdict: str


@dataclass(frozen=True)
class ParsedReviewRow:
    """Satu baris tabel telaah hasil parsing Markdown final."""

    claim: str
    evidence: str
    answers: tuple[str, ...]
    score: str
    reason: str


@dataclass(frozen=True)
class ParsedReview:
    """Hasil parsing Markdown telaah: tabel klaim dan empat seksi."""

    rows: tuple[ParsedReviewRow, ...]
    author_limits: tuple[str, ...]
    reader_notes: tuple[str, ...]
    open_questions: tuple[str, ...]
    verdict: str


CLAIMS_SCHEMA = schema_object(
    {
        "claims": schema_array(
            schema_object(
                {
                    "claim": {"type": "STRING"},
                    "evidence": {"type": "STRING"},
                    "explanation": {"type": "STRING"},
                },
                ["claim", "evidence", "explanation"],
            )
        )
    },
    ["claims"],
)
ANSWER_ITEM_SCHEMA = schema_object(
    {
        "claim_index": {"type": "INTEGER"},
        "r1": {"type": "STRING"},
        "r2": {"type": "STRING"},
        "r3": {"type": "STRING"},
        "r4": {"type": "STRING"},
        "r5": {"type": "STRING"},
        "r6": {"type": "STRING"},
        "reason": {"type": "STRING"},
    },
    ["claim_index", "r1", "r2", "r3", "r4", "r5", "r6", "reason"],
)
ANSWERS_SCHEMA = schema_object({"answers": schema_array(ANSWER_ITEM_SCHEMA)}, ["answers"])
SECTIONS_SCHEMA = schema_object(
    {
        "author_limits": schema_array({"type": "STRING"}),
        "reader_notes": schema_array({"type": "STRING"}),
        "open_questions": schema_array({"type": "STRING"}),
        "verdict": {"type": "STRING"},
    },
    ["author_limits", "reader_notes", "open_questions", "verdict"],
)


def _require_mapping(payload: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(payload, Mapping):
        raise SchemaValidationError(f"{label} harus berupa object JSON")
    return payload


def _require_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SchemaValidationError(f"{label} harus string tidak kosong")
    return " ".join(value.split())


def validate_claims(payload: Any) -> dict[str, Any]:
    """Memvalidasi daftar klaim beserta bukti dan penjelasan penulisnya."""

    source = _require_mapping(payload, "klaim Format 09")
    claims = source.get("claims")
    if not isinstance(claims, list) or not 1 <= len(claims) <= MAX_CLAIMS:
        raise SchemaValidationError(f"klaim Format 09 harus memuat 1-{MAX_CLAIMS} butir")
    normalized: list[dict[str, str]] = []
    for index, item in enumerate(claims, start=1):
        entry = _require_mapping(item, f"klaim {index}")
        normalized.append(
            {
                "claim": _require_text(entry.get("claim"), f"klaim {index} claim"),
                "evidence": _require_text(entry.get("evidence"), f"klaim {index} evidence"),
                "explanation": _require_text(entry.get("explanation"), f"klaim {index} explanation"),
            }
        )
    return {"claims": normalized}


def validate_answers(payload: Any) -> dict[str, Any]:
    """Memvalidasi jawaban rubrik R1-R6 untuk setiap klaim."""

    source = _require_mapping(payload, "jawaban rubrik Format 09")
    answers = source.get("answers")
    if not isinstance(answers, list) or not 1 <= len(answers) <= MAX_CLAIMS:
        raise SchemaValidationError(f"jawaban rubrik harus memuat 1-{MAX_CLAIMS} butir")
    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(answers, start=1):
        entry = _require_mapping(item, f"jawaban {index}")
        claim_index = entry.get("claim_index")
        if not isinstance(claim_index, int) or claim_index < 1:
            raise SchemaValidationError(f"jawaban {index} claim_index harus bilangan bulat positif")
        values: list[str] = []
        for code in RUBRIC_CODES:
            value = _require_text(entry.get(code.lower()), f"jawaban {index} {code}").upper()
            if value not in ANSWER_OPTIONS:
                raise SchemaValidationError(f"jawaban {index} {code} harus salah satu {ANSWER_OPTIONS}")
            values.append(value)
        normalized.append(
            {
                "claim_index": claim_index,
                "answers": values,
                "reason": _require_text(entry.get("reason"), f"jawaban {index} reason"),
            }
        )
    return {"answers": normalized}


def validate_sections(payload: Any) -> dict[str, Any]:
    """Memvalidasi empat seksi telaah beserta batas jumlah butirnya."""

    source = _require_mapping(payload, "seksi Format 09")
    author_limits = _require_text_list(source.get("author_limits"), "author_limits", 1, MAX_CLAIMS)
    reader_notes = _require_text_list(source.get("reader_notes"), "reader_notes", 1, MAX_READER_NOTES)
    open_questions = _require_text_list(source.get("open_questions"), "open_questions", 1, MAX_OPEN_QUESTIONS)
    verdict = _require_text(source.get("verdict"), "verdict")
    return {
        "author_limits": author_limits,
        "reader_notes": reader_notes,
        "open_questions": open_questions,
        "verdict": verdict,
    }


def _require_text_list(value: Any, label: str, minimum: int, maximum: int) -> list[str]:
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise SchemaValidationError(f"{label} harus memuat {minimum}-{maximum} butir")
    return [_require_text(item, f"{label} butir") for item in value]


def score_answers(answers: Sequence[str]) -> tuple[int, str]:
    """Menghitung skor rubrik dan labelnya dari jawaban yang berlaku."""

    applicable = [value for value in answers if value != "N/A"]
    if not applicable:
        return 0, "Lemah"
    yes_count = sum(value == "YES" for value in applicable)
    percentage = round(yes_count * 100 / len(applicable))
    if percentage >= STRONG_THRESHOLD:
        return percentage, "Kuat"
    if percentage >= MODERATE_THRESHOLD:
        return percentage, "Sedang"
    return percentage, "Lemah"


def score_cell(answers: Sequence[str]) -> str:
    """Membentuk teks sel Skor sesuai contoh Format 09."""

    percentage, label = score_answers(answers)
    return f"{label} ({percentage}%)"


def answer_index_findings(claims: Sequence[ReviewClaim], answers: Sequence[ReviewAnswer]) -> list[dict[str, str]]:
    """Mendeteksi ketidaksesuaian jumlah, indeks, dan aturan R6 pada jawaban."""

    findings: list[dict[str, str]] = []
    if len(answers) != len(claims):
        findings.append(
            {"location": "answers", "kind": "count", "detail": f"{len(answers)} jawaban untuk {len(claims)} klaim"}
        )
        return findings
    seen: set[int] = set()
    for answer in answers:
        if answer.claim_index in seen or not 1 <= answer.claim_index <= len(claims):
            findings.append(
                {"location": f"klaim {answer.claim_index}", "kind": "index", "detail": "indeks klaim tidak valid"}
            )
            continue
        seen.add(answer.claim_index)
        explanation = claims[answer.claim_index - 1].explanation.upper()
        r6_value = answer.answers[5]
        has_explanation = explanation != NOT_STATED
        if has_explanation and r6_value == "N/A":
            findings.append(
                {
                    "location": f"klaim {answer.claim_index}",
                    "kind": "r6",
                    "detail": "R6 tidak boleh N/A karena klaim memuat penjelasan",
                }
            )
        if not has_explanation and r6_value != "N/A":
            findings.append(
                {
                    "location": f"klaim {answer.claim_index}",
                    "kind": "r6",
                    "detail": "R6 harus N/A karena klaim tanpa penjelasan",
                }
            )
    if len(seen) != len(claims):
        findings.append({"location": "answers", "kind": "index", "detail": "ada indeks klaim yang hilang"})
    return findings


def _escape_cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def reason_with_rubric_codes(answers: Sequence[str], reason: str) -> str:
    """Menambahkan kode rubrik penentu skor bila alasan model belum menyebutnya."""

    if RUBRIC_CODE_RE.search(reason):
        return reason
    decisive = [code for code, value in zip(RUBRIC_CODES, answers) if value == "YES"]
    if not decisive:
        decisive = [code for code, value in zip(RUBRIC_CODES, answers) if value in ("NO", NOT_STATED)]
    return f"{', '.join(decisive)}: {reason}"


def render_review_markdown(
    claims: Sequence[ReviewClaim],
    answers: Sequence[ReviewAnswer],
    sections: ReviewSections,
) -> str:
    """Menyusun Markdown final Format 09 secara deterministik."""

    lines = [TABLE_HEADING, TABLE_HEADER, TABLE_SEPARATOR]
    ordered = sorted(answers, key=lambda answer: answer.claim_index)
    for answer in ordered:
        claim = claims[answer.claim_index - 1]
        cells = [
            _escape_cell(claim.claim),
            _escape_cell(claim.evidence),
            *answer.answers,
            _escape_cell(score_cell(answer.answers)),
            _escape_cell(reason_with_rubric_codes(answer.answers, answer.reason)),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    blocks = [
        "\n".join(lines),
        "\n".join([AUTHOR_LIMITS_HEADING, *(f"- {_escape_cell(item)}" for item in sections.author_limits)]),
        "\n".join([READER_NOTES_HEADING, *(f"- {_escape_cell(item)}" for item in sections.reader_notes)]),
        "\n".join(
            [OPEN_QUESTIONS_HEADING, *(f"{index}. {_escape_cell(item)}" for index, item in enumerate(sections.open_questions, start=1))]
        ),
        "\n".join([VERDICT_HEADING, sections.verdict.strip()]),
    ]
    return "\n\n".join(blocks).rstrip() + "\n"
