"""Checkpoint immutable dan fail-closed khusus untuk pipeline laporan v2."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal, Protocol
from uuid import UUID

from contracts.api.v1.report_pipeline import PIPELINE_VERSION_HTML_SINGLE_PAPER_V2


V2_CHECKPOINT_SCHEMA_ID = "html-report-pipeline-checkpoint"
V2_CHECKPOINT_SCHEMA_VERSION = "2.0"
V2_GRAPH_VERSION = "html-single-paper-graph-v2"
V2CheckpointStage = Literal[
    "source_normalized",
    "1a_content_plan",
    "1b_structure_plan",
    "3_write",
    "4_evaluate",
    "4b_repair",
    "5_signal",
    "rendered",
    "published",
]


class V2CheckpointError(ValueError):
    """A checkpoint is corrupt, foreign, or not compatible with this request."""


@dataclass(frozen=True)
class V2ReportCheckpoint:
    """Minimal safe resume state; plans and final artifacts are persisted separately."""

    run_id: UUID
    job_id: UUID
    tenant_id: UUID
    user_id: UUID
    source_hash: str
    completed_stages: tuple[V2CheckpointStage, ...]
    next_stage: V2CheckpointStage | None
    checkpoint_hash: str
    created_at: datetime
    updated_at: datetime
    schema_id: Literal["html-report-pipeline-checkpoint"] = V2_CHECKPOINT_SCHEMA_ID
    schema_version: Literal["2.0"] = V2_CHECKPOINT_SCHEMA_VERSION
    pipeline_version: Literal["html_single_paper_v2"] = PIPELINE_VERSION_HTML_SINGLE_PAPER_V2
    graph_version: Literal["html-single-paper-graph-v2"] = V2_GRAPH_VERSION

    def payload_for_hash(self) -> dict[str, object]:
        """Return stable, non-secret fields protected by ``checkpoint_hash``."""

        return {
            "schema_id": self.schema_id,
            "schema_version": self.schema_version,
            "pipeline_version": self.pipeline_version,
            "graph_version": self.graph_version,
            "run_id": str(self.run_id),
            "job_id": str(self.job_id),
            "tenant_id": str(self.tenant_id),
            "user_id": str(self.user_id),
            "source_hash": self.source_hash,
            "completed_stages": list(self.completed_stages),
            "next_stage": self.next_stage,
            "created_at": self.created_at.astimezone(timezone.utc).isoformat(),
            "updated_at": self.updated_at.astimezone(timezone.utc).isoformat(),
        }

    def compute_hash(self) -> str:
        """Menghitung hash kanonik atas payload checkpoint laporan."""
        canonical = json.dumps(
            self.payload_for_hash(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def is_hash_valid(self) -> bool:
        """Memeriksa apakah hash checkpoint cocok dengan payload-nya."""
        return self.checkpoint_hash == self.compute_hash()

    def to_dict(self) -> dict[str, object]:
        """Mengubah checkpoint menjadi dictionary beserta hash-nya."""
        payload = self.payload_for_hash()
        payload["checkpoint_hash"] = self.checkpoint_hash
        return payload


class V2CheckpointStore(Protocol):
    """Antarmuka penyimpanan checkpoint laporan v2."""
    async def load(self, checkpoint_ref: str) -> V2ReportCheckpoint:
        """Load an immutable v2 checkpoint or fail closed."""


def validate_v2_resume(
    checkpoint: V2ReportCheckpoint,
    *,
    expected_job_id: UUID,
    expected_tenant_id: UUID,
    expected_user_id: UUID,
    expected_source_hash: str,
    expected_pipeline_version: str = PIPELINE_VERSION_HTML_SINGLE_PAPER_V2,
    expected_graph_version: str = V2_GRAPH_VERSION,
) -> None:
    """Reject cross-version, cross-scope, tampered, and source-changed resumes."""

    if not checkpoint.is_hash_valid():
        raise V2CheckpointError("v2 checkpoint hash is invalid")
    if checkpoint.schema_id != V2_CHECKPOINT_SCHEMA_ID or checkpoint.schema_version != V2_CHECKPOINT_SCHEMA_VERSION:
        raise V2CheckpointError("v2 checkpoint schema is incompatible")
    if checkpoint.pipeline_version != expected_pipeline_version:
        raise V2CheckpointError("pipeline version mismatch; cross-version resume is forbidden")
    if checkpoint.graph_version != expected_graph_version:
        raise V2CheckpointError("graph version mismatch; resume is forbidden")
    if (
        checkpoint.job_id != expected_job_id
        or checkpoint.tenant_id != expected_tenant_id
        or checkpoint.user_id != expected_user_id
    ):
        raise V2CheckpointError("v2 checkpoint scope does not match the job")
    if checkpoint.source_hash != expected_source_hash:
        raise V2CheckpointError("normalized source changed; resume is forbidden")


__all__ = [
    "V2_CHECKPOINT_SCHEMA_ID",
    "V2_CHECKPOINT_SCHEMA_VERSION",
    "V2_GRAPH_VERSION",
    "V2CheckpointError",
    "V2CheckpointStage",
    "V2CheckpointStore",
    "V2ReportCheckpoint",
    "validate_v2_resume",
]
