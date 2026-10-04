"""Layanan scoring personalization terbatas untuk rute harian dan inaktivitas."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Sequence

from compute_worker.domain.job import Job
from compute_worker.service.personalization_scoring_embedding import (
    AsyncpgEnglishEmbeddingCache,
    SelfHostedEnglishAbstractEmbedding,
)
from compute_worker.service.personalization_scoring_onnx import BoundedOnnxModelLoader
from compute_worker.service.personalization_scoring_storage import (
    AsyncpgPersonalizationRepository,
    SupabasePrivateModelArtifactStorage,
)
from compute_worker.service.personalization_scoring_types import (
    MAX_EXPECTED_CALIBRATION_ERROR,
    MIN_DAILY_ACCURACY,
    MIN_DAILY_LABELED_DAYS,
    ActivePersonalizationModel,
    PersonalizationCandidate,
    PersonalizationScoringOutcome,
)
from compute_worker.service.personalization_scoring_utils import (
    _bounded_scores,
    _feature_contract,
)


class PersonalizationScoringService:
    """One bounded scorer shared by daily model-only and inactivity pre-ranking."""

    def __init__(
        self,
        *,
        repository: AsyncpgPersonalizationRepository,
        embedding_cache: AsyncpgEnglishEmbeddingCache,
        model_loader: BoundedOnnxModelLoader,
    ) -> None:
        self._repository = repository
        self._embedding_cache = embedding_cache
        self._model_loader = model_loader

    @classmethod
    def production(cls, pool: Any) -> "PersonalizationScoringService":
        embedder = SelfHostedEnglishAbstractEmbedding()
        return cls(
            repository=AsyncpgPersonalizationRepository(pool),
            embedding_cache=AsyncpgEnglishEmbeddingCache(pool, embedder),
            model_loader=BoundedOnnxModelLoader(SupabasePrivateModelArtifactStorage.from_environment()),
        )

    async def score(
        self,
        *,
        job: Job,
        candidates: Sequence[PersonalizationCandidate],
        consumer: str,
    ) -> PersonalizationScoringOutcome:
        if not candidates:
            return PersonalizationScoringOutcome()
        if consumer not in {"daily_ranking", "inactivity_pre_ranking"}:
            raise ValueError("personalization consumer is not supported")
        model: ActivePersonalizationModel | None = None
        try:
            model = await self._repository.active_model(job)
            if model is None:
                return await self._abstain(job, candidates, consumer, "no_active_model")
            contract, reason = _feature_contract(model)
            if contract is None:
                return await self._abstain(job, candidates, consumer, reason or "model_contract_invalid")
            if consumer == "daily_ranking":
                gate_reason = await self._daily_gate(job, model)
                if gate_reason is not None:
                    return await self._abstain(job, candidates, consumer, gate_reason)
            feature_vectors: dict[str, tuple[float, ...]] = {}
            for candidate in candidates:
                vector = await self._embedding_cache.vector_for(
                    job=job,
                    candidate=candidate,
                    embedding_model_version=contract.embedding_model_version,
                    expected_dimension=contract.input_dimension,
                )
                if vector is None:
                    return await self._abstain(job, candidates, consumer, "embedding_unavailable")
                feature_vectors[candidate.candidate_id] = vector
            loaded = await self._model_loader.load(model=model, contract=contract)
            raw_scores = loaded.infer(tuple(feature_vectors[candidate.candidate_id] for candidate in candidates))
            scores = _bounded_scores(candidates, raw_scores, model.accuracy)
            scored_at = datetime.now(timezone.utc)
            await self._repository.record_scores(
                job=job,
                consumer=consumer,
                model=model,
                contract=contract,
                candidates=candidates,
                scores=scores,
                feature_vectors=feature_vectors,
                scored_at=scored_at,
            )
            return PersonalizationScoringOutcome(scores=scores, model_version=model.version_label)
        except Exception:
            # A malformed private artifact, feature/cache failure, or incompatible
            # runtime must not mutate the active assignment or synthesize a score.
            return await self._abstain(job, candidates, consumer, "runtime_abstained")

    async def _daily_gate(self, job: Job, model: ActivePersonalizationModel) -> str | None:
        if await self._repository.labeled_day_count(job) < MIN_DAILY_LABELED_DAYS:
            return "insufficient_labeled_days"
        if model.accuracy is None or model.accuracy < MIN_DAILY_ACCURACY:
            return "active_accuracy_below_threshold"
        if (
            model.expected_calibration_error is None
            or model.expected_calibration_error > MAX_EXPECTED_CALIBRATION_ERROR
        ):
            return "calibration_gate_unmet"
        return None

    async def _abstain(
        self,
        job: Job,
        candidates: Sequence[PersonalizationCandidate],
        consumer: str,
        reason: str,
    ) -> PersonalizationScoringOutcome:
        try:
            await self._repository.record_abstention(
                job=job, candidates=candidates, consumer=consumer, reason=reason,
            )
        except Exception:
            # An audit write outage cannot turn an abstention into an unsafe score.
            pass
        return PersonalizationScoringOutcome(abstained_reason=reason)
