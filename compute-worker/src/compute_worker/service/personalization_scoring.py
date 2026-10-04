"""Durable, bounded ONNX personalization scoring for the two consumers.

The Worker owns the self-hosted English-abstract feature cache and reads the
already activated owner-scoped ONNX artifact. It never changes a model
assignment: every incompatibility produces a typed abstention so the caller
can use its approved Gemini path.
"""

from __future__ import annotations

from compute_worker.service.personalization_scoring_embedding import (
    AsyncpgEnglishEmbeddingCache,
    SelfHostedEnglishAbstractEmbedding,
)
from compute_worker.service.personalization_scoring_onnx import (
    BoundedOnnxModelLoader,
    _LoadedOnnxModel,
)
from compute_worker.service.personalization_scoring_service import (
    PersonalizationScoringService,
)
from compute_worker.service.personalization_scoring_storage import (
    AsyncpgPersonalizationRepository,
    SupabasePrivateModelArtifactStorage,
)
from compute_worker.service.personalization_scoring_types import (
    FEATURE_SCHEMA_VERSION,
    MAX_EXPECTED_CALIBRATION_ERROR,
    MAX_EXPLANATION_REFERENCES,
    MAX_LOADED_MODELS,
    MIN_DAILY_ACCURACY,
    MIN_DAILY_LABELED_DAYS,
    OUTPUT_SCHEMA_VERSION,
    SELF_HOSTED_EMBEDDING_DIMENSION,
    SELF_HOSTED_EMBEDDING_MODEL_VERSION,
    ActivePersonalizationModel,
    ModelFeatureContract,
    PersonalizationCandidate,
    PersonalizationScore,
    PersonalizationScoringError,
    PersonalizationScoringOutcome,
    PersonalizationScoringPort,
    PrivateModelArtifactStorage,
)
from compute_worker.service.personalization_scoring_utils import (
    _bounded_scores,
    _feature_contract,
    _last_dimension,
    _mapping,
    _optional_float,
    _parse_vector,
    _positive_int,
    _vector_literal,
)


__all__ = [
    "AsyncpgEnglishEmbeddingCache",
    "AsyncpgPersonalizationRepository",
    "BoundedOnnxModelLoader",
    "PersonalizationCandidate",
    "PersonalizationScore",
    "PersonalizationScoringOutcome",
    "PersonalizationScoringPort",
    "PersonalizationScoringService",
    "SelfHostedEnglishAbstractEmbedding",
    "SupabasePrivateModelArtifactStorage",
]
