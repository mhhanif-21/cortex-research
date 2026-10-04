"""Structured contracts for the HTML-only single-paper report pipeline.

These contracts are intentionally separate from the legacy report workflow.
They define data the model may return and safe provider lineage only; the
deterministic materializer, graph, persistence, and renderer live elsewhere.
This module is the public facade aggregating the v2 contract groups.
"""

from __future__ import annotations

from .report_pipeline_v2_base import (
    FALLBACK_ELIGIBLE_FAILURE_KINDS,
    FailureKind,
    PipelineStage,
)
from .report_pipeline_v2_bodies import SectionBody, SectionBodiesOutput, VisualLead
from .report_pipeline_v2_plans import (
    ContentPlanFinding,
    ContentPlanOutput,
    StructurePlanOutput,
    StructurePlanSection,
    VisualPlacement,
    VisualPlanDecision,
)
from .report_pipeline_v2_quality import QualityFindingV2, QualityResultOutput
from .report_pipeline_v2_signals import (
    PipelineRunSummary,
    ProviderAttemptArtifact,
    ResearchSignalData,
    ResearchSignalOutput,
)


__all__ = [
    "ContentPlanFinding",
    "ContentPlanOutput",
    "FALLBACK_ELIGIBLE_FAILURE_KINDS",
    "FailureKind",
    "PipelineRunSummary",
    "PipelineStage",
    "ProviderAttemptArtifact",
    "QualityFindingV2",
    "QualityResultOutput",
    "ResearchSignalData",
    "ResearchSignalOutput",
    "SectionBodiesOutput",
    "SectionBody",
    "StructurePlanOutput",
    "StructurePlanSection",
    "VisualLead",
    "VisualPlacement",
    "VisualPlanDecision",
]
