"""Regression tests for the HTML-only report pipeline contracts."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from contracts.report_pipeline_v2 import (
    ContentPlanOutput,
    PipelineRunSummary,
    ProviderAttemptArtifact,
    SectionBodiesOutput,
    StructurePlanOutput,
)


def _hash(char: str = "a") -> str:
    return f"sha256:{char * 64}"


def _content_section() -> dict[str, object]:
    return {
        "source_section_id": "S2",
        "heading": "2 Method",
        "heading_level": 2,
        "section_kind": "content_section",
        "purpose_id": "method_summary",
        "key_point_ids": ["finding-1"],
        "visual_placements": [
            {
                "visual_id": "FIG.S2.F1",
                "placement_intent": "after the method explanation",
                "needs_interpretation": True,
            }
        ],
    }


def test_content_plan_and_structure_plan_use_v2_source_preserving_contracts() -> None:
    content_plan = ContentPlanOutput(
        key_findings=[
            {
                "finding_id": "finding-1",
                "source_section_ids": ["S2"],
                "evidence_refs": ["evidence-1"],
                "summary": "Method is bounded by source evidence.",
            }
        ],
        visual_plan=[
            {
                "visual_id": "FIG.S2.F1",
                "reason": "explains the source method",
                "evidence_refs": ["evidence-1"],
            }
        ],
    )
    structure = StructurePlanOutput(report_sections=[_content_section()])

    assert content_plan.schema_version == "2.0"
    assert structure.heading_policy == "source_english_exact"


def test_container_section_cannot_invent_points_or_visual_placements() -> None:
    container = _content_section()
    container.update(
        {
            "section_kind": "container_only",
            "key_point_ids": [],
            "visual_placements": [],
        }
    )
    structure = StructurePlanOutput(report_sections=[container])

    assert structure.report_sections[0].section_kind == "container_only"

    container["key_point_ids"] = ["finding-1"]
    with pytest.raises(ValidationError, match="container_only"):
        StructurePlanOutput(report_sections=[container])


@pytest.mark.parametrize(
    "invalid_body",
    [
        "# Generated heading is forbidden",
        "<!-- figure: FIG.S2.F1 -->",
        "The method and the results show that this paper was written in English.",
    ],
)
def test_writer_body_rejects_document_structure_markers_and_english_dominance(
    invalid_body: str,
) -> None:
    payload = {
        "section_bodies": [
            {
                "source_section_id": "S2",
                "prose_indonesian": invalid_body,
                "evidence_refs": ["evidence-1"],
            }
        ]
    }

    with pytest.raises(ValidationError):
        SectionBodiesOutput(**payload)


def test_writer_body_allows_only_indonesian_prose_and_structured_visual_leads() -> None:
    result = SectionBodiesOutput(
        section_bodies=[
            {
                "source_section_id": "S2",
                "prose_indonesian": "Metode ini membatasi keluaran berdasarkan bukti dari sumber.",
                "visual_leads": [
                    {
                        "visual_id": "FIG.S2.F1",
                        "lead_indonesian": "Gambar berikut memperjelas urutan metode yang diuji.",
                        "evidence_refs": ["evidence-1"],
                    }
                ],
                "evidence_refs": ["evidence-1"],
            }
        ]
    )

    assert result.section_bodies[0].source_section_id == "S2"
    with pytest.raises(ValidationError, match="extra_forbidden"):
        SectionBodiesOutput(
            section_bodies=[
                {
                    "source_section_id": "S2",
                    "prose_indonesian": "Metode ini memakai bukti sumber.",
                    "evidence_refs": ["evidence-1"],
                    "heading": "Generated heading",
                }
            ]
        )


def test_attempt_and_summary_require_safe_outcome_and_model_coverage() -> None:
    successful_attempt = ProviderAttemptArtifact(
        stage="1a_content_plan",
        model="gemini-3.5-flash-lite",
        request_number=1,
        timeout_seconds=90,
        status="succeeded",
        latency_ms=12,
        output_hash=_hash(),
        schema_result="passed",
    )
    summary = PipelineRunSummary(
        terminal_outcome="succeeded",
        executed_stages=["1a_content_plan"],
        effective_models={"1a_content_plan": "gemini-3.5-flash-lite"},
        provider_requests_used=1,
        provider_request_cap=30,
        attempts=[successful_attempt],
    )

    assert summary.effective_models["1a_content_plan"] == "gemini-3.5-flash-lite"
    with pytest.raises(ValidationError, match="effective model"):
        PipelineRunSummary(
            terminal_outcome="failed_provider",
            executed_stages=["1a_content_plan"],
            effective_models={},
            provider_requests_used=1,
            provider_request_cap=30,
            attempts=[successful_attempt],
        )


def test_fallback_eligible_failure_cannot_be_recorded_as_fatal() -> None:
    with pytest.raises(ValidationError, match="fallback-eligible"):
        ProviderAttemptArtifact(
            stage="3_write",
            model="gemini-3.5-flash-lite",
            request_number=1,
            timeout_seconds=150,
            status="fatal_failure",
            failure_kind="http_429",
            http_status=429,
            latency_ms=4,
            schema_result="not_attempted",
        )
