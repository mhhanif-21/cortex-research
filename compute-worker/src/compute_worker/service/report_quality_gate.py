"""Quality gate and bounded repair coordinator for report candidates.

The gate is intentionally independent from provider clients and persistence. It
accepts a candidate, validates it in the order defined by AID-007, and returns
an explicit outcome that the future orchestration layer can persist atomically.
Untrusted paper text is inspected as data; it is never interpreted as policy.
"""

from __future__ import annotations

from compute_worker.service.report_quality_gate_core import ReportQualityGate
from compute_worker.service.report_quality_gate_models import (
    FindingCategory,
    FindingSeverity,
    QualityGateContext,
    QualityGateOutcome,
    QualityGateResult,
    RepairRequest,
    SemanticChecklistPort,
    SemanticChecklistResult,
    TargetedRepairPort,
)
from compute_worker.service.report_quality_gate_rules import mandatory_section_findings


__all__ = [
    "FindingCategory",
    "FindingSeverity",
    "QualityGateContext",
    "QualityGateOutcome",
    "QualityGateResult",
    "RepairRequest",
    "ReportQualityGate",
    "SemanticChecklistPort",
    "SemanticChecklistResult",
    "TargetedRepairPort",
    "mandatory_section_findings",
]
