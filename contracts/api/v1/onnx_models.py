"""Kontrak intake, validasi, dan aktivasi model ONNX personalisasi."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from .base import ApiContractModel, CONTRACT_VERSION


class OnnxModelManifest(ApiContractModel):
    """Metadata ONNX tervalidasi tanpa menyertakan byte model atau rahasia."""

    contract_version: Literal["core.v1"] = CONTRACT_VERSION
    artifact_id: str = Field(min_length=1, max_length=128)
    artifact_version: str = Field(min_length=1, max_length=64)
    tenant_id: UUID
    user_id: UUID
    format: Literal["onnx"] = "onnx"
    onnx_opset: int = Field(ge=1, le=22)
    runtime: str = Field(pattern=r"^onnxruntime-1\.[0-9]+$")
    input_schema_version: Literal["paper-interest-features.v1"]
    embedding_model_version: str = Field(min_length=1, max_length=128)
    output_schema_version: Literal["personalization-output.v1"]
    input_dimension: int = Field(ge=1, le=8192)
    output_dimension: int = Field(ge=1, le=16)
    sha256: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    metrics_ref: str = Field(pattern=r"^private://")
    created_at: datetime


class OnnxModelMetrics(ApiContractModel):
    """Bukti evaluasi immutable yang wajib sebelum kandidat diregistrasi."""

    accuracy: float = Field(ge=0, le=1)
    precision_at_k: float = Field(ge=0, le=1)
    expected_calibration_error: float = Field(ge=0, le=1)
    sample_count: int = Field(ge=1)
    evaluation_ref: str = Field(pattern=r"^private://")


class OnnxModelUploadCommand(ApiContractModel):
    """Command intake berkas ONNX terkarantina beserta manifest tervalidasi."""

    contract_version: Literal["core.v1"] = CONTRACT_VERSION
    tenant_id: UUID
    user_id: UUID
    upload_id: UUID
    content_type: Literal["application/onnx"]
    byte_size: int = Field(gt=0, le=256 * 1024 * 1024)
    manifest: OnnxModelManifest
    metrics: OnnxModelMetrics

    @model_validator(mode="after")
    def require_matching_manifest_scope(self) -> "OnnxModelUploadCommand":
        """Memvalidasi cakupan tenant dan user pada manifest sesuai perintah unggah."""
        if (self.tenant_id, self.user_id) != (self.manifest.tenant_id, self.manifest.user_id):
            raise ValueError("manifest tenant_id and user_id must match the upload scope")
        return self


class OnnxModelActivationCommand(ApiContractModel):
    """Command aktivasi atomik per pengguna untuk artefak yang telah tervalidasi."""

    contract_version: Literal["core.v1"] = CONTRACT_VERSION
    tenant_id: UUID
    user_id: UUID
    artifact_id: str = Field(min_length=1, max_length=128)
    artifact_version: str = Field(min_length=1, max_length=64)
    expected_previous_assignment_version: int = Field(ge=0)


class OnnxModelStatus(ApiContractModel):
    """Status siklus hidup yang sudah diredaksi tanpa byte model atau manifest."""

    artifact_id: str
    artifact_version: str
    lifecycle_state: Literal[
        "quarantined", "validated", "registered", "active", "rolled_back", "revoked", "rejected"
    ]
    active: bool
    assignment_version: int | None = Field(default=None, ge=1)


class OnnxModelStatusPage(ApiContractModel):
    """Ringkasan siklus hidup milik satu pengguna tanpa byte artefak."""

    items: list[OnnxModelStatus]
