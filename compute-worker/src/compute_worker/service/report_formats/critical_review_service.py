"""Orkestrasi produksi Format Critical Review berbasis rubrik R1-R6."""

from __future__ import annotations

from typing import Any

from contracts.report_formats import REPORT_FORMAT_GRAPH_VERSIONS
from compute_worker.service.report_formats.artifacts import FormatArtifacts
from compute_worker.service.report_formats.critical_review import (
    PIPELINE_VERSION,
    CriticalReviewFormatGateError,
    ReviewAnswer,
    ReviewClaim,
    ReviewSections,
    answer_index_findings,
    render_review_markdown,
    validate_answers,
    validate_claims,
    validate_sections,
)
from compute_worker.service.report_formats.critical_review_parsing import (
    build_table_text,
    parse_review_markdown,
    rebuild_review,
)
from compute_worker.service.report_formats.critical_review_prompts import (
    answers_prompt,
    claims_prompt,
    sections_prompt,
)
from compute_worker.service.report_formats.critical_review_verify import (
    build_critical_review_gate,
)
from compute_worker.service.report_formats.invoke import invoke_format_stage
from compute_worker.service.report_formats.verification import (
    issues_are_clean,
    validate_verification,
    verification_prompt,
)

GRAPH_VERSION = REPORT_FORMAT_GRAPH_VERSIONS[PIPELINE_VERSION]
CRITICAL_REVIEW_VERIFICATION_HINT = (
    "Keep the 10-column claim table, the four sections, and every [MY NOTE] marker."
)


def _sections_from_payload(payload: dict[str, Any]) -> ReviewSections:
    """Mengubah payload seksi tervalidasi menjadi objek ReviewSections."""

    return ReviewSections(
        author_limits=tuple(payload["author_limits"]),
        reader_notes=tuple(payload["reader_notes"]),
        open_questions=tuple(payload["open_questions"]),
        verdict=payload["verdict"],
    )


async def generate_critical_review(*, provider: Any, paper_text: str) -> FormatArtifacts:
    """Menjalankan empat panggilan logis Format Critical Review dan gate-nya."""

    models: dict[str, str] = {}
    stage_payloads: dict[str, Any] = {}

    claims_result = await invoke_format_stage(
        provider=provider,
        stage="format_review_claims",
        pipeline_version=PIPELINE_VERSION,
        prompt_id="report-review-claims",
        prompt=claims_prompt(paper_text),
        validator=validate_claims,
    )
    models["format_review_claims"] = claims_result.effective_model
    claims = [ReviewClaim(**item) for item in claims_result.payload["claims"]]
    stage_payloads["claims"] = {"claims": [claim.__dict__ for claim in claims]}

    answers_result = await invoke_format_stage(
        provider=provider,
        stage="format_review_answers",
        pipeline_version=PIPELINE_VERSION,
        prompt_id="report-review-answers",
        prompt=answers_prompt(claims=claims, paper_text=paper_text),
        validator=validate_answers,
    )
    models["format_review_answers"] = answers_result.effective_model
    answers = [
        ReviewAnswer(
            claim_index=item["claim_index"],
            answers=tuple(item["answers"]),
            reason=item["reason"],
        )
        for item in answers_result.payload["answers"]
    ]
    index_findings = answer_index_findings(claims, answers)
    stage_payloads["answers"] = {"answers": answers_result.payload["answers"]}

    sections_result = await invoke_format_stage(
        provider=provider,
        stage="format_review_sections",
        pipeline_version=PIPELINE_VERSION,
        prompt_id="report-review-sections",
        prompt=sections_prompt(table=build_table_text(claims, answers), paper_text=paper_text),
        validator=validate_sections,
    )
    models["format_review_sections"] = sections_result.effective_model
    sections = _sections_from_payload(sections_result.payload)
    stage_payloads["sections"] = sections_result.payload

    verify_result = await invoke_format_stage(
        provider=provider,
        stage="format_verify",
        pipeline_version=PIPELINE_VERSION,
        prompt_id="report-format-verification",
        prompt=verification_prompt(
            source_text=paper_text,
            output_markdown=render_review_markdown(claims, answers, sections),
            format_hint=CRITICAL_REVIEW_VERIFICATION_HINT,
        ),
        validator=validate_verification,
    )
    models["format_verify"] = verify_result.effective_model
    issues = [str(issue) for issue in verify_result.payload["issues"]]
    fixed_output = (
        render_review_markdown(claims, answers, sections)
        if issues_are_clean(issues)
        else verify_result.payload["fixed_output"]
    )
    parsed = parse_review_markdown(fixed_output)
    rebuilt_claims, rebuilt_answers, rebuilt_sections = rebuild_review(
        parsed, [claim.explanation for claim in claims]
    )
    gate = build_critical_review_gate(parsed, fixed_output, paper_text)
    if index_findings:
        gate = {
            **gate,
            "passed": False,
            "findings": [*index_findings, *gate["findings"]],
        }
    if not gate["passed"]:
        raise CriticalReviewFormatGateError(
            "Format Critical Review gagal gate: "
            f"{len(gate['findings'])} temuan struktur, "
            f"{len(gate['number_findings'])} angka asing"
        )

    return FormatArtifacts(
        pipeline_version=PIPELINE_VERSION,
        graph_version=GRAPH_VERSION,
        final_markdown=render_review_markdown(
            rebuilt_claims, rebuilt_answers, rebuilt_sections
        ),
        gate=gate,
        stage_payloads=stage_payloads,
        models=models,
        logical_calls=len(models),
        verification_issues=tuple(issues),
    )


__all__ = [
    "CRITICAL_REVIEW_VERIFICATION_HINT",
    "GRAPH_VERSION",
    "generate_critical_review",
]
