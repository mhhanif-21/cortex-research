"""Skema respons provider Gemini untuk setiap kontrak keluaran tahap T08.

Skema sengaja dibuat kecil dan berbentuk provider; Pydantic tetap menjadi
validator otoritatif aplikasi setelah respons provider diterima.
"""

from __future__ import annotations

from copy import deepcopy


PLAN_RESPONSE_SCHEMA: dict[str, object] = {
    "type": "OBJECT",
    "properties": {
        "schema_id": {"type": "STRING", "enum": ["research-plan-output"]},
        "schema_version": {"type": "STRING", "enum": ["1.0"]},
        "problem_statement": {"type": "STRING"},
        "method_or_approach": {"type": "STRING"},
        "sections": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "section_id": {"type": "STRING"},
                    "content_type": {
                        "type": "STRING",
                        "enum": ["text", "list", "table", "figure"],
                    },
                    "content": {"type": "STRING"},
                    "source_heading": {"type": "STRING", "nullable": True},
                    "related_figure_ids": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                    },
                    "evidence_refs": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                    },
                },
                "required": ["section_id", "content_type", "content"],
            },
        },
        "other": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "content": {"type": "STRING"},
                    "evidence_refs": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                    },
                },
                "required": ["content"],
            },
        },
        "code_link": {"type": "STRING", "nullable": True},
        "signal_plan": {
            "type": "OBJECT",
            "properties": {
                "main_topic": {"type": "STRING"},
                "problem_addressed": {"type": "STRING"},
                "approach": {"type": "STRING"},
                "results": {"type": "STRING"},
                "remaining_gap": {"type": "STRING", "nullable": True},
            },
            "required": [
                "main_topic",
                "problem_addressed",
                "approach",
                "results",
            ],
        },
        "classification_input": {
            "type": "OBJECT",
            "properties": {
                "dimension_1_tags": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                },
                "dimension_2_tags": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                },
                "template_version": {"type": "STRING"},
            },
            "required": [
                "dimension_1_tags",
                "dimension_2_tags",
                "template_version",
            ],
        },
    },
    "required": [
        "schema_id",
        "schema_version",
        "problem_statement",
        "method_or_approach",
        "sections",
        "signal_plan",
        "classification_input",
    ],
}


def _array_schema(item: dict[str, object]) -> dict[str, object]:
    """Build a small Gemini-compatible array schema."""

    return {"type": "ARRAY", "items": item}


def _object_schema(
    properties: dict[str, object], required: list[str]
) -> dict[str, object]:
    """Build a small Gemini-compatible object schema."""

    return {"type": "OBJECT", "properties": properties, "required": required}


def _stage_schema(
    properties: dict[str, object], required: list[str]
) -> dict[str, object]:
    """Add the common schema identity fields to a stage payload schema."""

    return _object_schema(
        {
            "schema_id": {"type": "STRING"},
            "schema_version": {"type": "STRING"},
            **properties,
        },
        ["schema_id", "schema_version", *required],
    )


SEARCH_KEYWORD_RESPONSE_SCHEMA = _stage_schema(
    {
        "broad_keywords": _array_schema({"type": "STRING"}),
        "narrow_keywords": _array_schema({"type": "STRING"}),
        "source_evidence_refs": _array_schema({"type": "STRING"}),
    },
    ["broad_keywords", "narrow_keywords", "source_evidence_refs"],
)

CANDIDATE_FILTER_RESPONSE_SCHEMA = _stage_schema(
    {
        "candidate_id": {"type": "STRING"},
        "status": {
            "type": "STRING",
            "enum": ["accepted", "rejected_irrelevant", "rejected_duplicate"],
        },
        "reason": {"type": "STRING"},
        "evidence_refs": _array_schema({"type": "STRING"}),
    },
    ["candidate_id", "status", "reason", "evidence_refs"],
)

TRADEOFF_RESPONSE_SCHEMA = _stage_schema(
    {
        "candidate_id": {"type": "STRING"},
        "decision_to_continue": {"type": "BOOLEAN"},
        "comparison_basis": {"type": "STRING"},
        "comparison_dimensions": _array_schema(
            _object_schema(
                {
                    "aspect": {"type": "STRING"},
                    "main_paper": {"type": "STRING"},
                    "comparator_paper": {"type": "STRING"},
                    "evidence_refs": _array_schema({"type": "STRING"}),
                },
                ["aspect", "main_paper", "comparator_paper", "evidence_refs"],
            )
        ),
        "other_notes": {"type": "STRING", "nullable": True},
        "evidence_refs": _array_schema({"type": "STRING"}),
    },
    [
        "candidate_id",
        "decision_to_continue",
        "comparison_basis",
        "comparison_dimensions",
        "evidence_refs",
    ],
)

REPORT_DRAFT_RESPONSE_SCHEMA = _stage_schema(
    {
        "markdown_content": {"type": "STRING"},
        "rendered_figure_refs": _array_schema(
            _object_schema(
                {
                    "figure_id": {"type": "STRING"},
                    "display_caption": {"type": "STRING"},
                },
                ["figure_id", "display_caption"],
            )
        ),
        "implementation_ideas": _array_schema(
            _object_schema(
                {
                    "application_context": {
                        "type": "STRING",
                        "enum": ["education", "security", "finance", "research", "other"],
                    },
                    "idea": {"type": "STRING"},
                    "basis_evidence_refs": _array_schema({"type": "STRING"}),
                    "safety_note": {"type": "STRING"},
                },
                ["application_context", "idea", "basis_evidence_refs", "safety_note"],
            )
        ),
        "source_evidence_refs": _array_schema({"type": "STRING"}),
    },
    ["markdown_content"],
)

QUALITY_RESPONSE_SCHEMA = _stage_schema(
    {
        "passed": {"type": "BOOLEAN"},
        "findings": _array_schema(
            _object_schema(
                {
                    "finding_id": {"type": "STRING"},
                    "code": {"type": "STRING"},
                    "severity": {"type": "STRING", "enum": ["error", "warning"]},
                    "category": {"type": "STRING"},
                    "target_path": {"type": "STRING"},
                    "reason": {"type": "STRING"},
                    "required_action": {"type": "STRING"},
                    "repairable": {"type": "BOOLEAN"},
                    "hard_block": {"type": "BOOLEAN"},
                },
                [
                    "finding_id",
                    "severity",
                    "category",
                    "target_path",
                    "reason",
                    "required_action",
                ],
            )
        ),
        "evidence_coverage_status": {
            "type": "STRING",
            "enum": ["complete", "partial", "missing"],
        },
    },
    ["passed", "evidence_coverage_status"],
)

SIGNAL_RESPONSE_SCHEMA = _stage_schema(
    {
        "data": _object_schema(
            {
                "main_topic": {"type": "STRING"},
                "problem_addressed": {"type": "STRING"},
                "approach": {"type": "STRING"},
                "results": {"type": "STRING"},
                "remaining_gap": {"type": "STRING", "nullable": True},
            },
            ["main_topic", "problem_addressed", "approach", "results"],
        ),
        "evidence_refs": _array_schema({"type": "STRING"}),
        "quality": _object_schema(
            {
                "validation_status": {
                    "type": "STRING",
                    "enum": ["passed", "failed", "partial"],
                },
                "grounding_status": {
                    "type": "STRING",
                    "enum": ["passed", "failed", "partial"],
                },
            },
            ["validation_status", "grounding_status"],
        ),
    },
    ["data", "quality"],
)


RESPONSE_SCHEMAS: dict[str, dict[str, object]] = {
    "research-plan-output": PLAN_RESPONSE_SCHEMA,
    "search-keyword-output": SEARCH_KEYWORD_RESPONSE_SCHEMA,
    "candidate-filter-output": CANDIDATE_FILTER_RESPONSE_SCHEMA,
    "tradeoff-output": TRADEOFF_RESPONSE_SCHEMA,
    "report-draft-output": REPORT_DRAFT_RESPONSE_SCHEMA,
    "report-quality-output": QUALITY_RESPONSE_SCHEMA,
    "compressed-signal-output": SIGNAL_RESPONSE_SCHEMA,
}


def response_schema_for(schema_id: str, schema_version: str) -> dict[str, object] | None:
    """Return a defensive provider schema for the requested output contract.

    Every T08 model-produced stage is bound here.  The orchestrator still
    performs the authoritative strict validation after the provider response.
    """

    if schema_version != "1.0":
        return None
    schema = RESPONSE_SCHEMAS.get(schema_id)
    return deepcopy(schema) if schema is not None else None
