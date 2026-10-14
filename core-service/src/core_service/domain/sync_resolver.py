"""Port resolver sinkronisasi yang wajib diinjeksi secara eksplisit di runtime."""

from abc import ABC, abstractmethod
from typing import Optional

from contracts.api.v1.sync import SyncBatch, SyncBatchResult
from core_service.infrastructure.runtime_bindings import get_runtime_binding, set_runtime_binding


class SyncResolverNotConfiguredError(RuntimeError):
    """Dilempar saat resolver sinkronisasi belum dibinding pada composition root."""


class SyncResolver(ABC):
    """Kontrak penerapan batch mutasi sinkronisasi dari klien."""

    @abstractmethod
    def apply_batch(self, tenant_id: str, user_id: str, batch: SyncBatch) -> SyncBatchResult:
        """Menerapkan batch mutasi dan mengembalikan hasil per mutasi."""


_sync_resolver: Optional[SyncResolver] = None


def get_sync_resolver() -> SyncResolver:
    """Mengembalikan resolver sinkronisasi yang sudah dibinding secara eksplisit."""

    resolver = get_runtime_binding("sync_resolver", _sync_resolver)
    if resolver is None:
        raise SyncResolverNotConfiguredError("Sync resolver is not configured")
    return resolver


def set_sync_resolver(resolver: Optional[SyncResolver]) -> None:
    """Membinding atau membersihkan resolver sinkronisasi pada composition root."""

    global _sync_resolver
    if set_runtime_binding("sync_resolver", resolver):
        return
    _sync_resolver = resolver
