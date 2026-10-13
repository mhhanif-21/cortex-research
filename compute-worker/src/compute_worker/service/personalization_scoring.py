"""Skoring personalisasi ONNX persisten dan terbatas untuk kedua konsumen."""

from __future__ import annotations

from compute_worker.service.personalization_scoring_embedding import (
    AsyncpgEnglishEmbeddingCache,
    SelfHostedEnglishAbstractEmbedding,
)
from compute_worker.service.personalization_scoring_onnx import (
    BoundedOnnxModelLoader,
)
from compute_worker.service.personalization_scoring_service import (
    PROXY_SCORE_JOB_TYPE,
    PersonalizationScoringService,
    ProxyInterestScoreJobHandler,
    proxy_interest_score,
)
from compute_worker.service.personalization_scoring_storage import (
    AsyncpgPersonalizationRepository,
    SupabasePrivateModelArtifactStorage,
)
from compute_worker.service.personalization_scoring_types import (
    SELF_HOSTED_EMBEDDING_DIMENSION,
    SELF_HOSTED_EMBEDDING_MODEL_VERSION,
    PersonalizationCandidate,
    PersonalizationScore,
    PersonalizationScoringOutcome,
    PersonalizationScoringPort,
)


__all__ = [
    "AsyncpgEnglishEmbeddingCache",
    "AsyncpgPersonalizationRepository",
    "BoundedOnnxModelLoader",
    "PROXY_SCORE_JOB_TYPE",
    "PersonalizationCandidate",
    "PersonalizationScore",
    "PersonalizationScoringOutcome",
    "PersonalizationScoringPort",
    "PersonalizationScoringService",
    "ProxyInterestScoreJobHandler",
    "SELF_HOSTED_EMBEDDING_DIMENSION",
    "SELF_HOSTED_EMBEDDING_MODEL_VERSION",
    "SelfHostedEnglishAbstractEmbedding",
    "SupabasePrivateModelArtifactStorage",
    "proxy_interest_score",
]
