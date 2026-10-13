"""Loader ONNX terbatas dengan cache LRU untuk personalization scoring."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha256
import math
from typing import Sequence

import numpy as np
import onnxruntime as ort

from compute_worker.service.personalization_scoring_types import (
    MAX_LOADED_MODELS,
    ActivePersonalizationModel,
    ModelFeatureContract,
    PersonalizationScoringError,
    PrivateModelArtifactStorage,
)
from compute_worker.service.personalization_scoring_utils import _last_dimension


@dataclass(frozen=True)
class _LoadedOnnxModel:
    session: ort.InferenceSession
    input_name: str
    output_name: str
    input_dimension: int

    def infer(self, features: Sequence[tuple[float, ...]]) -> tuple[float, ...]:
        matrix = np.asarray(features, dtype=np.float32)
        if matrix.shape != (len(features), self.input_dimension):
            raise PersonalizationScoringError("ONNX input tensor shape is invalid")
        try:
            output = self.session.run([self.output_name], {self.input_name: matrix})[0]
        except Exception as exc:
            raise PersonalizationScoringError("ONNX inference failed") from exc
        values = np.asarray(output)
        if values.shape != (len(features), 1):
            raise PersonalizationScoringError("ONNX output tensor shape is invalid")
        result = tuple(float(value) for value in values[:, 0])
        if not all(math.isfinite(value) for value in result):
            raise PersonalizationScoringError("ONNX output contains a non-finite score")
        return result


class BoundedOnnxModelLoader:
    """Small LRU cache keyed by immutable assignment and artifact-hash evidence."""

    def __init__(self, storage: PrivateModelArtifactStorage) -> None:
        self._storage = storage
        self._models: OrderedDict[str, _LoadedOnnxModel] = OrderedDict()

    async def load(self, *, model: ActivePersonalizationModel, contract: ModelFeatureContract) -> _LoadedOnnxModel:
        """Memuat model ONNX dengan cache berbatas dan validasi kontrak fitur."""
        cache_key = f"{model.assignment_id}:{model.artifact_hash}"
        cached = self._models.get(cache_key)
        if cached is not None:
            self._models.move_to_end(cache_key)
            return cached
        payload = await self._storage.get(model.object_key)
        if "sha256:" + sha256(payload).hexdigest() != model.artifact_hash:
            raise PersonalizationScoringError("active model artifact hash does not match assignment evidence")
        try:
            session = ort.InferenceSession(payload, providers=["CPUExecutionProvider"])
        except Exception as exc:
            raise PersonalizationScoringError("active model is incompatible with ONNX Runtime") from exc
        inputs, outputs = session.get_inputs(), session.get_outputs()
        if len(inputs) != 1 or len(outputs) != 1:
            raise PersonalizationScoringError("active model must have exactly one input and output")
        input_meta, output_meta = inputs[0], outputs[0]
        if (
            input_meta.type != "tensor(float)"
            or output_meta.type != "tensor(float)"
            or _last_dimension(input_meta.shape) != contract.input_dimension
            or _last_dimension(output_meta.shape) != 1
        ):
            raise PersonalizationScoringError("active model tensor contract is incompatible")
        loaded = _LoadedOnnxModel(
            session=session,
            input_name=input_meta.name,
            output_name=output_meta.name,
            input_dimension=contract.input_dimension,
        )
        self._models[cache_key] = loaded
        self._models.move_to_end(cache_key)
        while len(self._models) > MAX_LOADED_MODELS:
            self._models.popitem(last=False)
        return loaded
