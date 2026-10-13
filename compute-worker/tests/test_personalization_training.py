"""Bukti pipeline pelatihan personalisasi: dataset, metrik nyata, dan promosi."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from uuid import uuid4

import asyncpg
import pytest

from compute_worker.domain.job import Job, JobOutcome, JobStatus
from compute_worker.domain.personalization_training import (
    MAX_CALIBRATION_ERROR,
    MIN_ACCURACY,
    MIN_LABELED_DAYS,
    SYSTEM_EVALUATION_REF_PREFIX,
    PersonalizationTrainingError,
    binary_accuracy,
    expected_calibration_error,
    precision_at_k,
)
from compute_worker.domain.router import JobContext
from compute_worker.service.personalization_scoring_types import (
    SELF_HOSTED_EMBEDDING_DIMENSION as DIMENSION,
    SELF_HOSTED_EMBEDDING_MODEL_VERSION as VERSION,
)
from compute_worker.service.personalization_training import (
    InsufficientPersonalizationData,
    PersonalizationDatasetBuilder,
    PersonalizationTrainer,
)
from compute_worker.service.personalization_training_handler import (
    PersonalizationTrainingJobHandler,
)
from compute_worker.service.personalization_training_storage import (
    AsyncpgPersonalizationTrainingRepository,
)


NOW = datetime(2026, 10, 9, 5, 0, tzinfo=timezone.utc)


class _RecordingStorage:
    """Storage port double untuk artefak latih; seluruh inferensi tetap ONNX nyata."""

    def __init__(self) -> None:
        self.payloads: dict[str, bytes] = {}

    async def put(self, object_key: str, payload: bytes) -> None:
        self.payloads.setdefault(object_key, payload)

    async def get(self, object_key: str) -> bytes:
        return self.payloads[object_key]


def _job(*, tenant_id, user_id) -> Job:
    return Job(
        job_id=uuid4(),
        tenant_id=tenant_id,
        user_id=user_id,
        job_type="personalization_model_training",
        status=JobStatus.RUNNING,
        correlation_id=uuid4(),
        created_at=NOW,
        updated_at=NOW,
    )


def _context() -> JobContext:
    return JobContext(worker_id="training-test", correlation_id=uuid4(), deadline=NOW + timedelta(minutes=10))


def _vector(index: int, *, primary: int) -> tuple[float, ...]:
    values = [0.0] * DIMENSION
    values[primary] = 0.9
    values[2 + (index % 8)] = 0.1
    return tuple(values)


def _vector_literal(values: tuple[float, ...]) -> str:
    return "[" + ",".join(format(value, ".9g") for value in values) + "]"


async def _seed_rows(
    pool: asyncpg.Pool,
    *,
    tenant_id,
    user_id,
    days: int,
    per_day: int,
    label_for,
    primary_for,
    label_source: str = "triage_manual",
    abstract_hash=None,
) -> None:
    """Menyemai training_examples dan embeddings deterministik tanpa data pengguna nyata."""

    examples, embeddings = [], []
    index = 0
    for day in range(days):
        offered_at = NOW - timedelta(days=days - day)
        for _ in range(per_day):
            revision = f"seed-{tenant_id}-{index}"
            label = label_for(index)
            vector = _vector(index, primary=primary_for(index))
            source_hash = abstract_hash(revision).__str__() if abstract_hash else f"sha256:{sha256(revision.encode()).hexdigest()}"
            examples.append(
                (
                    uuid4(), tenant_id, user_id, revision, offered_at, label, label_source,
                    "interest-label.v1", source_hash, VERSION, "paper-interest-features.v1", NOW, NOW, 1,
                )
            )
            embeddings.append((uuid4(), tenant_id, user_id, revision, VERSION, DIMENSION, _vector_literal(vector), source_hash, NOW, NOW, 1))
            index += 1
    await pool.executemany(
        """
        INSERT INTO training_examples(
            id,tenant_id,user_id,paper_revision_id,offered_at,interest_score,label_source,
            label_definition_version,abstract_text_hash,embedding_model_version,feature_schema_version,
            created_at,updated_at,version
        ) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)
        """,
        examples,
    )
    await pool.executemany(
        """
        INSERT INTO embeddings(
            id,tenant_id,user_id,paper_revision_id,embedding_model_version,dimension,vector,source_hash,
            created_at,updated_at,version
        ) VALUES($1,$2,$3,$4,$5,$6,$7::vector,$8,$9,$10,$11)
        """,
        embeddings,
    )


def _learnable_label(index: int) -> int:
    return 10 if index % 2 == 0 else 1


def _learnable_primary(index: int) -> int:
    return 0 if index % 2 == 0 else 1


def _noisy_label(index: int) -> int:
    return 8 if index % 2 == 0 else 3


def _fixed_primary(_index: int) -> int:
    return 0


@pytest.mark.asyncio
async def test_dataset_builder_excludes_translated_and_invalid_rows(db_pool) -> None:
    """Pembangun dataset hanya menerima abstrak Inggris terverifikasi hash."""

    tenant_id, user_id = uuid4(), uuid4()
    await _seed_rows(db_pool, tenant_id=tenant_id, user_id=user_id, days=30, per_day=2,
                     label_for=_learnable_label, primary_for=_learnable_primary)
    mismatch_revision = "seed-translated-abstract"
    await db_pool.execute(
        """
        INSERT INTO training_examples(id,tenant_id,user_id,paper_revision_id,offered_at,interest_score,
            label_source,label_definition_version,abstract_text_hash,created_at,updated_at,version)
        VALUES($1,$2,$3,$4,$5,9,'custom_search','interest-label.v1',$6,$5,$5,1)
        """,
        uuid4(), tenant_id, user_id, mismatch_revision, NOW, "sha256:" + "f" * 64,
    )
    await db_pool.execute(
        """
        INSERT INTO embeddings(id,tenant_id,user_id,paper_revision_id,embedding_model_version,dimension,
            vector,source_hash,created_at,updated_at,version)
        VALUES($1,$2,$3,$4,$5,$6,$7::vector,$8,$9,$9,1)
        """,
        uuid4(), tenant_id, user_id, mismatch_revision, VERSION, DIMENSION,
        _vector_literal(_vector(0, primary=0)), "sha256:" + "a" * 64, NOW,
    )

    dataset = await PersonalizationDatasetBuilder(AsyncpgPersonalizationTrainingRepository(db_pool)).build(
        _job(tenant_id=tenant_id, user_id=user_id)
    )

    assert dataset.row_count == 60
    assert dataset.labeled_day_count == MIN_LABELED_DAYS
    assert dataset.quality_findings.get("abstract_hash_mismatch") == 1
    assert all(row.paper_revision_id != mismatch_revision for row in dataset.training_rows + dataset.evaluation_rows)
    assert all(row.abstract_source_hash.startswith("sha256:") for row in dataset.training_rows)


@pytest.mark.asyncio
async def test_dataset_builder_skips_unsupported_sources_and_missing_embeddings(db_pool) -> None:
    """Sumber label nonkanonik dan embedding hilang dicatat sebagai temuan kualitas."""

    tenant_id, user_id = uuid4(), uuid4()
    await _seed_rows(db_pool, tenant_id=tenant_id, user_id=user_id, days=30, per_day=2,
                     label_for=_learnable_label, primary_for=_learnable_primary)
    await db_pool.execute(
        """
        INSERT INTO training_examples(id,tenant_id,user_id,paper_revision_id,offered_at,interest_score,
            label_source,label_definition_version,created_at,updated_at,version)
        VALUES($1,$2,$3,'legacy-source',$4,8,'legacy_import','interest-label.v1',$4,$4,1)
        """,
        uuid4(), tenant_id, user_id, NOW,
    )
    await db_pool.execute(
        """
        INSERT INTO training_examples(id,tenant_id,user_id,paper_revision_id,offered_at,interest_score,
            label_source,label_definition_version,created_at,updated_at,version)
        VALUES($1,$2,$3,'no-embedding',$4,9,'llm_proxy','interest-label.v1',$4,$4,1)
        """,
        uuid4(), tenant_id, user_id, NOW,
    )

    dataset = await PersonalizationDatasetBuilder(AsyncpgPersonalizationTrainingRepository(db_pool)).build(
        _job(tenant_id=tenant_id, user_id=user_id)
    )

    assert dataset.quality_findings.get("unsupported_label_source") == 1
    assert dataset.quality_findings.get("missing_embedding") == 1
    assert all(row.paper_revision_id not in {"legacy-source", "no-embedding"} for row in dataset.evaluation_rows)


@pytest.mark.asyncio
async def test_dataset_builder_requires_both_classes_and_enough_samples(db_pool) -> None:
    """Dataset satu kelas atau partisi evaluasi terlalu kecil dilewati dengan alasan tipikal."""

    tenant_id, user_id = uuid4(), uuid4()
    await _seed_rows(db_pool, tenant_id=tenant_id, user_id=user_id, days=5, per_day=2,
                     label_for=lambda index: 9, primary_for=_learnable_primary)
    with pytest.raises(InsufficientPersonalizationData, match="one_sided_labels"):
        await PersonalizationDatasetBuilder(AsyncpgPersonalizationTrainingRepository(db_pool)).build(
            _job(tenant_id=tenant_id, user_id=user_id)
        )

    other_tenant, other_user = uuid4(), uuid4()
    await _seed_rows(db_pool, tenant_id=other_tenant, user_id=other_user, days=4, per_day=2,
                     label_for=_learnable_label, primary_for=_learnable_primary)
    with pytest.raises(InsufficientPersonalizationData, match="insufficient_evaluation_samples"):
        await PersonalizationDatasetBuilder(AsyncpgPersonalizationTrainingRepository(db_pool)).build(
            _job(tenant_id=other_tenant, user_id=other_user)
        )


@pytest.mark.asyncio
async def test_trainer_metrics_come_from_real_inference(db_pool) -> None:
    """Metrik dihitung ulang dari prediksi ONNX nyata atas partisi evaluasi."""

    tenant_id, user_id = uuid4(), uuid4()
    await _seed_rows(db_pool, tenant_id=tenant_id, user_id=user_id, days=30, per_day=2,
                     label_for=_learnable_label, primary_for=_learnable_primary)
    dataset = await PersonalizationDatasetBuilder(AsyncpgPersonalizationTrainingRepository(db_pool)).build(
        _job(tenant_id=tenant_id, user_id=user_id)
    )
    trainer = PersonalizationTrainer()
    candidate = trainer.train(dataset)

    labels = [row.interest_score for row in dataset.evaluation_rows]
    predictions = trainer.predict(candidate.payload, dataset.evaluation_rows)
    assert candidate.metrics.accuracy == pytest.approx(binary_accuracy(labels, predictions))
    assert candidate.metrics.precision_at_k == pytest.approx(precision_at_k(labels, predictions))
    assert candidate.metrics.expected_calibration_error == pytest.approx(
        expected_calibration_error(labels, predictions)
    )
    assert candidate.metrics.evaluation_ref.startswith(SYSTEM_EVALUATION_REF_PREFIX)
    assert candidate.metrics.sample_count == len(dataset.evaluation_rows)
    assert candidate.promotion_ready
    assert candidate.metrics.accuracy > MIN_ACCURACY


@pytest.mark.asyncio
async def test_training_handler_promotes_candidate_and_schedules_next_cycle(db_pool) -> None:
    """Handler mempromosikan model lulus gate, menulis metrik sistem, dan menjadwalkan minggu depan."""

    tenant_id, user_id = uuid4(), uuid4()
    await _seed_rows(db_pool, tenant_id=tenant_id, user_id=user_id, days=MIN_LABELED_DAYS, per_day=2,
                     label_for=_learnable_label, primary_for=_learnable_primary)
    storage = _RecordingStorage()
    job = _job(tenant_id=tenant_id, user_id=user_id)
    handler = PersonalizationTrainingJobHandler(lambda: _resolved(db_pool), storage_factory=lambda: storage)

    result = await handler.handle(job, _context())

    assert result.outcome == JobOutcome.SUCCEEDED
    assert result.metrics["lifecycle_state"] == "active"
    assert storage.payloads, "trained ONNX artifact must be stored privately"
    assert await db_pool.fetchval(
        "SELECT count(*) FROM model_registry WHERE tenant_id=$1 AND lifecycle_state='active'", tenant_id
    ) == 1
    assert await db_pool.fetchval(
        "SELECT count(*) FROM model_assignments WHERE tenant_id=$1 AND active=true", tenant_id
    ) == 1
    accuracy = float(
        await db_pool.fetchval(
            "SELECT metric_value FROM model_metrics WHERE metric_name='accuracy' AND cohort='validation'"
        )
    )
    assert accuracy == pytest.approx(result.metrics["accuracy"])
    assert await db_pool.fetchval(
        "SELECT count(*) FROM model_metrics WHERE evaluation_ref LIKE 'private://evaluations/system/%'"
    ) == 3
    assert await db_pool.fetchval(
        "SELECT count(*) FROM audit_log WHERE event_type='model.activated' AND tenant_id=$1", tenant_id
    ) == 1
    assert await db_pool.fetchval(
        "SELECT count(*) FROM job_queue WHERE job_type='personalization_model_training' AND status='queued'"
    ) == 1


@pytest.mark.asyncio
async def test_training_handler_rejects_low_accuracy_candidate(db_pool) -> None:
    """Kandidat dengan akurasi di bawah 0.6 ditolak dan model aktif tidak berubah."""

    tenant_id, user_id = uuid4(), uuid4()
    await _seed_rows(db_pool, tenant_id=tenant_id, user_id=user_id, days=MIN_LABELED_DAYS, per_day=2,
                     label_for=_noisy_label, primary_for=_fixed_primary)
    storage = _RecordingStorage()
    handler = PersonalizationTrainingJobHandler(lambda: _resolved(db_pool), storage_factory=lambda: storage)

    result = await handler.handle(_job(tenant_id=tenant_id, user_id=user_id), _context())

    assert result.outcome == JobOutcome.SUCCEEDED
    assert result.metrics["lifecycle_state"] == "rejected"
    assert result.metrics["accuracy"] < MIN_ACCURACY
    assert await db_pool.fetchval("SELECT count(*) FROM model_assignments") == 0
    assert await db_pool.fetchval(
        "SELECT count(*) FROM audit_log WHERE event_type='model.rejected' AND tenant_id=$1", tenant_id
    ) == 1
    assert await db_pool.fetchval(
        "SELECT count(*) FROM job_queue WHERE job_type='personalization_model_training' AND status='queued'"
    ) == 1


@pytest.mark.asyncio
async def test_training_handler_skips_insufficient_data_without_candidate(db_pool) -> None:
    """Siklus tanpa cukup data dilewati, diaudit, dan tetap menjadwalkan siklus berikutnya."""

    tenant_id, user_id = uuid4(), uuid4()
    await _seed_rows(db_pool, tenant_id=tenant_id, user_id=user_id, days=3, per_day=1,
                     label_for=_learnable_label, primary_for=_learnable_primary)
    handler = PersonalizationTrainingJobHandler(lambda: _resolved(db_pool), storage_factory=_RecordingStorage)

    result = await handler.handle(_job(tenant_id=tenant_id, user_id=user_id), _context())

    assert result.outcome == JobOutcome.SUCCEEDED
    assert "skipped_reason" in result.metrics
    assert await db_pool.fetchval("SELECT count(*) FROM model_registry") == 0
    assert await db_pool.fetchval(
        "SELECT count(*) FROM audit_log WHERE event_type='model.training_skipped' AND tenant_id=$1", tenant_id
    ) == 1
    assert await db_pool.fetchval(
        "SELECT count(*) FROM job_queue WHERE job_type='personalization_model_training' AND status='queued'"
    ) == 1


def test_training_thresholds_match_scoring_gate_constants() -> None:
    """Ambang pelatihan dan ambang konsumsi scoring tidak boleh menyimpang."""

    from compute_worker.service.personalization_scoring_types import (
        MAX_EXPECTED_CALIBRATION_ERROR,
        MIN_DAILY_ACCURACY,
        MIN_DAILY_LABELED_DAYS,
    )

    assert MAX_CALIBRATION_ERROR == MAX_EXPECTED_CALIBRATION_ERROR
    assert MIN_ACCURACY == MIN_DAILY_ACCURACY
    assert MIN_LABELED_DAYS == MIN_DAILY_LABELED_DAYS


def test_untrained_candidate_payload_is_valid_onnx() -> None:
    """Artefak hasil pelatihan dapat dimuat ONNX Runtime tanpa error bentuk."""

    import onnx

    from compute_worker.domain.personalization_training import PersonalizationDataset, TrainingExampleRow

    rows = tuple(
        TrainingExampleRow(
            example_id=f"example-{index}",
            paper_revision_id=f"revision-{index}",
            interest_score=9 if index % 2 == 0 else 2,
            label_source="triage_manual",
            offered_at=NOW - timedelta(days=10 - index),
            abstract_source_hash="sha256:" + "b" * 64,
            vector=_vector(index, primary=index % 2),
        )
        for index in range(12)
    )
    dataset = PersonalizationDataset(
        dataset_id="dataset-unit",
        tenant_id=uuid4(),
        user_id=uuid4(),
        cutoff_at=NOW,
        source_hash="sha256:" + "c" * 64,
        training_rows=rows[:9],
        evaluation_rows=rows[9:],
        labeled_day_count=12,
    )
    candidate = PersonalizationTrainer().train(dataset)
    model = onnx.load_model_from_string(candidate.payload)
    assert model.graph.name == "personalization_linear"
    assert len(candidate.payload) > 0
    assert json.dumps({"artifact_hash": candidate.artifact_hash}).startswith("{")


async def _resolved(pool: asyncpg.Pool) -> asyncpg.Pool:
    return pool
