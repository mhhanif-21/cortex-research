"""Shared fail-closed checks for F134 production adapter composition.

The Core image carries this local contracts copy, so the production container
uses the same mock/fake/in-memory guard as the repository-level contracts.
"""

from __future__ import annotations


FORBIDDEN_PRODUCTION_BINDING_TOKENS = (
    "mock",
    "fake",
    "inmemory",
    "in_memory",
    "demo",
    "fixture",
    "placeholder",
)


class ProductionBindingConfigurationError(RuntimeError):
    """Raised when production configuration selects a non-production adapter."""


def validate_production_binding(*, runtime_mode: str, binding_name: str, binding_value: str) -> None:
    """Reject mock-like adapter values when a process runs in production mode."""

    normalized_mode = runtime_mode.strip().casefold()
    if normalized_mode not in {"local", "test", "production"}:
        raise ProductionBindingConfigurationError(
            "runtime mode must be local, test, or production"
        )
    if normalized_mode != "production":
        return
    normalized_value = binding_value.strip().casefold()
    if not normalized_value:
        raise ProductionBindingConfigurationError(
            f"{binding_name} must be explicitly configured in production"
        )
    if any(token in normalized_value for token in FORBIDDEN_PRODUCTION_BINDING_TOKENS):
        raise ProductionBindingConfigurationError(
            f"{binding_name} cannot select a mock/fake/in-memory adapter in production"
        )


__all__ = [
    "FORBIDDEN_PRODUCTION_BINDING_TOKENS",
    "ProductionBindingConfigurationError",
    "validate_production_binding",
]
