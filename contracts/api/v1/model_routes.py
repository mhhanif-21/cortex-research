"""Kontrak routing model Gemini per kemampuan laporan dan triage."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator, model_validator

from .base import ApiContractModel, CONTRACT_VERSION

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


class ModelRoute(ApiContractModel):
    """Rute empat model terurut yang aman disimpan dan diurutkan ulang."""

    contract_version: Literal["core.v1"] = CONTRACT_VERSION
    route_key: RouteKey
    model_order: tuple[GeminiModelId, GeminiModelId, GeminiModelId, GeminiModelId]
    version: int = Field(default=1, ge=1)

    @field_validator("model_order")
    @classmethod
    def require_distinct_allowlisted_models(
        cls, value: tuple[GeminiModelId, GeminiModelId, GeminiModelId, GeminiModelId]
    ) -> tuple[GeminiModelId, GeminiModelId, GeminiModelId, GeminiModelId]:
        """Memvalidasi urutan model memuat setiap model terizinkan tepat sekali."""
        if len(set(value)) != 4 or set(value) != set(GEMINI_MODEL_IDS):
            raise ValueError("model_order must contain each allowlisted model exactly once")
        return value


class ModelRoutePatch(ApiContractModel):
    """Mutasi rute oleh pemilik yang dijaga versi rute tersimpan."""

    expected_version: int = Field(ge=1)
    model_order: tuple[GeminiModelId, GeminiModelId, GeminiModelId, GeminiModelId]

    @field_validator("model_order")
    @classmethod
    def require_distinct_allowlisted_models(
        cls, value: tuple[GeminiModelId, GeminiModelId, GeminiModelId, GeminiModelId]
    ) -> tuple[GeminiModelId, GeminiModelId, GeminiModelId, GeminiModelId]:
        """Memvalidasi urutan model patch memuat setiap model terizinkan tepat sekali."""
        if len(set(value)) != 4 or set(value) != set(GEMINI_MODEL_IDS):
            raise ValueError("model_order must contain each allowlisted model exactly once")
        return value


class ModelRouteSet(ApiContractModel):
    """Tabel rute lengkap; tidak boleh ada rute yang hilang atau ganda."""

    contract_version: Literal["core.v1"] = CONTRACT_VERSION
    routes: tuple[ModelRoute, ...]

    @field_validator("routes")
    @classmethod
    def require_exact_route_keys(cls, value: tuple[ModelRoute, ...]) -> tuple[ModelRoute, ...]:
        """Memvalidasi kumpulan rute memuat setiap kunci rute tepat sekali."""
        route_keys = tuple(route.route_key for route in value)
        if len(route_keys) != len(MODEL_ROUTE_KEYS) or set(route_keys) != set(MODEL_ROUTE_KEYS):
            raise ValueError("routes must contain every route key exactly once")
        return value


class ModelRouteFallbackDecision(ApiContractModel):
    """Kelayakan fallback bertipe untuk satu percobaan rute model yang gagal."""

    contract_version: Literal["core.v1"] = CONTRACT_VERSION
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
        """Memvalidasi kebijakan fallback selaras dengan jenis kegagalannya."""
        retryable = {
            "timeout", "http_408", "http_429", "http_5xx",
            "truncated_output", "invalid_json", "schema_invalid",
        }
        if self.fallback_permitted != (self.failure_kind in retryable):
            raise ValueError("fallback_permitted must match the typed failure policy")
        return self
