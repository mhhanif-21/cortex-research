"""Versioned F134 contracts for owner-approved release decisions.

These schemas are declaration-only at this stage: they keep the F134 inputs
stable for later Core and Worker endpoints without starting a provider call or
persisting a category, paper, asset, or model artifact.
"""

from __future__ import annotations

from datetime import date, datetime
import re
from typing import Literal
from uuid import UUID

from pydantic import ConfigDict, Field, field_validator, model_validator

from ...validation import ContractBaseModel


F134_CONTRACT_VERSION = "f134.v1"
JAKARTA_TIMEZONE = "Asia/Jakarta"
GEMINI_MODEL_IDS = (
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.6-flash",
    "gemini-3.7-flash",
)
MODEL_ROUTE_KEYS = (
    "daily.ranking",
    "inactivity.final_selection",
    "triage.proxy_interest_score",
    "translation.fallback_batch",
    "category.description_suggestion",
    "category.similarity_warning",
    "report.content_plan",
    "report.structure_plan",
    "report.write",
    "report.evaluate",
    "report.repair",
    "report.signal",
)
OWNER_RESEARCH_GOAL = (
    "Memantau perkembangan AI untuk memperluas pengetahuan, menemukan ide baru, "
    "dan mengidentifikasi metode yang dapat diterapkan pada proyek."
)
OWNER_CATEGORY_NAMES = (
    "RAG",
    "Graph-RAG",
    "Machine Learning",
    "NLP",
    "Computer Vision",
    "Agentic AI",
    "Knowledge Graphs",
    "Explainable AI",
    "Federated Learning",
    "Transfer Learning",
    "Fine-tuning",
    "System Design",
    "AI Safety",
    "AI Evaluation",
)

RouteKey = Literal[
    "daily.ranking",
    "inactivity.final_selection",
    "triage.proxy_interest_score",
    "translation.fallback_batch",
    "category.description_suggestion",
    "category.similarity_warning",
    "report.content_plan",
    "report.structure_plan",
    "report.write",
    "report.evaluate",
    "report.repair",
    "report.signal",
]
GeminiModelId = Literal[
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.6-flash",
    "gemini-3.7-flash",
]


class F134ContractModel(ContractBaseModel):
    """Base model for additive F134 JSON contracts.

    HTTP JSON is parsed with normal Pydantic coercion for UUID/date strings,
    while unknown fields remain forbidden for forward-compatible contracts.
    """

    model_config = ConfigDict(extra="forbid", strict=False, populate_by_name=True)


class ModelRoute(F134ContractModel):
    """Ordered four-model capability route that is safe to persist and reorder."""

    contract_version: Literal["f134.v1"] = F134_CONTRACT_VERSION
    route_key: RouteKey
    model_order: tuple[GeminiModelId, GeminiModelId, GeminiModelId, GeminiModelId]
    version: int = Field(default=1, ge=1)

    @field_validator("model_order")
    @classmethod
    def require_distinct_allowlisted_models(
        cls, value: tuple[GeminiModelId, GeminiModelId, GeminiModelId, GeminiModelId]
    ) -> tuple[GeminiModelId, GeminiModelId, GeminiModelId, GeminiModelId]:
        if len(set(value)) != 4 or set(value) != set(GEMINI_MODEL_IDS):
            raise ValueError("model_order must contain each allowlisted model exactly once")
        return value


class ModelRoutePatch(F134ContractModel):
    """Owner mutation guarded by the version read from the persisted route."""

    expected_version: int = Field(ge=1)
    model_order: tuple[GeminiModelId, GeminiModelId, GeminiModelId, GeminiModelId]

    @field_validator("model_order")
    @classmethod
    def require_distinct_allowlisted_models(
        cls, value: tuple[GeminiModelId, GeminiModelId, GeminiModelId, GeminiModelId]
    ) -> tuple[GeminiModelId, GeminiModelId, GeminiModelId, GeminiModelId]:
        if len(set(value)) != 4 or set(value) != set(GEMINI_MODEL_IDS):
            raise ValueError("model_order must contain each allowlisted model exactly once")
        return value


class ModelRouteSet(F134ContractModel):
    """Complete F134 route table; no route may be silently omitted or duplicated."""

    contract_version: Literal["f134.v1"] = F134_CONTRACT_VERSION
    routes: tuple[ModelRoute, ...]

    @field_validator("routes")
    @classmethod
    def require_exact_route_keys(cls, value: tuple[ModelRoute, ...]) -> tuple[ModelRoute, ...]:
        route_keys = tuple(route.route_key for route in value)
        if len(route_keys) != len(MODEL_ROUTE_KEYS) or set(route_keys) != set(MODEL_ROUTE_KEYS):
            raise ValueError("routes must contain every F134 route key exactly once")
        return value


class ModelRouteFallbackDecision(F134ContractModel):
    """Typed fallback eligibility for one failed model-route attempt.

    Credentials, permission failures, invalid configuration, cost caps, and
    other client errors are deliberately not fallback-eligible.
    """

    contract_version: Literal["f134.v1"] = F134_CONTRACT_VERSION
    route_key: RouteKey
    failure_kind: Literal[
        "timeout",
        "http_408",
        "http_429",
        "http_5xx",
        "truncated_output",
        "invalid_json",
        "schema_invalid",
        "credential",
        "permission",
        "invalid_configuration",
        "cost_cap",
        "http_4xx",
    ]
    fallback_permitted: bool

    @model_validator(mode="after")
    def require_typed_fallback_policy(self) -> "ModelRouteFallbackDecision":
        retryable = {
            "timeout", "http_408", "http_429", "http_5xx",
            "truncated_output", "invalid_json", "schema_invalid",
        }
        if self.fallback_permitted != (self.failure_kind in retryable):
            raise ValueError("fallback_permitted must match the F134 typed failure policy")
        return self


class InactivityDecision(F134ContractModel):
    """Outcome of evaluating one user's local Jakarta calendar day."""

    contract_version: Literal["f134.v1"] = F134_CONTRACT_VERSION
    tenant_id: UUID
    user_id: UUID
    local_date: date
    timezone: Literal["Asia/Jakarta"] = JAKARTA_TIMEZONE
    triage_decision_count: int = Field(ge=0)
    is_inactive: bool

    @model_validator(mode="after")
    def require_consistent_inactivity_result(self) -> "InactivityDecision":
        if self.is_inactive != (self.triage_decision_count == 0):
            raise ValueError("is_inactive must equal triage_decision_count == 0")
        return self


class ManualArxivSubmission(F134ContractModel):
    """Manual Arxiv ID/URL command before metadata resolution and queueing."""

    contract_version: Literal["f134.v1"] = F134_CONTRACT_VERSION
    tenant_id: UUID
    user_id: UUID
    arxiv_input: str = Field(min_length=5, max_length=256)
    withdrawn_confirmation: bool = False
    idempotency_key: str = Field(min_length=16, max_length=128)

    @field_validator("arxiv_input")
    @classmethod
    def require_arxiv_identifier_or_url(cls, value: str) -> str:
        normalized = value.strip()
        is_identifier = re.fullmatch(r"\d{4}\.\d{4,5}(?:v\d+)?", normalized) is not None
        is_url = re.fullmatch(
            r"https://arxiv\.org/(?:abs|pdf)/\d{4}\.\d{4,5}(?:v\d+)?(?:\.pdf)?",
            normalized,
        ) is not None
        if not normalized or not (is_identifier or is_url):
            raise ValueError("arxiv_input must be an Arxiv identifier or https://arxiv.org URL")
        return normalized


class ManualArxivRequest(F134ContractModel):
    """Public manual-Arxiv command scoped exclusively from authenticated context."""

    contract_version: Literal["f134.v1"] = F134_CONTRACT_VERSION
    arxiv_input: str = Field(min_length=5, max_length=256)
    withdrawn_confirmation: bool = False

    @field_validator("arxiv_input")
    @classmethod
    def require_arxiv_identifier_or_url(cls, value: str) -> str:
        normalized = value.strip()
        if "?" in normalized:
            normalized = normalized.split("?", 1)[0]
        if "#" in normalized:
            normalized = normalized.split("#", 1)[0]
        normalized = normalized.rstrip("/")
        match = re.search(r"(\d{4}\.\d{4,5})(?:v(\d+))?", normalized)
        if not normalized or match is None:
            raise ValueError("arxiv_input must be an Arxiv identifier or https://arxiv.org URL")
        return normalized


class ManualArxivPreviewRequest(F134ContractModel):
    """Request to preview Arxiv paper metadata, availability, and duplicate status."""

    contract_version: Literal["f134.v1"] = F134_CONTRACT_VERSION
    arxiv_input: str = Field(min_length=5, max_length=256)

    @field_validator("arxiv_input")
    @classmethod
    def require_arxiv_identifier_or_url(cls, value: str) -> str:
        normalized = value.strip()
        if "?" in normalized:
            normalized = normalized.split("?", 1)[0]
        if "#" in normalized:
            normalized = normalized.split("#", 1)[0]
        normalized = normalized.rstrip("/")
        match = re.search(r"(\d{4}\.\d{4,5})(?:v(\d+))?", normalized)
        if not normalized or match is None:
            raise ValueError("arxiv_input must be an Arxiv identifier or https://arxiv.org URL")
        return normalized


class ManualArxivPreviewResponse(F134ContractModel):
    """Safe metadata preview with HTML source availability and duplicate validation."""

    identifier: str
    revision: str
    title: str
    authors: list[str]
    abstract_en: str
    published_at: datetime
    withdrawn: bool
    has_html_source: bool
    source_mode: Literal["native_arxiv_html", "ar5iv_html"] | None = None
    existing_status: Literal["none", "ready", "processing", "deferred"] = "none"
    report_id: UUID | None = None
    paper_id: UUID | None = None
    job_id: UUID | None = None
    message: str | None = None


class OwnerProfileSeedManifest(F134ContractModel):
    """Immutable F134 owner seed declaration consumed by the later bootstrap task."""

    contract_version: Literal["f134.v1"] = F134_CONTRACT_VERSION
    research_goal: str = OWNER_RESEARCH_GOAL
    categories: tuple[str, ...] = OWNER_CATEGORY_NAMES
    active_topic_slots: tuple[int, ...] = tuple(range(1, 11))

    @model_validator(mode="after")
    def require_owner_seed_shape(self) -> "OwnerProfileSeedManifest":
        if self.research_goal != OWNER_RESEARCH_GOAL:
            raise ValueError("research_goal must match the owner-approved F134 value")
        if self.categories != OWNER_CATEGORY_NAMES:
            raise ValueError("categories must match the ordered F134 owner seed")
        if self.active_topic_slots != tuple(range(1, 11)):
            raise ValueError("only the first ten topic slots may be active")
        return self


class PrivateVisualAssetMetadata(F134ContractModel):
    """Tenant-scoped metadata for an original-PDF figure kept in private storage."""

    contract_version: Literal["f134.v1"] = F134_CONTRACT_VERSION
    asset_id: UUID
    tenant_id: UUID
    user_id: UUID
    report_id: UUID
    source_pdf_sha256: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    object_key: str = Field(min_length=12, max_length=512, pattern=r"^tenants/[0-9a-f-]+/")
    content_type: Literal["image/png", "image/jpeg"]
    visibility: Literal["private"] = "private"
    created_at: datetime


class OnnxModelManifest(F134ContractModel):
    """Validated, versioned ONNX metadata; it never contains model bytes or secrets."""

    contract_version: Literal["f134.v1"] = F134_CONTRACT_VERSION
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


class OnnxModelMetrics(F134ContractModel):
    """Immutable evaluation evidence required before a candidate is registered."""

    accuracy: float = Field(ge=0, le=1)
    precision_at_k: float = Field(ge=0, le=1)
    expected_calibration_error: float = Field(ge=0, le=1)
    sample_count: int = Field(ge=1)
    evaluation_ref: str = Field(pattern=r"^private://")


class OnnxModelUploadCommand(F134ContractModel):
    """Intake command for a quarantined ONNX file plus its validated manifest."""

    contract_version: Literal["f134.v1"] = F134_CONTRACT_VERSION
    tenant_id: UUID
    user_id: UUID
    upload_id: UUID
    content_type: Literal["application/onnx"]
    byte_size: int = Field(gt=0, le=256 * 1024 * 1024)
    manifest: OnnxModelManifest
    metrics: OnnxModelMetrics

    @model_validator(mode="after")
    def require_matching_manifest_scope(self) -> "OnnxModelUploadCommand":
        if (self.tenant_id, self.user_id) != (self.manifest.tenant_id, self.manifest.user_id):
            raise ValueError("manifest tenant_id and user_id must match the upload scope")
        return self


class OnnxModelActivationCommand(F134ContractModel):
    """Atomic per-user activation command for a previously validated artifact."""

    contract_version: Literal["f134.v1"] = F134_CONTRACT_VERSION
    tenant_id: UUID
    user_id: UUID
    artifact_id: str = Field(min_length=1, max_length=128)
    artifact_version: str = Field(min_length=1, max_length=64)
    expected_previous_assignment_version: int = Field(ge=0)


class OnnxModelStatus(F134ContractModel):
    """Redacted owner-visible state; model bytes and manifest payload are excluded."""

    artifact_id: str
    artifact_version: str
    lifecycle_state: Literal["quarantined", "validated", "registered", "active", "rolled_back", "revoked", "rejected"]
    active: bool
    assignment_version: int | None = Field(default=None, ge=1)

class CustomSearchRequest(F134ContractModel):
    """On-demand paper search scoped to a single arXiv category."""
    contract_version: Literal["f134.v1"] = F134_CONTRACT_VERSION
    category_key: str = Field(min_length=1, max_length=64)
    max_results: int = Field(ge=1, le=10, default=10)


class CustomSearchCandidate(F134ContractModel):
    """A single candidate paper returned from a custom search."""
    candidate_id: UUID
    arxiv_id: str
    revision: str
    title: str
    authors: list[str]
    abstract_en: str
    published_at: datetime
    source_url: str
    search_rank: int


class CustomSearchResponse(F134ContractModel):
    """Result of a custom paper search with filtered, HTML-available candidates."""
    session_id: UUID
    category_key: str
    category_name: str
    candidates: list[CustomSearchCandidate]
    total_found: int
    total_excluded: int
    total_no_html: int


class CustomSearchGenerateRequest(F134ContractModel):
    """User selects candidate IDs to generate reports for."""
    contract_version: Literal["f134.v1"] = F134_CONTRACT_VERSION
    selected_candidate_ids: list[UUID] = Field(min_length=1, max_length=10)


class CustomSearchGenerateResponse(F134ContractModel):
    """Result after generating reports from selected custom search candidates."""
    generated_count: int
    skipped_count: int
    generated_papers: list[dict]


__all__ = [
    "F134_CONTRACT_VERSION",
    "GEMINI_MODEL_IDS",
    "JAKARTA_TIMEZONE",
    "MODEL_ROUTE_KEYS",
    "InactivityDecision",
    "ManualArxivRequest",
    "ManualArxivPreviewRequest",
    "ManualArxivPreviewResponse",
    "ManualArxivSubmission",
    "ModelRoute",
    "ModelRoutePatch",
    "ModelRouteFallbackDecision",
    "ModelRouteSet",
    "OnnxModelActivationCommand",
    "OnnxModelManifest",
    "OnnxModelMetrics",
    "OnnxModelStatus",
    "OnnxModelUploadCommand",
    "OwnerProfileSeedManifest",
    "PrivateVisualAssetMetadata",
    "CustomSearchRequest",
    "CustomSearchCandidate",
    "CustomSearchResponse",
    "CustomSearchGenerateRequest",
    "CustomSearchGenerateResponse",
]
