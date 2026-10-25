"""Adapter checkpoint persisten untuk batas owner Docker lokal."""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile
from typing import Iterator
from uuid import UUID

try:  # Docker runtime is Linux; the fallback keeps importability on Windows.
    import fcntl
except ImportError:  # pragma: no cover - host-only import fallback
    fcntl = None

from compute_worker.domain.private_artifact import PrivateArtifactError, PrivateArtifactStore
from compute_worker.domain.report_checkpoint import (
    CheckpointCorruptError,
    CheckpointMissingError,
    CheckpointStore,
    CheckpointVersionMismatchError,
    ReportRunState,
)
from compute_worker.integration.private_artifact_store import FilesystemPrivateArtifactStore


class FilesystemCheckpointStore(CheckpointStore):
    """Menyimpan checkpoint dan pointer aktif secara privat pada volume Docker dengan pemeriksaan integritas."""

    def __init__(self, root: str | os.PathLike[str], artifact_store: PrivateArtifactStore) -> None:
        """Mengikat root, artifact_store untuk operasi FilesystemCheckpointStore."""
        self._root = Path(root).resolve()
        self._root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self._root, 0o700)
        self._artifact_store = artifact_store
        self._pointer_root = self._root / "checkpoint-pointers"
        self._pointer_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self._pointer_root, 0o700)

    @classmethod
    def from_environment(cls) -> "FilesystemCheckpointStore":
        """Membangun penyimpanan checkpoint filesystem dari konfigurasi environment."""
        root = os.getenv("PRIVATE_ARTIFACT_DIR", "/app/private-artifacts")
        return cls(root, FilesystemPrivateArtifactStore(root))

    async def save(self, state: ReportRunState) -> str:
        """Menyimpan checkpoint laporan beserta hash-nya setelah validasi."""
        if not state.is_hash_valid():
            raise CheckpointCorruptError("checkpoint hash is invalid before persistence")
        state_payload_dict = state.to_dict()
        # ReportRunState excludes its self-hash from the hash input, but the
        # persisted object must carry the hash so a fresh container can verify it.
        state_payload_dict["checkpoint_hash"] = state.checkpoint_hash
        state_payload = json.dumps(state_payload_dict, sort_keys=True, ensure_ascii=False).encode("utf-8")
        hash_suffix = state.checkpoint_hash.removeprefix("sha256:")
        key = f"checkpoints/{state.job_id}/{state.checkpoint_seq}-{hash_suffix}.json"
        record = self._artifact_store.put_immutable(
            key=key,
            payload=state_payload,
            content_type="application/json",
            metadata={
                "artifact_kind": "report_checkpoint",
                "job_id": str(state.job_id),
                "run_id": str(state.run_id),
                "checkpoint_seq": str(state.checkpoint_seq),
                "state_schema_version": state.state_schema_version,
                "checkpoint_hash": state.checkpoint_hash,
            },
        )
        pointer = {
            "job_id": str(state.job_id),
            "run_id": str(state.run_id),
            "checkpoint_seq": state.checkpoint_seq,
            "checkpoint_hash": state.checkpoint_hash,
            "state_schema_version": state.state_schema_version,
            "ref": record.ref,
        }
        with self._locked_pointer(state.job_id):
            self._atomic_json_write(self._pointer_path(state.job_id), pointer)
        return record.ref

    async def load(self, payload_ref: str) -> ReportRunState:
        """Memuat dan memverifikasi checkpoint laporan dari penyimpanan privat."""
        try:
            raw = self._artifact_store.read(payload_ref)
        except (PrivateArtifactError, ValueError, OSError) as exc:
            raise CheckpointMissingError("checkpoint reference could not be resolved") from exc
        try:
            state = ReportRunState.from_dict(json.loads(raw.decode("utf-8")))
        except CheckpointVersionMismatchError:
            # Preserve the typed schema incompatibility so the owner/worker
            # can fail closed without misclassifying it as a missing object.
            raise
        except Exception as exc:
            raise CheckpointCorruptError("checkpoint payload is not a valid state") from exc
        if not state.is_hash_valid():
            raise CheckpointCorruptError("checkpoint payload hash does not match")
        return state

    async def load_active(self, job_id: UUID) -> ReportRunState:
        """Load the active pointer; a missing pointer is fail-closed."""

        try:
            pointer = json.loads(self._pointer_path(job_id).read_text(encoding="utf-8"))
            ref = str(pointer["ref"])
            state = await self.load(ref)
        except FileNotFoundError as exc:
            raise CheckpointMissingError("active checkpoint pointer is missing") from exc
        except CheckpointVersionMismatchError:
            raise
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise CheckpointCorruptError("active checkpoint pointer is corrupt") from exc
        if state.job_id != job_id:
            raise CheckpointCorruptError("active checkpoint job scope mismatch")
        if pointer.get("checkpoint_hash") != state.checkpoint_hash:
            raise CheckpointCorruptError("active pointer hash mismatch")
        return state

    def _pointer_path(self, job_id: UUID) -> Path:
        """Menentukan lokasi pointer checkpoint aktif untuk identitas run yang tervalidasi."""
        return self._pointer_root / f"{job_id}.json"

    @contextmanager
    def _locked_pointer(self, job_id: UUID) -> Iterator[None]:
        """Mengunci pointer checkpoint selama pemeriksaan dan pembaruan atomik."""
        lock_path = self._pointer_root / f"{job_id}.lock"
        with lock_path.open("a+", encoding="utf-8") as handle:
            os.chmod(lock_path, 0o600)
            if fcntl is not None:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                if fcntl is not None:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    @staticmethod
    def _atomic_json_write(path: Path, value: dict[str, object]) -> None:
        """Menyimpan JSON melalui file sementara sebelum mengganti target secara atomik."""
        payload = json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")
        temporary: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=path.parent, prefix=".checkpoint-", delete=False
            ) as handle:
                temporary = Path(handle.name)
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary, 0o600)
            os.replace(temporary, path)
            temporary = None
            os.chmod(path, 0o600)
            # Persist the directory entry as well as the file contents so a
            # sudden container stop cannot leave the active pointer ambiguous.
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


__all__ = ["FilesystemCheckpointStore"]
