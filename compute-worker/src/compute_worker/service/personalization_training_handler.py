"""Handler job siklus pelatihan personalisasi berkala dan promosi model."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from compute_worker.domain.job import Job, JobExecutionResult
from compute_worker.domain.personalization_training import PersonalizationTrainingError
from compute_worker.domain.router import JobContext, JobHandler
from compute_worker.service.personalization_scoring_storage import (
    SupabasePrivateModelArtifactStorage,
)
from compute_worker.service.personalization_training import (
    InsufficientPersonalizationData,
    PersonalizationDatasetBuilder,
    PersonalizationTrainer,
)
from compute_worker.service.personalization_training_storage import (
    AsyncpgPersonalizationTrainingRepository,
    training_object_key,
)


class PersonalizationTrainingJobHandler(JobHandler):
    """Menjalankan satu siklus latih, evaluasi sistem, dan promosi terkendali."""

    def __init__(
        self,
        pool_provider: Callable[[], Awaitable[Any]],
        *,
        storage_factory: Callable[[], Any] | None = None,
        trainer: PersonalizationTrainer | None = None,
    ) -> None:
        self._pool_provider = pool_provider
        self._storage_factory = storage_factory or SupabasePrivateModelArtifactStorage.from_environment
        self._trainer = trainer or PersonalizationTrainer()

    async def handle(self, job: Job, context: JobContext) -> JobExecutionResult:
        """Mengoordinasikan snapshot, pelatihan, evaluasi, dan promosi BIZ-016."""

        try:
            pool = await self._pool_provider()
        except Exception:
            return JobExecutionResult.retryable_failure("training_pool_unavailable", "worker pool is unavailable")
        repository = AsyncpgPersonalizationTrainingRepository(pool)
        try:
            dataset = await self._build_dataset(job=job, repository=repository)
        except InsufficientPersonalizationData as exc:
            return await self._skip(job=job, context=context, repository=repository, reason=exc.reason)
        except PersonalizationTrainingError as exc:
            return JobExecutionResult.terminal_failure("training_dataset_invalid", str(exc))
        except Exception:
            return JobExecutionResult.retryable_failure("training_dataset_failed", "dataset build failed")
        try:
            candidate = self._trainer.train(dataset)
            object_key = training_object_key(
                tenant_id=job.tenant_id, user_id=job.user_id, artifact_hash=candidate.artifact_hash
            )
            await self._storage_factory().put(object_key, candidate.payload)
            registry_id, state = await repository.register_and_promote(
                job=job, candidate=candidate, object_key=object_key, correlation_id=context.correlation_id
            )
            await repository.schedule_next_cycle(job=job, correlation_id=context.correlation_id)
        except Exception:
            return JobExecutionResult.retryable_failure("training_cycle_failed", "training cycle failed")
        return JobExecutionResult.success(
            metrics={
                "registry_id": str(registry_id),
                "lifecycle_state": state,
                "artifact_hash": candidate.artifact_hash,
                "dataset_hash": candidate.dataset.source_hash,
                "accuracy": candidate.metrics.accuracy,
                "precision_at_k": candidate.metrics.precision_at_k,
                "expected_calibration_error": candidate.metrics.expected_calibration_error,
                "sample_count": candidate.metrics.sample_count,
                "labeled_day_count": candidate.dataset.labeled_day_count,
            }
        )

    async def _build_dataset(self, *, job: Job, repository: AsyncpgPersonalizationTrainingRepository):
        return await PersonalizationDatasetBuilder(repository).build(job)

    async def _skip(
        self,
        *,
        job: Job,
        context: JobContext,
        repository: AsyncpgPersonalizationTrainingRepository,
        reason: str,
    ) -> JobExecutionResult:
        try:
            await repository.record_skip(job=job, reason=reason, correlation_id=context.correlation_id)
            await repository.schedule_next_cycle(job=job, correlation_id=context.correlation_id)
        except Exception:
            return JobExecutionResult.retryable_failure("training_skip_audit_failed", "skip audit failed")
        return JobExecutionResult.success(metrics={"skipped_reason": reason})


__all__ = ["PersonalizationTrainingJobHandler"]
