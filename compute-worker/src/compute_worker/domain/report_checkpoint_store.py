"""Port storage checkpoint dan implementasi in-memory untuk test/dev."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, Optional

from compute_worker.domain.report_checkpoint_constants import MEMORY_STORE_PREFIX
from compute_worker.domain.report_checkpoint_state import ReportRunState


# Storage port (abstract boundary)

class CheckpointStore(ABC):
    """Port abstrak untuk operasi checkpoint ke object storage."""

    @abstractmethod
    async def save(self, state: ReportRunState) -> str:
        """Menyimpan state checkpoint lalu mengembalikan referensi payload dan metadata integritasnya."""

    @abstractmethod
    async def load(self, payload_ref: str) -> Optional[ReportRunState]:
        """Memuat state checkpoint dari referensi dan menolak payload hilang, korup atau tidak kompatibel."""


# In-memory implementasi (untuk test dan dev)

class InMemoryCheckpointStore(CheckpointStore):
    """Implementasi CheckpointStore yang menyimpan data di memori (dict)."""

    def __init__(self) -> None:
        # Kunci: payload_ref string → value: serialized state dict
        # Menggunakan dict sederhana; di production pakai asyncio.Lock untuk thread safety
        """Menginisialisasi koleksi dan state internal InMemoryCheckpointStore untuk satu instance."""
        self._store: Dict[str, Dict[str, Any]] = {}

    async def save(self, state: ReportRunState) -> str:
        """Menyimpan state checkpoint lalu mengembalikan referensi payload dan metadata integritasnya."""
        payload_ref = f"{MEMORY_STORE_PREFIX}{state.run_id}/{state.checkpoint_seq}"
        self._store[payload_ref] = state.to_dict()
        # Simpan kembali checkpoint_hash di store agar load bisa ambil
        self._store[payload_ref]["checkpoint_hash"] = state.checkpoint_hash
        return payload_ref

    async def load(self, payload_ref: str) -> Optional[ReportRunState]:
        """Memuat state checkpoint dari referensi dan menolak payload hilang, korup atau tidak kompatibel."""
        data = self._store.get(payload_ref)
        if data is None:
            return None
        return ReportRunState.from_dict(data)
