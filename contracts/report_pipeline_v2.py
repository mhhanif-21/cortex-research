"""Kontrak terstruktur untuk pipeline laporan satu paper berbasis HTML."""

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
