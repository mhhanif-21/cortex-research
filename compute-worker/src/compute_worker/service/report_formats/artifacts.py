"""Hasil satu eksekusi format laporan yang siap dipublikasikan."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class FormatArtifacts:
    """Artefak final satu format beserta gate dan lineage modelnya."""

    pipeline_version: str
    graph_version: str
    final_markdown: str
    gate: Mapping[str, Any]
    stage_payloads: Mapping[str, Any]
    models: Mapping[str, str]
    logical_calls: int
    verification_issues: tuple[str, ...] = ()


__all__ = [
    "FormatArtifacts",
]
