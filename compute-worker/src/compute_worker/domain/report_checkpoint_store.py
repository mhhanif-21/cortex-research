"""Port storage checkpoint dan implementasi in-memory untuk test/dev."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, Optional

from compute_worker.domain.report_checkpoint_constants import MEMORY_STORE_PREFIX
from compute_worker.domain.report_checkpoint_state import ReportRunState


# Storage port (abstract boundary)

class CheckpointStore(ABC):
    """
    Port abstrak untuk operasi checkpoint ke object storage.

    Implementasi konkret akan menggunakan GCS/S3/MinIO untuk production.
    InMemoryCheckpointStore digunakan untuk test dan local development.

    Mengikuti pola port/adapter (DP-002) agar ReportJobHandler tidak
    bergantung langsung ke implementasi storage tertentu.

    Referensi: AID-002 §2 (storage layout dan visibility protocol)
    """

    @abstractmethod
    async def save(self, state: ReportRunState) -> str:
        """
        Simpan checkpoint state ke object storage dan kembalikan payload_ref.

        Implementasi WAJIB:
        1. Serialize state ke JSON.
        2. Tulis object immutable ke storage.
        3. Kembalikan payload_ref yang bisa digunakan untuk load.

        payload_ref ini akan disimpan di job_queue.payload_ref oleh Worker
        setelah conditional pointer update (AID-002 §2.1).

        Args:
            state: State yang sudah terisi checkpoint_hash.

        Returns:
            Opaque payload_ref string (format bergantung implementasi).
        """

    @abstractmethod
    async def load(self, payload_ref: str) -> Optional[ReportRunState]:
        """
        Muat checkpoint dari payload_ref.

        Args:
            payload_ref: Ref yang sebelumnya dikembalikan oleh save.

        Returns:
            ReportRunState jika ditemukan, None jika ref tidak ada.

        Raises:
            CheckpointVersionMismatchError: jika schema version tidak kompatibel.
            CheckpointMissingError: jika ref aktif tidak ada; caller tidak boleh fresh-run.
        """


# In-memory implementasi (untuk test dan dev)

class InMemoryCheckpointStore(CheckpointStore):
    """
    Implementasi CheckpointStore yang menyimpan data di memori (dict).

    Digunakan untuk:
    - Unit test (tidak butuh infrastruktur external)
    - Local development sebelum object storage tersedia

    TIDAK untuk production: data hilang saat process restart.

    payload_ref format: "memory://{run_id}/{checkpoint_seq}"
    """

    def __init__(self) -> None:
        # Kunci: payload_ref string → value: serialized state dict
        # Menggunakan dict sederhana; di production pakai asyncio.Lock untuk thread safety
        self._store: Dict[str, Dict[str, Any]] = {}

    async def save(self, state: ReportRunState) -> str:
        """
        Simpan state ke in-memory store.

        Setiap checkpoint mendapat ref unik berdasarkan run_id + checkpoint_seq
        sehingga checkpoint lama tidak tertimpa (immutability per AID-002).

        Args:
            state: State yang akan disimpan. Harus sudah punya checkpoint_hash.

        Returns:
            payload_ref dalam format "memory://{run_id}/{checkpoint_seq}".
        """
        payload_ref = f"{MEMORY_STORE_PREFIX}{state.run_id}/{state.checkpoint_seq}"
        self._store[payload_ref] = state.to_dict()
        # Simpan kembali checkpoint_hash di store agar load bisa ambil
        self._store[payload_ref]["checkpoint_hash"] = state.checkpoint_hash
        return payload_ref

    async def load(self, payload_ref: str) -> Optional[ReportRunState]:
        """
        Muat state dari in-memory store berdasarkan payload_ref.

        Args:
            payload_ref: Ref dari save.

        Returns:
            ReportRunState jika ditemukan, None jika tidak ada.

        Raises:
            CheckpointVersionMismatchError: jika schema version tidak kompatibel.
        """
        data = self._store.get(payload_ref)
        if data is None:
            return None
        return ReportRunState.from_dict(data)
