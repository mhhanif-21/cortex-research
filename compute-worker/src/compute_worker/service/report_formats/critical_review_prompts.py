"""Prompt Format 09 (Telaah Kritis) untuk seluruh tahap LLM.

Modul ini memisahkan template panjang dari modul kontrak agar setiap file tetap
di bawah batas baris dan mudah diuji secara terpisah.
"""

from __future__ import annotations

import json
from typing import Any, Sequence

from compute_worker.service.report_formats.critical_review import (
    ANSWERS_SCHEMA,
    CLAIMS_SCHEMA,
    RUBRIC_CODES,
    RUBRIC_QUESTIONS,
    SECTIONS_SCHEMA,
    ReviewClaim,
)
from compute_worker.service.report_formats.paper_text import format_system_instruction

CLAIMS_TEMPLATE = """From the PAPER TEXT list up to 8 main claims the authors make.
Separate empirical claims (what was measured) from explanation claims (why it happened).
Write claim, evidence, and explanation in Indonesian (keep numbers, model names, dataset names, and metric names exactly as written).
Return JSON with exactly one key "claims": each item has "claim", "evidence" (numbers and where), and "explanation" (the authors' own explanation or "NOT STATED").
Use only the PAPER TEXT.

PAPER TEXT:
{{PAPER_TEXT}}"""

ANSWERS_TEMPLATE = """For each CLAIM answer the six RUBRIC questions with exactly one of: YES, NO, NOT STATED, N/A.
{rubric}
Rules:
- N/A is allowed only for R6 and only when the claim has no explanation ("explanation": "NOT STATED").
- "reason" is one sentence in Indonesian naming which rubric items drove the score.
Return JSON with exactly one key "answers": one item per claim, in order, each with "claim_index" (starting at 1), "r1" to "r6", and "reason".

CLAIMS:
{{CLAIMS}}

PAPER TEXT:
{{PAPER_TEXT}}"""

SECTIONS_TEMPLATE = """Write four sections using only the PAPER TEXT and the rubric TABLE.
1) "author_limits": the limits the authors state, copied from the PAPER TEXT (at least one item; write "NOT STATED" if none).
2) "reader_notes": up to 5 items, each starting with [MY NOTE] and naming the rubric item and the fact that supports it (for example "R2: NOT STATED; only one run reported"). Never criticise something the PAPER TEXT does not show.
3) "open_questions": up to 4 questions that follow from the limits above; each must end with "?".
4) "verdict": exactly 3 sentences, each starting with [MY NOTE].
Write all four sections in Indonesian (keep technical terms and numbers exactly as written).
Return JSON with exactly those four keys.

TABLE:
{{TABLE}}

PAPER TEXT:
{{PAPER_TEXT}}"""


def _rubric_block() -> str:
    return "\n".join(f"{code}: {question}" for code, question in zip(RUBRIC_CODES, RUBRIC_QUESTIONS))


def claims_prompt(paper_text: str) -> tuple[str, str, dict[str, Any]]:
    """Membangun request Langkah 1 Format 09 (klaim dan bukti)."""

    user_content = CLAIMS_TEMPLATE.replace("{{PAPER_TEXT}}", paper_text.strip())
    return format_system_instruction(), user_content, CLAIMS_SCHEMA


def answers_prompt(*, claims: Sequence[ReviewClaim], paper_text: str) -> tuple[str, str, dict[str, Any]]:
    """Membangun request Langkah 2 Format 09 (jawaban rubrik R1-R6)."""

    serialized = json.dumps({"claims": [claim.__dict__ for claim in claims]}, ensure_ascii=False, indent=2)
    user_content = (
        ANSWERS_TEMPLATE.replace("{rubric}", _rubric_block())
        .replace("{{CLAIMS}}", serialized)
        .replace("{{PAPER_TEXT}}", paper_text.strip())
    )
    return format_system_instruction(), user_content, ANSWERS_SCHEMA


def sections_prompt(*, table: str, paper_text: str) -> tuple[str, str, dict[str, Any]]:
    """Membangun request Langkah 3 Format 09 (seksi telaah)."""

    user_content = SECTIONS_TEMPLATE.replace("{{TABLE}}", table.strip()).replace(
        "{{PAPER_TEXT}}", paper_text.strip()
    )
    return format_system_instruction(), user_content, SECTIONS_SCHEMA
