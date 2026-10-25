"""Model dan pengecualian validasi outcome laporan yang aman dipersistensi."""

from __future__ import annotations

import json
from dataclasses import dataclass
from uuid import UUID

from contracts.report_schemas import CanonicalReportEnvelope, CanonicalSignalEnvelope
from compute_worker.domain.digests import sha256_text as _sha256_text


class ArtifactValidationError(ValueError):
    """Raised before database writes when the validated outcome is unsafe."""


class ArtifactStateError(RuntimeError):
    """Raised when job, lease, paper, or tenant state cannot be safely advanced."""


@dataclass(frozen=True)
class ReportContributionTag:
    """One already-classified report tag; taxonomy computation is out of scope."""

    dimension: str
    tag_code: str

    def __post_init__(self) -> None:
        """Memvalidasi field dan invariant ReportContributionTag setelah objek dibentuk."""
        if not self.dimension.strip() or not self.tag_code.strip():
            raise ArtifactValidationError("report tag dimension and code must be non-blank")


@dataclass(frozen=True)
class ValidatedReport:
    """Outcome laporan dan sinyal tervalidasi yang boleh diteruskan ke writer publikasi."""

    tenant_id: UUID
    user_id: UUID
    paper_id: UUID
    job_id: UUID
    report: CanonicalReportEnvelope
    signal: CanonicalSignalEnvelope
    tags: tuple[ReportContributionTag, ...] = ()
    asset_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Memvalidasi field dan invariant ValidatedReport setelah objek dibentuk."""
        self.validate()

    def validate(self) -> None:
        """Recheck mutable nested Pydantic envelopes immediately before persistence."""
        if not isinstance(self.report, CanonicalReportEnvelope):
            raise ArtifactValidationError("report must be CanonicalReportEnvelope")
        if not isinstance(self.signal, CanonicalSignalEnvelope):
            raise ArtifactValidationError("signal must be CanonicalSignalEnvelope")
        if self.report.status != "complete" or self.signal.status != "complete":
            raise ArtifactValidationError("only complete report and signal may be persisted")
        if self.report.lineage.job_id != self.job_id or self.signal.lineage.job_id != self.job_id:
            raise ArtifactValidationError("report and signal lineage must match job_id")
        if self.report.lineage.run_id != self.signal.lineage.run_id:
            raise ArtifactValidationError("report and signal must share report_run lineage")
        if not self.report.quality.passed:
            raise ArtifactValidationError("report quality gate did not pass")
        if self.signal.quality.validation_status == "failed":
            raise ArtifactValidationError("signal quality validation failed")
        if any(not ref.strip() for ref in self.asset_refs):
            raise ArtifactValidationError("asset_refs must not contain blank values")

    @property
    def content_markdown(self) -> str:
        """Return the validated human-readable Markdown payload."""
        return self.report.data.markdown_content

    @property
    def content_hash(self) -> str:
        """Return the deterministic hash persisted with the report row."""
        return _sha256_text(self.content_markdown)

    @property
    def signal_json(self) -> dict[str, object]:
        """Return the canonical signal envelope as JSON-compatible data."""
        return self.signal.model_dump(mode="json")

    @property
    def signal_hash(self) -> str:
        """Return a stable hash for the canonical serialized signal envelope."""
        canonical = json.dumps(
            self.signal_json,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return _sha256_text(canonical)



