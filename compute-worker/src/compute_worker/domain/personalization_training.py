"""Tipe domain dan komputasi metrik pipeline pelatihan personalisasi.

Modul ini memuat kontrak dataset, pemisahan waktu, gerbang BIZ-016, serta
fungsi metrik murni agar evaluasi sistem dapat diuji tanpa menyentuh jaringan.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Mapping, Sequence
from uuid import UUID

from contracts.digests import sha256_text


TRAINING_JOB_TYPE = "personalization_model_training"
TRAINING_CYCLE_DAYS = 7
TRAIN_SPLIT_RATIO = 0.7
MIN_LABELED_DAYS = 30
MIN_ACCURACY = 0.60
MAX_CALIBRATION_ERROR = 0.10
MIN_EVALUATION_SAMPLES = 10
ACCEPT_SCORE_THRESHOLD = 7.0
RIDGE_LAMBDA = 1.0
PRECISION_AT_K = 10
MAX_DATASET_ROWS = 20000
PERSONALIZATION_ONNX_OPSET = 17
SCORE_FLOOR = 1.0
SCORE_CEILING = 10.0
LABEL_DEFINITION_VERSION = "interest-label.v1"
DATASET_VERSION = "1.0.0"
SYSTEM_EVALUATION_REF_PREFIX = "private://evaluations/system/"
CANONICAL_LABEL_SOURCES = frozenset({"triage_manual", "llm_proxy", "custom_search", "manual_arxiv"})
LEGACY_LABEL_SOURCE_ALIASES = {"manual": "triage_manual"}


class PersonalizationTrainingError(RuntimeError):
    """Dibangkitkan saat dataset atau kandidat model tidak dapat dipercaya."""


@dataclass(frozen=True)
class TrainingExampleRow:
    """Satu baris latih tervalidasi dari abstrak Inggris asli dan embedding tersimpan."""

    example_id: str
    paper_revision_id: str
    interest_score: int
    label_source: str
    offered_at: datetime
    abstract_source_hash: str
    vector: tuple[float, ...]


@dataclass(frozen=True)
class PersonalizationDataset:
    """Snapshot deterministik berisi partisi latih dan evaluasi kronologis."""

    dataset_id: str
    tenant_id: UUID
    user_id: UUID
    cutoff_at: datetime
    source_hash: str
    training_rows: tuple[TrainingExampleRow, ...]
    evaluation_rows: tuple[TrainingExampleRow, ...]
    labeled_day_count: int
    quality_findings: Mapping[str, int] = field(default_factory=dict)

    @property
    def row_count(self) -> int:
        """Menghitung total baris data pelatihan dan evaluasi."""
        return len(self.training_rows) + len(self.evaluation_rows)


@dataclass(frozen=True)
class EvaluationMetrics:
    """Metrik evaluasi yang dihitung sistem dari partisi evaluasi nyata."""

    accuracy: float
    precision_at_k: float
    expected_calibration_error: float
    sample_count: int
    label_source_breakdown: Mapping[str, int]
    evaluation_ref: str
    dataset_hash: str


@dataclass(frozen=True)
class TrainedCandidate:
    """Kandidat ONNX beserta bukti dataset dan metrik evaluasi sistem."""

    payload: bytes
    artifact_hash: str
    dataset: PersonalizationDataset
    metrics: EvaluationMetrics

    @property
    def promotion_ready(self) -> bool:
        """Menentukan apakah kandidat model memenuhi syarat untuk dipromosikan."""
        return promotion_ready(
            accuracy=self.metrics.accuracy,
            expected_calibration_error=self.metrics.expected_calibration_error,
            labeled_day_count=self.dataset.labeled_day_count,
            sample_count=self.metrics.sample_count,
        )


def promotion_ready(
    *,
    accuracy: float,
    expected_calibration_error: float,
    labeled_day_count: int,
    sample_count: int,
) -> bool:
    """Memeriksa gerbang BIZ-016 dan bukti minimum sebelum promosi model."""

    return (
        labeled_day_count >= MIN_LABELED_DAYS
        and sample_count >= MIN_EVALUATION_SAMPLES
        and accuracy >= MIN_ACCURACY
        and expected_calibration_error <= MAX_CALIBRATION_ERROR
    )


def normalize_label_source(value: object) -> str | None:
    """Menormalkan label_source kanonik beserta alias triase lama."""

    source = str(value or "").strip()
    source = LEGACY_LABEL_SOURCE_ALIASES.get(source, source)
    return source if source in CANONICAL_LABEL_SOURCES else None


def chronological_split(
    rows: Sequence[TrainingExampleRow],
) -> tuple[tuple[TrainingExampleRow, ...], tuple[TrainingExampleRow, ...]]:
    """Memisahkan baris secara kronologis dengan tie-break example_id deterministik."""

    ordered = tuple(sorted(rows, key=lambda row: (row.offered_at, row.example_id)))
    if not ordered:
        return (), ()
    training_count = max(1, int(len(ordered) * TRAIN_SPLIT_RATIO))
    training_count = min(training_count, len(ordered) - 1) if len(ordered) > 1 else len(ordered)
    return ordered[:training_count], ordered[training_count:]


def is_one_sided(rows: Sequence[TrainingExampleRow]) -> bool:
    """Menandai partisi berlabel hanya satu kelas sehingga tidak layak dievaluasi."""

    labels = {row.interest_score >= ACCEPT_SCORE_THRESHOLD for row in rows}
    return len(labels) < 2


def binary_accuracy(labels: Sequence[int], predictions: Sequence[float]) -> float:
    """Akurasi klasifikasi Terima/Tunda versus Tolak pada ambang BIZ-013."""

    if not labels or len(labels) != len(predictions):
        raise PersonalizationTrainingError("accuracy requires paired labels and predictions")
    correct = sum(
        1
        for label, prediction in zip(labels, predictions)
        if (prediction >= ACCEPT_SCORE_THRESHOLD) == (label >= ACCEPT_SCORE_THRESHOLD)
    )
    return correct / len(labels)


def precision_at_k(labels: Sequence[int], predictions: Sequence[float], k: int = PRECISION_AT_K) -> float:
    """Presisi pada k peringkat teratas berdasarkan skor prediksi."""

    if not labels or len(labels) != len(predictions):
        raise PersonalizationTrainingError("precision@k requires paired labels and predictions")
    bound = min(k, len(labels))
    ranked = sorted(range(len(labels)), key=lambda index: (-predictions[index], index))
    positive = sum(1 for index in ranked[:bound] if labels[index] >= ACCEPT_SCORE_THRESHOLD)
    return positive / bound


def expected_calibration_error(
    labels: Sequence[int], predictions: Sequence[float], *, bins: int = 10
) -> float:
    """Menghitung ECE antara probabilitas terkalibrasi dan penerimaan aktual."""

    if not labels or len(labels) != len(predictions):
        raise PersonalizationTrainingError("calibration requires paired labels and predictions")
    if bins < 1:
        raise PersonalizationTrainingError("calibration bins must be positive")
    totals = [0] * bins
    confidences = [0.0] * bins
    positives = [0] * bins
    for label, prediction in zip(labels, predictions):
        probability = max(0.0, min(1.0, (float(prediction) - 1.0) / 9.0))
        index = min(bins - 1, int(probability * bins))
        totals[index] += 1
        confidences[index] += probability
        positives[index] += 1 if label >= ACCEPT_SCORE_THRESHOLD else 0
    error = 0.0
    for index in range(bins):
        count = totals[index]
        if count == 0:
            continue
        mean_probability = confidences[index] / count
        mean_positive = positives[index] / count
        error += (count / len(labels)) * abs(mean_probability - mean_positive)
    return error


def label_source_breakdown(rows: Sequence[TrainingExampleRow]) -> dict[str, int]:
    """Menghitung jumlah baris evaluasi per sumber label tanpa menyembunyikan asal."""

    breakdown: dict[str, int] = {}
    for row in rows:
        breakdown[row.label_source] = breakdown.get(row.label_source, 0) + 1
    return dict(sorted(breakdown.items()))


def dataset_source_hash(rows: Sequence[TrainingExampleRow]) -> str:
    """Hash kanonik isi dataset untuk alamat evaluasi dan idempotensi siklus."""

    canonical = "\n".join(
        "|".join(
            (
                row.example_id,
                row.paper_revision_id,
                str(row.interest_score),
                row.label_source,
                row.offered_at.astimezone().isoformat(),
                row.abstract_source_hash,
            )
        )
        for row in sorted(rows, key=lambda row: (row.offered_at, row.example_id))
    )
    return sha256_text(canonical)


def finite_metric(value: float) -> bool:
    """Memastikan nilai metrik terbatas agar kandidat rusak tidak dipromosikan."""

    return isinstance(value, (int, float)) and math.isfinite(float(value))
