"""Pembentuk dataset dan pelatih model personalisasi berbasis data sistem."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from typing import Any, Mapping, Sequence

import numpy as np
import onnxruntime as ort
from onnx import TensorProto, helper

from compute_worker.domain.job import Job
from compute_worker.domain.personalization_training import (
    CANONICAL_LABEL_SOURCES,
    MIN_EVALUATION_SAMPLES,
    PERSONALIZATION_ONNX_OPSET,
    RIDGE_LAMBDA,
    SCORE_CEILING,
    SCORE_FLOOR,
    SYSTEM_EVALUATION_REF_PREFIX,
    EvaluationMetrics,
    PersonalizationDataset,
    PersonalizationTrainingError,
    TrainingExampleRow,
    TrainedCandidate,
    binary_accuracy,
    chronological_split,
    dataset_source_hash,
    expected_calibration_error,
    is_one_sided,
    label_source_breakdown,
    normalize_label_source,
    precision_at_k,
)
from compute_worker.service.personalization_scoring_types import (
    FEATURE_SCHEMA_VERSION,
    OUTPUT_SCHEMA_VERSION,
    SELF_HOSTED_EMBEDDING_DIMENSION,
    SELF_HOSTED_EMBEDDING_MODEL_VERSION,
)
from compute_worker.service.personalization_scoring_utils import _parse_vector


class InsufficientPersonalizationData(PersonalizationTrainingError):
    """Menandai siklus latih yang dilewati karena data tidak layak secara tipikal."""

    def __init__(self, reason: str) -> None:
        """Menetapkan pesan dan metadata kegagalan InsufficientPersonalizationData dari parameter konstruktor."""
        super().__init__(reason)
        self.reason = reason


class PersonalizationDatasetBuilder:
    """Membangun snapshot latih/evaluasi deterministik dari repositori sistem."""

    def __init__(self, repository: Any) -> None:
        """Mengikat repository untuk operasi PersonalizationDatasetBuilder."""
        self._repository = repository

    async def build(self, job: Job, *, cutoff_at: datetime | None = None) -> PersonalizationDataset:
        """Memvalidasi baris sistem lalu memisahkannya secara kronologis."""

        cutoff = cutoff_at or datetime.now(timezone.utc)
        records = await self._repository.fetch_candidate_rows(
            job=job,
            embedding_model_version=SELF_HOSTED_EMBEDDING_MODEL_VERSION,
            dimension=SELF_HOSTED_EMBEDDING_DIMENSION,
        )
        rows, findings = self._validate_rows(records)
        deleted = await self._repository.count_deleted_examples(job=job)
        if deleted:
            findings["deleted"] = deleted
        if not rows:
            raise InsufficientPersonalizationData("no_usable_rows")
        if is_one_sided(rows):
            raise InsufficientPersonalizationData("one_sided_labels")
        training_rows, evaluation_rows = chronological_split(rows)
        if not training_rows or not evaluation_rows:
            raise InsufficientPersonalizationData("evaluation_partition_empty")
        if is_one_sided(evaluation_rows):
            raise InsufficientPersonalizationData("evaluation_partition_one_sided")
        if len(evaluation_rows) < MIN_EVALUATION_SAMPLES:
            raise InsufficientPersonalizationData("insufficient_evaluation_samples")
        labeled_days = len({row.offered_at.astimezone(timezone.utc).date() for row in rows})
        return PersonalizationDataset(
            dataset_id=f"dataset-{job.user_id}-{cutoff.date().isoformat()}",
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            cutoff_at=cutoff,
            source_hash=dataset_source_hash(rows),
            training_rows=tuple(training_rows),
            evaluation_rows=tuple(evaluation_rows),
            labeled_day_count=labeled_days,
            quality_findings=dict(sorted(findings.items())),
        )

    @staticmethod
    def _validate_rows(records: Sequence[Mapping[str, Any]]) -> tuple[list[TrainingExampleRow], dict[str, int]]:
        """Memvalidasi label, waktu dan embedding sebelum membentuk dataset pelatihan."""
        rows: list[TrainingExampleRow] = []
        findings: dict[str, int] = {}
        for record in records:
            score = record.get("interest_score")
            if not isinstance(score, int) or isinstance(score, bool) or not 1 <= score <= 10:
                findings["invalid_score"] = findings.get("invalid_score", 0) + 1
                continue
            source = normalize_label_source(record.get("label_source"))
            if source is None or source not in CANONICAL_LABEL_SOURCES:
                findings["unsupported_label_source"] = findings.get("unsupported_label_source", 0) + 1
                continue
            vector_text = record.get("vector_text")
            if vector_text is None:
                findings["missing_embedding"] = findings.get("missing_embedding", 0) + 1
                continue
            abstract_hash = record.get("abstract_text_hash")
            embedding_hash = str(record.get("embedding_source_hash") or "")
            if abstract_hash and str(abstract_hash) != embedding_hash:
                # Hash tidak selaras menandakan vektor bukan berasal dari abstrak Inggris tercatat.
                findings["abstract_hash_mismatch"] = findings.get("abstract_hash_mismatch", 0) + 1
                continue
            vector = _parse_vector(vector_text, SELF_HOSTED_EMBEDDING_DIMENSION)
            if vector is None:
                findings["malformed_embedding"] = findings.get("malformed_embedding", 0) + 1
                continue
            rows.append(
                TrainingExampleRow(
                    example_id=str(record["example_id"]),
                    paper_revision_id=str(record["paper_revision_id"]),
                    interest_score=int(score),
                    label_source=source,
                    offered_at=record["offered_at"],
                    abstract_source_hash=embedding_hash or f"sha256:{sha256(str(record['paper_revision_id']).encode()).hexdigest()}",
                    vector=vector,
                )
            )
        return rows, findings


class PersonalizationTrainer:
    """Melatih regresi ridge deterministik, mengekspor ONNX, dan mengevaluasinya."""

    def train(self, dataset: PersonalizationDataset) -> TrainedCandidate:
        """Melatih bobot dari partisi latih lalu mengevaluasi partisi uji."""

        payload = self._export_onnx(dataset.training_rows)
        artifact_hash = "sha256:" + sha256(payload).hexdigest()
        metrics = self.evaluate(payload, dataset)
        return TrainedCandidate(
            payload=payload, artifact_hash=artifact_hash, dataset=dataset, metrics=metrics
        )

    def evaluate(self, payload: bytes, dataset: PersonalizationDataset) -> EvaluationMetrics:
        """Menghitung akurasi, precision@k, dan kalibrasi dari inferensi nyata."""

        rows = dataset.evaluation_rows
        labels = [row.interest_score for row in rows]
        predictions = self.predict(payload, rows)
        metrics = EvaluationMetrics(
            accuracy=binary_accuracy(labels, predictions),
            precision_at_k=precision_at_k(labels, predictions),
            expected_calibration_error=expected_calibration_error(labels, predictions),
            sample_count=len(rows),
            label_source_breakdown=label_source_breakdown(rows),
            evaluation_ref=f"{SYSTEM_EVALUATION_REF_PREFIX}{dataset.source_hash.removeprefix('sha256:')}",
            dataset_hash=dataset.source_hash,
        )
        return metrics

    def predict(self, payload: bytes, rows: Sequence[TrainingExampleRow]) -> tuple[float, ...]:
        """Menjalankan artefak ONNX atas vektor fitur evaluasi tanpa jaringan."""

        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        session = ort.InferenceSession(payload, sess_options=options, providers=["CPUExecutionProvider"])
        input_name = session.get_inputs()[0].name
        matrix = np.asarray([row.vector for row in rows], dtype=np.float32)
        if matrix.ndim != 2 or matrix.shape[1] != SELF_HOSTED_EMBEDDING_DIMENSION:
            raise PersonalizationTrainingError("evaluation feature matrix is invalid")
        try:
            output = session.run(None, {input_name: matrix})[0]
        except Exception as exc:
            raise PersonalizationTrainingError("candidate ONNX inference failed") from exc
        values = np.asarray(output, dtype=np.float64).reshape(-1)
        if values.shape[0] != len(rows) or not np.all(np.isfinite(values)):
            raise PersonalizationTrainingError("candidate ONNX output is invalid")
        return tuple(float(value) for value in values)

    @staticmethod
    def _export_onnx(rows: Sequence[TrainingExampleRow]) -> bytes:
        """Mengekspor koefisien model terlatih menjadi graph ONNX yang dapat diinferensikan."""
        dimension = SELF_HOSTED_EMBEDDING_DIMENSION
        features = np.asarray([row.vector for row in rows], dtype=np.float64)
        targets = np.asarray([row.interest_score for row in rows], dtype=np.float64)
        if features.ndim != 2 or features.shape[1] != dimension:
            raise PersonalizationTrainingError("training feature matrix is invalid")
        design = np.hstack([features, np.ones((features.shape[0], 1), dtype=np.float64)])
        gram = design.T @ design + RIDGE_LAMBDA * np.eye(dimension + 1, dtype=np.float64)
        try:
            solution = np.linalg.solve(gram, design.T @ targets)
        except np.linalg.LinAlgError as exc:
            raise PersonalizationTrainingError("ridge training did not converge") from exc
        weights = solution[:dimension].astype(np.float32).reshape(dimension, 1)
        bias = np.asarray([solution[dimension]], dtype=np.float32)
        input_info = helper.make_tensor_value_info("features", TensorProto.FLOAT, [None, dimension])
        output_info = helper.make_tensor_value_info("score", TensorProto.FLOAT, [None, 1])
        weight_tensor = helper.make_tensor("weights", TensorProto.FLOAT, [dimension, 1], weights.reshape(-1))
        bias_tensor = helper.make_tensor("bias", TensorProto.FLOAT, [1], bias)
        minimum = helper.make_tensor("clip_min", TensorProto.FLOAT, [], [SCORE_FLOOR])
        maximum = helper.make_tensor("clip_max", TensorProto.FLOAT, [], [SCORE_CEILING])
        graph = helper.make_graph(
            [
                helper.make_node("Gemm", ["features", "weights", "bias"], ["raw_score"]),
                helper.make_node("Clip", ["raw_score", "clip_min", "clip_max"], ["score"]),
            ],
            "personalization_linear",
            [input_info],
            [output_info],
            [weight_tensor, bias_tensor, minimum, maximum],
        )
        model = helper.make_model(graph, opset_imports=[helper.make_operatorsetid("", PERSONALIZATION_ONNX_OPSET)])
        model.ir_version = 9
        return model.SerializeToString()


__all__ = [
    "FEATURE_SCHEMA_VERSION",
    "InsufficientPersonalizationData",
    "OUTPUT_SCHEMA_VERSION",
    "PersonalizationDatasetBuilder",
    "PersonalizationTrainer",
    "SELF_HOSTED_EMBEDDING_DIMENSION",
    "SELF_HOSTED_EMBEDDING_MODEL_VERSION",
]
