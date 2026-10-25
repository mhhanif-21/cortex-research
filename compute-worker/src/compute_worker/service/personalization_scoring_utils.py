"""Fungsi bantu kontrak fitur dan parsing nilai untuk personalization scoring."""

from __future__ import annotations

import json
import math
import re
from typing import Any, Mapping, Sequence

from compute_worker.service.personalization_scoring_types import (
    FEATURE_SCHEMA_VERSION,
    OUTPUT_SCHEMA_VERSION,
    SELF_HOSTED_EMBEDDING_DIMENSION,
    SELF_HOSTED_EMBEDDING_MODEL_VERSION,
    ActivePersonalizationModel,
    ModelFeatureContract,
    PersonalizationCandidate,
    PersonalizationScore,
    PersonalizationScoringError,
)


_HASH_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")


def _feature_contract(
    model: ActivePersonalizationModel,
) -> tuple[ModelFeatureContract | None, str | None]:
    """Memvalidasi kesesuaian kontrak fitur embedding dengan model personalisasi."""
    manifest = model.manifest
    input_dimension = _positive_int(manifest.get("input_dimension"))
    output_dimension = _positive_int(manifest.get("output_dimension"))
    embedding_model_version = manifest.get("embedding_model_version")
    if (
        manifest.get("input_schema_version") != FEATURE_SCHEMA_VERSION
        or manifest.get("output_schema_version") != OUTPUT_SCHEMA_VERSION
        or manifest.get("format") != "onnx"
        or manifest.get("sha256") != model.artifact_hash
        or not isinstance(embedding_model_version, str)
        or input_dimension is None
        or output_dimension != 1
        or not _HASH_PATTERN.fullmatch(model.artifact_hash)
    ):
        return None, "model_contract_invalid"
    if embedding_model_version != SELF_HOSTED_EMBEDDING_MODEL_VERSION:
        return None, "embedding_model_version_unavailable"
    if input_dimension != SELF_HOSTED_EMBEDDING_DIMENSION:
        return None, "embedding_dimension_unavailable"
    return ModelFeatureContract(embedding_model_version=embedding_model_version, input_dimension=input_dimension), None


def _bounded_scores(
    candidates: Sequence[PersonalizationCandidate],
    raw_scores: Sequence[float],
    accuracy: float | None,
) -> tuple[PersonalizationScore, ...]:
    """Memvalidasi skor inferensi agar tetap finite dan berada pada rentang yang sah."""
    if len(raw_scores) != len(candidates):
        raise PersonalizationScoringError("ONNX output count is invalid")
    bounded = tuple(max(1.0, min(10.0, float(value))) for value in raw_scores)
    lowest, highest = min(bounded), max(bounded)
    confidence = max(0.0, min(1.0, accuracy if accuracy is not None else 0.0))
    return tuple(
        PersonalizationScore(
            candidate_id=candidate.candidate_id,
            predicted_interest_score=round(value, 6),
            rank_score=round((value - lowest) / (highest - lowest), 6) if highest > lowest else 1.0,
            confidence=round(confidence, 6),
        )
        for candidate, value in zip(candidates, bounded)
    )


def _mapping(value: Any) -> Mapping[str, Any] | None:
    """Mengubah nilai JSON tersimpan menjadi pemetaan konfigurasi model."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return None
    return dict(value) if isinstance(value, Mapping) else None


def _optional_float(value: Any) -> float | None:
    """Mengubah nilai numerik opsional menjadi float yang tervalidasi."""
    if value is None or isinstance(value, bool):
        return None
    try:
        converted = float(value)
    except (TypeError, ValueError):
        return None
    return converted if math.isfinite(converted) else None


def _positive_int(value: Any) -> int | None:
    """Memvalidasi dimensi atau batas konfigurasi sebagai bilangan bulat positif."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _last_dimension(shape: Sequence[Any]) -> int | None:
    """Membaca dimensi fitur terakhir dari bentuk tensor model."""
    if not shape:
        return None
    return _positive_int(shape[-1])


def _vector_literal(vector: Sequence[float]) -> str:
    """Menyerialkan vektor numerik ke literal pgvector untuk query database."""
    return "[" + ",".join(format(value, ".9g") for value in vector) + "]"


def _parse_vector(value: Any, expected_dimension: int) -> tuple[float, ...] | None:
    """Memulihkan vektor numerik dari nilai pgvector atau representasi tersimpan."""
    if isinstance(value, str):
        normalized = value.strip().removeprefix("[").removesuffix("]")
        parts = [] if not normalized else normalized.split(",")
    elif isinstance(value, Sequence):
        parts = list(value)
    else:
        return None
    if len(parts) != expected_dimension:
        return None
    parsed = tuple(_optional_float(part) for part in parts)
    if any(item is None for item in parsed):
        return None
    vector = tuple(float(item) for item in parsed if item is not None)
    return vector if all(math.isfinite(item) for item in vector) else None
