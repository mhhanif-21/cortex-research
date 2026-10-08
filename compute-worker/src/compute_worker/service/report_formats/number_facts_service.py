"""Orkestrasi produksi Format Number Facts tanpa panggilan verifikasi LLM."""

from __future__ import annotations

from typing import Any

from contracts.report_formats import REPORT_FORMAT_GRAPH_VERSIONS
from compute_worker.service.report_formats.artifacts import FormatArtifacts
from compute_worker.service.report_formats.invoke import invoke_format_stage
from compute_worker.service.report_formats.number_facts import (
    PIPELINE_VERSION,
    NumberFactsFormatGateError,
    NumberRow,
    NumberSection,
    assemble_markdown,
    inject_missing_rows,
    validate_rows,
    validate_rules,
    validate_sections,
)
from compute_worker.service.report_formats.number_facts_prompts import (
    rows_prompt,
    rules_prompt,
    sections_prompt,
)
from compute_worker.service.report_formats.number_facts_verify import build_number_facts_gate

GRAPH_VERSION = REPORT_FORMAT_GRAPH_VERSIONS[PIPELINE_VERSION]


def _rows_from_payload(payload: dict[str, Any]) -> list[NumberRow]:
    """Mengubah payload baris tervalidasi menjadi objek NumberRow."""

    return [NumberRow(**item) for item in payload["rows"]]


def _sections_from_payload(payload: dict[str, Any]) -> list[NumberSection]:
    """Mengubah payload bagian tervalidasi menjadi objek NumberSection."""

    return [
        NumberSection(
            heading=item["heading"],
            headers=tuple(item["headers"]),
            rows=tuple(tuple(row) for row in item["rows"]),
        )
        for item in payload["sections"]
    ]


async def generate_number_facts(*, provider: Any, paper_text: str) -> FormatArtifacts:
    """Menjalankan tiga panggilan logis Format Number Facts dan gate deterministiknya."""

    models: dict[str, str] = {}
    stage_payloads: dict[str, Any] = {}

    rows_result = await invoke_format_stage(
        provider=provider,
        stage="format_number_rows",
        pipeline_version=PIPELINE_VERSION,
        prompt_id="report-number-rows",
        prompt=rows_prompt(paper_text),
        validator=validate_rows,
    )
    models["format_number_rows"] = rows_result.effective_model
    rows = _rows_from_payload(rows_result.payload)
    if not rows:
        raise NumberFactsFormatGateError("Format Number Facts tidak menemukan baris angka")
    stage_payloads["rows"] = {"rows": [row.__dict__ for row in rows]}

    sections_result = await invoke_format_stage(
        provider=provider,
        stage="format_number_sections",
        pipeline_version=PIPELINE_VERSION,
        prompt_id="report-number-sections",
        prompt=sections_prompt(rows=rows, paper_text=paper_text),
        validator=validate_sections,
    )
    models["format_number_sections"] = sections_result.effective_model
    sections = _sections_from_payload(sections_result.payload)

    rules_result = await invoke_format_stage(
        provider=provider,
        stage="format_number_rules",
        pipeline_version=PIPELINE_VERSION,
        prompt_id="report-number-rules",
        prompt=rules_prompt(paper_text),
        validator=validate_rules,
    )
    models["format_number_rules"] = rules_result.effective_model
    rules = list(rules_result.payload["rules"])
    stage_payloads["sections"] = {
        "sections": [
            {
                "heading": section.heading,
                "headers": list(section.headers),
                "rows": [list(row) for row in section.rows],
            }
            for section in sections
        ]
    }
    stage_payloads["rules"] = {"rules": rules}

    gate = build_number_facts_gate(rules, sections, rows, paper_text)
    if not gate["passed"] and gate["missing_row_numbers"]:
        sections = inject_missing_rows(sections, rows, gate["missing_row_numbers"])
        gate = build_number_facts_gate(rules, sections, rows, paper_text)
    if not gate["passed"]:
        raise NumberFactsFormatGateError(
            "Format Number Facts gagal gate: "
            f"{len(gate['findings'])} temuan struktur, "
            f"{len(gate['number_findings'])} angka asing, "
            f"{len(gate['missing_row_numbers'])} nilai hilang"
        )

    return FormatArtifacts(
        pipeline_version=PIPELINE_VERSION,
        graph_version=GRAPH_VERSION,
        final_markdown=assemble_markdown(rules, sections),
        gate=gate,
        stage_payloads=stage_payloads,
        models=models,
        logical_calls=len(models),
    )


__all__ = [
    "GRAPH_VERSION",
    "generate_number_facts",
]
