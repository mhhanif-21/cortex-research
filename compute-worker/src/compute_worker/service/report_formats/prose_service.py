"""Orkestrasi produksi Format Prose Summary: outline, prose, dan verifikasi V."""

from __future__ import annotations

from typing import Any

from contracts.report_formats import REPORT_FORMAT_GRAPH_VERSIONS
from compute_worker.service.report_formats.artifacts import FormatArtifacts
from compute_worker.service.report_formats.invoke import invoke_format_stage
from compute_worker.service.report_formats.prose import (
    PIPELINE_VERSION,
    ProseFormatGateError,
    ProseParagraph,
    assemble_markdown,
    outline_prompt,
    parse_prose_markdown,
    prose_findings,
    prose_prompt,
    validate_outline,
    validate_prose,
)
from compute_worker.service.report_formats.verification import (
    issues_are_clean,
    validate_verification,
    verification_prompt,
)

GRAPH_VERSION = REPORT_FORMAT_GRAPH_VERSIONS[PIPELINE_VERSION]
PROSE_VERIFICATION_HINT = (
    "Keep five paragraphs with bold labels in order in Bahasa Indonesia."
)


async def generate_prose(*, provider: Any, paper_text: str) -> FormatArtifacts:
    """Menjalankan tiga panggilan logis Format Prose Summary dan gate deterministiknya."""

    models: dict[str, str] = {}
    stage_payloads: dict[str, Any] = {}

    outline_result = await invoke_format_stage(
        provider=provider,
        stage="format_outline",
        pipeline_version=PIPELINE_VERSION,
        prompt_id="report-prose-outline",
        prompt=outline_prompt(paper_text),
        validator=validate_outline,
    )
    models["format_outline"] = outline_result.effective_model
    outline = outline_result.payload
    stage_payloads["outline"] = outline

    prose_result = await invoke_format_stage(
        provider=provider,
        stage="format_prose",
        pipeline_version=PIPELINE_VERSION,
        prompt_id="report-prose",
        prompt=prose_prompt(outline),
        validator=validate_prose,
    )
    models["format_prose"] = prose_result.effective_model
    paragraphs = [ProseParagraph(**item) for item in prose_result.payload["paragraphs"]]
    stage_payloads["prose"] = prose_result.payload

    pre_verification = assemble_markdown(paragraphs)
    verify_result = await invoke_format_stage(
        provider=provider,
        stage="format_verify",
        pipeline_version=PIPELINE_VERSION,
        prompt_id="report-format-verification",
        prompt=verification_prompt(
            source_text=paper_text,
            output_markdown=pre_verification,
            format_hint=PROSE_VERIFICATION_HINT,
        ),
        validator=validate_verification,
    )
    models["format_verify"] = verify_result.effective_model
    issues = [str(issue) for issue in verify_result.payload["issues"]]
    if not issues_are_clean(issues):
        paragraphs = parse_prose_markdown(verify_result.payload["fixed_output"])

    gate = prose_findings(paragraphs, paper_text)
    if not gate["passed"]:
        raise ProseFormatGateError(
            "Format Prose Summary gagal gate: "
            f"{len(gate['findings'])} temuan struktur, "
            f"{len(gate['number_findings'])} angka asing"
        )

    return FormatArtifacts(
        pipeline_version=PIPELINE_VERSION,
        graph_version=GRAPH_VERSION,
        final_markdown=assemble_markdown(paragraphs),
        gate=gate,
        stage_payloads=stage_payloads,
        models=models,
        logical_calls=len(models),
        verification_issues=tuple(issues),
    )


__all__ = [
    "GRAPH_VERSION",
    "PROSE_VERIFICATION_HINT",
    "generate_prose",
]
