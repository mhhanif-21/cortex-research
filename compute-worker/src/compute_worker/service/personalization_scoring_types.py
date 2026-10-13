"""Tipe domain, konstanta, dan port untuk personalization scoring.

Modul ini memuat kontrak data bersama agar modul implementasi dapat dipecah
tanpa mengubah perilaku scoring maupun tanda tangan fungsi publik.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence
from uuid import UUID

from compute_worker.domain.job import Job


FEATURE_SCHEMA_VERSION = "paper-interest-features.v1"
OUTPUT_SCHEMA_VERSION = "personalization-output.v1"
SELF_HOSTED_EMBEDDING_MODEL_VERSION = "self-hosted-token-hash.v1"
SELF_HOSTED_EMBEDDING_DIMENSION = 128
MAX_LOADED_MODELS = 8
MAX_EXPLANATION_REFERENCES = 5
MIN_DAILY_LABELED_DAYS = 30
MIN_DAILY_ACCURACY = 0.60
MAX_EXPECTED_CALIBRATION_ERROR = 0.10


class PersonalizationScoringError(RuntimeError):
    """Raised only for a redacted scoring compatibility or storage failure."""


@dataclass(frozen=True)
class PersonalizationCandidate:
    """One original-English candidate passed to the versioned feature contract."""

    candidate_id: str
    abstract_en: str


@dataclass(frozen=True)
class PersonalizationScore:
    """A bounded model result; scores are not provider responses."""

    candidate_id: str
    predicted_interest_score: float
    rank_score: float
    confidence: float


@dataclass(frozen=True)
class PersonalizationScoringOutcome:
    """Either all candidates received validated scores or the route abstained."""

    scores: tuple[PersonalizationScore, ...] = ()
    model_version: str | None = None
    abstained_reason: str | None = None

    @property
    def scored(self) -> bool:
        """Menentukan apakah skoring menghasilkan skor tanpa abstain."""
        return bool(self.scores) and self.abstained_reason is None


class PersonalizationScoringPort(Protocol):
    """The sole production scoring port used by daily and inactivity routes."""

    async def score(
        self,
        *,
        job: Job,
        candidates: Sequence[PersonalizationCandidate],
        consumer: str,
    ) -> PersonalizationScoringOutcome:
        """Score every supplied candidate or return one safe abstention reason."""


class PrivateModelArtifactStorage(Protocol):
    """Private durable model object storage; never a local-disk adapter."""

    async def get(self, object_key: str) -> bytes:
        """Read one private ONNX object without logging its bytes."""


@dataclass(frozen=True)
class ActivePersonalizationModel:
    """Read-only active assignment evidence scoped to the leased job owner."""

    assignment_id: UUID
    registry_id: UUID
    artifact_id: str
    artifact_version: str
    artifact_hash: str
    object_key: str
    manifest: Mapping[str, Any]
    accuracy: float | None
    expected_calibration_error: float | None

    @property
    def version_label(self) -> str:
        """Menyusun label versi model dari id artefak dan versinya."""
        return f"{self.artifact_id}:{self.artifact_version}"


@dataclass(frozen=True)
class ModelFeatureContract:
    """Only the manifest contract needed to form a safe ONNX input tensor."""

    embedding_model_version: str
    input_dimension: int
