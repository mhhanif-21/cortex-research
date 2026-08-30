"""Shared fail-closed checks for F134 production adapter composition.

The guard deliberately validates adapter *configuration* before a Core or
Worker production process opens a provider or repository.  Tests may inject
doubles through their ports, but production configuration cannot select one.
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
    """Reject mock-like adapter values when a process runs in production mode.

    Args:
        runtime_mode: Declared runtime mode, such as ``test`` or ``production``.
        binding_name: Safe configuration key being inspected.
        binding_value: Adapter/provider identifier; secrets are never accepted here.

    Raises:
        ProductionBindingConfigurationError: If mode/value is invalid or a
            production binding contains a forbidden adapter marker.
    """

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
