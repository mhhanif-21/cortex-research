"""Persistensi rute model bercakupan owner yang persisten."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from contracts.api.v1.model_routes import (
    GEMINI_MODEL_IDS,
    MODEL_ROUTE_KEYS,
    ModelRoute,
    ModelRoutePatch,
)
from core_service.domain.identifier import parse_uuid
from core_service.infrastructure.runtime_bindings import get_runtime_binding, set_runtime_binding


class ModelRouteConflictError(ValueError):
    """Raised when the persisted row changed after the client read it."""


def _scope(value: str) -> UUID:
    """Mengubah identifier scope model route menjadi UUID tervalidasi."""

    return parse_uuid(value, error_message="tenant and user identifiers must be UUIDs")


class AsyncpgModelRouteRepository:
    """Read/write all allowlisted routes using tenant and owner predicates."""

    def __init__(self, pool: Any) -> None:
        """Mengikat pool untuk operasi AsyncpgModelRouteRepository."""
        self._pool = pool

    async def get_routes(self, tenant_id: str, user_id: str) -> tuple[ModelRoute, ...]:
        """Mengambil seluruh rute model pengguna dari database."""
        tenant, user = _scope(tenant_id), _scope(user_id)
        rows = await self._pool.fetch(
            """SELECT route_key, models, version FROM model_routes
               WHERE tenant_id=$1 AND user_id=$2 ORDER BY route_key""",
            tenant,
            user,
        )
        by_key = {str(row["route_key"]): row for row in rows}
        if set(by_key) != set(MODEL_ROUTE_KEYS):
            raise RuntimeError("model-route table is incomplete for the owner scope")
        return tuple(
            ModelRoute(
                route_key=route_key,
                model_order=tuple(_models(by_key[route_key]["models"])),
                version=int(by_key[route_key]["version"]),
            )
            for route_key in MODEL_ROUTE_KEYS
        )

    async def patch_route(
        self, tenant_id: str, user_id: str, route_key: str, patch: ModelRoutePatch
    ) -> ModelRoute:
        """Memperbarui satu rute model pengguna berdasarkan kuncinya."""
        if route_key not in MODEL_ROUTE_KEYS:
            raise ValueError("model route key is not allowlisted")
        tenant, user = _scope(tenant_id), _scope(user_id)
        models = list(patch.model_order)
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                row = await connection.fetchrow(
                    """UPDATE model_routes SET models=$1::jsonb, version=version+1, updated_at=now()
                       WHERE tenant_id=$2 AND user_id=$3 AND route_key=$4 AND version=$5
                       RETURNING models, version""",
                    json.dumps(models), tenant, user, route_key, patch.expected_version,
                )
                if row is None:
                    exists = await connection.fetchval(
                        "SELECT EXISTS(SELECT 1 FROM model_routes WHERE tenant_id=$1 AND user_id=$2 AND route_key=$3)",
                        tenant, user, route_key,
                    )
                    if not exists:
                        raise RuntimeError("model route is unavailable for the owner scope")
                    raise ModelRouteConflictError("model route version conflict")
        return ModelRoute(route_key=route_key, model_order=tuple(_models(row["models"])), version=int(row["version"]))


def _models(value: object) -> tuple[str, str, str, str]:
    """Reject malformed database JSON rather than inventing a fallback route."""

    decoded = json.loads(value) if isinstance(value, str) else value
    if not isinstance(decoded, list) or len(decoded) != 4 or set(decoded) != set(GEMINI_MODEL_IDS):
        raise RuntimeError("persisted model route violates the F134 allowlist")
    return tuple(str(model) for model in decoded)  # type: ignore[return-value]


_model_route_repo: AsyncpgModelRouteRepository | None = None


def set_model_route_repo(repo: AsyncpgModelRouteRepository | None) -> None:
    """Menetapkan repository rute model yang aktif."""
    global _model_route_repo
    if set_runtime_binding("model_route_repo", repo):
        return
    _model_route_repo = repo


def get_model_route_repo() -> AsyncpgModelRouteRepository:
    """Mengambil repository rute model yang aktif."""
    repository = get_runtime_binding("model_route_repo", _model_route_repo)
    if repository is None:
        raise RuntimeError("ModelRouteRepository not configured")
    return repository


__all__ = [
    "AsyncpgModelRouteRepository",
    "ModelRouteConflictError",
    "get_model_route_repo",
    "set_model_route_repo",
]
