"""Model validasi publikasi laporan HTML pipeline v2."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Protocol
from uuid import UUID

from contracts.api.v1.report_pipeline import PIPELINE_VERSION_HTML_SINGLE_PAPER_V2
from compute_worker.domain.report_asset_identity import report_id_for_job, storage_object_key
from compute_worker.domain.v2_report_checkpoint import (
    V2_GRAPH_VERSION,
    V2ReportCheckpoint,
)
from compute_worker.service.html_paper_normalizer import NormalizedPaper
from compute_worker.service.html_report_pipeline import HtmlReportPipelineResult


class V2ArtifactValidationError(ValueError):
    """The v2 graph result is incomplete, unsafe, or incompatible for publication."""


class V2ArtifactStateError(RuntimeError):
    """The durable job/paper state cannot safely accept a v2 publication."""


@dataclass(frozen=True)
class PrivateReportAsset:
    """One validated PDF figure retained only until durable publication."""

    asset_id: UUID
    report_id: UUID
    tenant_id: UUID
    user_id: UUID
    visual_id: str
    source_hash: str
    content_hash: str
    content_type: str
    payload: bytes

    @property
    def object_key(self) -> str:
        return storage_object_key(
            tenant_id=self.tenant_id, user_id=self.user_id, report_id=self.report_id,
            asset_id=self.asset_id, asset_hash=self.content_hash,
        )

    def validate(self) -> None:
        """Enforce the bounded browser-safe image contract before upload."""

        if self.content_type != "image/jpeg" or not 0 < len(self.payload) <= 4 * 1024 * 1024:
            raise V2ArtifactValidationError("private report asset type or size is invalid")
        if self.content_hash != _sha256_bytes(self.payload):
            raise V2ArtifactValidationError("private report asset hash is invalid")
        if not self.source_hash.startswith("sha256:") or not self.visual_id.strip():
            raise V2ArtifactValidationError("private report asset provenance is invalid")


class PrivateReportAssetStore(Protocol):
    """Durable private object boundary used before manifest publication."""

    async def put_assets(self, assets: tuple[PrivateReportAsset, ...]) -> None:
        """Persist immutable assets or fail before the report manifest is visible."""

    async def delete_assets(self, assets: tuple[PrivateReportAsset, ...]) -> None:
        """Compensate uncommitted uploads without exposing any object."""


@dataclass(frozen=True)
class V2ReportPublication:
    """All inputs needed for one atomic v2 report publication."""

    tenant_id: UUID
    user_id: UUID
    paper_id: UUID
    job_id: UUID
    run_id: UUID
    paper: NormalizedPaper
    result: HtmlReportPipelineResult
    checkpoint: V2ReportCheckpoint
    report_id: UUID | None = None

    def validate(self) -> None:
        result = self.result
        if self.paper.pipeline_version != PIPELINE_VERSION_HTML_SINGLE_PAPER_V2:
            raise V2ArtifactValidationError("normalized paper uses an unsupported pipeline version")
        if self.job_id != self.checkpoint.job_id or self.run_id != self.checkpoint.run_id:
            raise V2ArtifactValidationError("checkpoint lineage does not match publication")
        if self.tenant_id != self.checkpoint.tenant_id or self.user_id != self.checkpoint.user_id:
            raise V2ArtifactValidationError("checkpoint scope does not match publication")
        if self.paper.source_hash != self.checkpoint.source_hash or not self.checkpoint.is_hash_valid():
            raise V2ArtifactValidationError("checkpoint does not bind the normalized source")
        if result.status != "SUCCEEDED" or result.summary.terminal_outcome != "succeeded":
            raise V2ArtifactValidationError("only a succeeded v2 pipeline result can be published")
        if result.summary.pipeline_version != PIPELINE_VERSION_HTML_SINGLE_PAPER_V2:
            raise V2ArtifactValidationError("result uses an unsupported pipeline version")
        if any(
            artifact is None
            for artifact in (
                result.content_plan,
                result.structure_plan,
                result.section_bodies,
                result.quality,
                result.report,
                result.signal,
                result.rendered_html,
            )
        ):
            raise V2ArtifactValidationError("a succeeded v2 result must contain every final artifact")
        assert result.quality is not None
        assert result.report is not None
        assert result.rendered_html is not None
        if not result.quality.passed:
            raise V2ArtifactValidationError("quality gate did not pass")
        if result.quality.materialized_hash != _sha256(result.report.markdown_content):
            raise V2ArtifactValidationError("quality result is not bound to canonical markdown")
        if result.report.pipeline_version != PIPELINE_VERSION_HTML_SINGLE_PAPER_V2:
            raise V2ArtifactValidationError("canonical markdown version does not match pipeline")
        if result.rendered_html.pipeline_version != PIPELINE_VERSION_HTML_SINGLE_PAPER_V2:
            raise V2ArtifactValidationError("rendered HTML version does not match pipeline")
        if result.rendered_html.content_hash != _sha256(result.rendered_html.html_content):
            raise V2ArtifactValidationError("rendered HTML hash is invalid")

    @property
    def markdown_hash(self) -> str:
        assert self.result.report is not None
        return _sha256(self.result.report.markdown_content)

    @property
    def durable_report_id(self) -> UUID:
        """Return the retry-stable ID shared by the renderer and Storage manifest."""

        return self.report_id or report_id_for_job(self.job_id)

    def private_assets(self) -> tuple[PrivateReportAsset, ...]:
        """Return only selected PDF visual bytes, never arbitrary source assets."""

        assert self.result.report is not None
        selected = set(self.result.report.visual_ids)
        assets: list[PrivateReportAsset] = []
        for visual in self.paper.visual_manifest:
            if visual.visual_id not in selected or visual.asset_status != "pending_durable_delivery":
                continue
            if not (visual.asset_id and visual.asset_hash and visual.mime_type and visual.asset_payload):
                raise V2ArtifactValidationError("selected PDF visual has no durable asset payload")
            try:
                asset_id = UUID(visual.asset_id)
            except ValueError as exc:
                raise V2ArtifactValidationError("selected PDF visual asset ID is invalid") from exc
            asset = PrivateReportAsset(
                asset_id=asset_id, report_id=self.durable_report_id,
                tenant_id=self.tenant_id, user_id=self.user_id, visual_id=visual.visual_id,
                source_hash=visual.source_hash or self.paper.source_hash,
                content_hash=visual.asset_hash, content_type=visual.mime_type,
                payload=visual.asset_payload,
            )
            asset.validate()
            assets.append(asset)
        return tuple(assets)

    def artifact_payload(self) -> dict[str, object]:
        """Return private persisted artifacts without raw provider outputs or prompts."""

        self.validate()
        result = self.result
        assert result.content_plan is not None
        assert result.structure_plan is not None
        assert result.section_bodies is not None
        assert result.quality is not None
        assert result.signal is not None
        assert result.rendered_html is not None
        return {
            "normalized_paper": _normalized_paper_payload(self.paper),
            "content_plan": result.content_plan.model_dump(mode="json"),
            "structure_plan": result.structure_plan.model_dump(mode="json"),
            "section_bodies": result.section_bodies.model_dump(mode="json"),
            "quality_result": result.quality.model_dump(mode="json"),
            "provider_summary": result.summary.model_dump(mode="json"),
            "signal": result.signal.model_dump(mode="json"),
            "checkpoint": self.checkpoint.to_dict(),
            "provenance": {
                "pipeline_version": PIPELINE_VERSION_HTML_SINGLE_PAPER_V2,
                "graph_version": V2_GRAPH_VERSION,
                "source_hash": self.paper.source_hash,
                "run_id": str(self.run_id),
                "reportable_section_ids": list(self.result.report.source_section_ids),
                "visual_ids": list(self.result.report.visual_ids),
            },
        }


def _sha256(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return "sha256:" + hashlib.sha256(value).hexdigest()


def _normalized_paper_payload(paper: NormalizedPaper) -> dict[str, object]:
    """Drop transient bytes before the canonical JSON artifact is persisted."""

    payload = asdict(paper)
    for manifest_name in ("visual_manifest", "all_visuals"):
        for visual in payload[manifest_name]:
            visual.pop("asset_payload", None)
    return payload
