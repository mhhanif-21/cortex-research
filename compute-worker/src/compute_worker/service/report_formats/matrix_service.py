"""Orkestrasi produksi Format Aspect Matrix: aspek, catatan, dan verifikasi V."""

from __future__ import annotations

from typing import Any

from contracts.report_formats import REPORT_FORMAT_GRAPH_VERSIONS
from compute_worker.service.report_formats.artifacts import FormatArtifacts
from compute_worker.service.report_formats.invoke import invoke_format_stage
from compute_worker.service.report_formats.matrix import (
    PIPELINE_VERSION,
    MatrixFormatGateError,
    aspects_prompt,
    matrix_findings,
    note_prompt,
    parse_aspect_lines,
    parse_matrix_markdown,
    render_matrix_markdown,
    validate_aspect_lines,
    validate_note,
)
from compute_worker.service.report_formats.verification import (
    issues_are_clean,
    validate_verification,
    verification_prompt,
)

GRAPH_VERSION = REPORT_FORMAT_GRAPH_VERSIONS[PIPELINE_VERSION]
MATRIX_VERIFICATION_HINT = (
    "Keep the table with 19 aspects in the exact order plus the final 'Catatan saya' row."
)


async def generate_matrix(*, provider: Any, paper_text: str) -> FormatArtifacts:
    """Menjalankan tiga panggilan logis Format Aspect Matrix dan gate-nya."""

    models: dict[str, str] = {}
    stage_payloads: dict[str, Any] = {}

    aspects_result = await invoke_format_stage(
        provider=provider,
        stage="format_aspect_lines",
        pipeline_version=PIPELINE_VERSION,
        prompt_id="report-aspect-lines",
        prompt=aspects_prompt(paper_text),
        validator=validate_aspect_lines,
    )
    models["format_aspect_lines"] = aspects_result.effective_model
    lines = list(aspects_result.payload["lines"])
    rows = parse_aspect_lines(lines)
    stage_payloads["aspects"] = {"lines": lines}

    note_result = await invoke_format_stage(
        provider=provider,
        stage="format_note",
        pipeline_version=PIPELINE_VERSION,
        prompt_id="report-matrix-note",
        prompt=note_prompt(lines, paper_text),
        validator=validate_note,
    )
    models["format_note"] = note_result.effective_model
    note = note_result.payload["note"]
    stage_payloads["note"] = {"note": note}

    verify_result = await invoke_format_stage(
        provider=provider,
        stage="format_verify",
        pipeline_version=PIPELINE_VERSION,
        prompt_id="report-format-verification",
        prompt=verification_prompt(
            source_text=paper_text,
            output_markdown=render_matrix_markdown(rows, note),
            format_hint=MATRIX_VERIFICATION_HINT,
        ),
        validator=validate_verification,
    )
    models["format_verify"] = verify_result.effective_model
    issues = [str(issue) for issue in verify_result.payload["issues"]]
    if issues_are_clean(issues):
        parsed_rows, parsed_note = rows, note
    else:
        parsed_rows, parsed_note = parse_matrix_markdown(verify_result.payload["fixed_output"])

    gate = matrix_findings(parsed_rows, parsed_note, paper_text)
    if not gate["passed"]:
        raise MatrixFormatGateError(
            "Format Aspect Matrix gagal gate: "
            f"{len(gate['findings'])} temuan struktur, "
            f"{len(gate['number_findings'])} angka asing"
        )

    return FormatArtifacts(
        pipeline_version=PIPELINE_VERSION,
        graph_version=GRAPH_VERSION,
        final_markdown=render_matrix_markdown(parsed_rows, parsed_note),
        gate=gate,
        stage_payloads=stage_payloads,
        models=models,
        logical_calls=len(models),
        verification_issues=tuple(issues),
    )


__all__ = [
    "GRAPH_VERSION",
    "MATRIX_VERIFICATION_HINT",
    "generate_matrix",
]
