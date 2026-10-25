"""Adapter artefak privat lokal untuk batas konstruksi Docker."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
from urllib.parse import urlsplit

from compute_worker.domain.private_artifact import (
    PrivateArtifactError,
    PrivateArtifactRecord,
    PrivateArtifactStore,
)


DEFAULT_PRIVATE_ARTIFACT_ROOT = "/app/private-artifacts"
_SAFE_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")


class FilesystemPrivateArtifactStore(PrivateArtifactStore):
    """Persist private artifacts below a controlled, non-public Docker volume."""

    def __init__(self, root: str | os.PathLike[str]) -> None:
        """Mengikat root untuk operasi FilesystemPrivateArtifactStore."""
        self._root = Path(root).resolve()
        self._root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self._root, 0o700)

    @classmethod
    def from_environment(cls) -> "FilesystemPrivateArtifactStore":
        """Membangun penyimpanan artefak privat filesystem dari environment."""
        return cls(os.getenv("PRIVATE_ARTIFACT_DIR", DEFAULT_PRIVATE_ARTIFACT_ROOT))

    def put_immutable(
        self,
        *,
        key: str,
        payload: bytes,
        content_type: str,
        metadata: dict[str, str],
    ) -> PrivateArtifactRecord:
        """Menyimpan artefak privat sekali tulis dengan verifikasi hash."""
        normalized_key = self._validate_key(key)
        if not isinstance(payload, bytes) or not payload:
            raise PrivateArtifactError("private artifact payload must be non-empty bytes")
        if not content_type.strip():
            raise PrivateArtifactError("private artifact content type is required")

        destination = self._root / Path(*PurePosixPath(normalized_key).parts)
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(destination.parent, 0o700)
        content_hash = f"sha256:{sha256(payload).hexdigest()}"

        if destination.exists():
            existing = destination.read_bytes()
            existing_hash = f"sha256:{sha256(existing).hexdigest()}"
            if existing_hash != content_hash:
                raise PrivateArtifactError("immutable private artifact hash mismatch")
        else:
            self._atomic_write(destination, payload)

        manifest = {
            "content_hash": content_hash,
            "content_length": str(len(payload)),
            "content_type": content_type,
            **{key: value for key, value in metadata.items()},
        }
        manifest_path = destination.with_name(destination.name + ".manifest.json")
        manifest_payload = json.dumps(manifest, sort_keys=True, ensure_ascii=False).encode("utf-8")
        if manifest_path.exists():
            if manifest_path.read_bytes() != manifest_payload:
                raise PrivateArtifactError("immutable private artifact metadata mismatch")
        else:
            self._atomic_write(manifest_path, manifest_payload)
        created_at = datetime.now(timezone.utc)
        return PrivateArtifactRecord(
            ref=f"private://{normalized_key}",
            content_hash=content_hash,
            content_length=len(payload),
            content_type=content_type,
            created_at=created_at,
        )

    def read(self, ref: str) -> bytes:
        """Membaca kembali artefak privat berdasarkan referensinya."""
        normalized_key = self._key_from_ref(ref)
        path = self._root / Path(*PurePosixPath(normalized_key).parts)
        if not path.is_file():
            raise PrivateArtifactError("private artifact was not found")
        return path.read_bytes()

    @staticmethod
    def _atomic_write(destination: Path, payload: bytes) -> None:
        """Menulis byte artefak privat melalui penggantian file atomik."""
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=destination.parent, prefix=".artifact-", delete=False
        ) as temporary:
            temporary.write(payload)
            temporary.flush()
            os.fsync(temporary.fileno())
            temporary_path = Path(temporary.name)
        os.chmod(temporary_path, 0o600)
        os.replace(temporary_path, destination)
        os.chmod(destination, 0o600)

    @staticmethod
    def _validate_key(key: str) -> str:
        """Menolak kunci artefak yang dapat keluar dari direktori penyimpanan privat."""
        normalized = str(key).replace("\\", "/").strip("/")
        if not normalized or not _SAFE_KEY.fullmatch(normalized):
            raise PrivateArtifactError("private artifact key is invalid")
        if any(part in {".", ".."} for part in PurePosixPath(normalized).parts):
            raise PrivateArtifactError("private artifact key contains traversal")
        return normalized

    @classmethod
    def _key_from_ref(cls, ref: str) -> str:
        """Memulihkan kunci penyimpanan dari referensi artefak privat yang tervalidasi."""
        parsed = urlsplit(ref)
        if parsed.scheme != "private" or parsed.query or parsed.fragment:
            raise PrivateArtifactError("artifact reference is not a private URI")
        key = "/".join(part for part in (parsed.netloc, parsed.path.lstrip("/")) if part)
        return cls._validate_key(key)


class InMemoryPrivateArtifactStore(PrivateArtifactStore):
    """Deterministic private store for unit tests; never used by runtime."""

    def __init__(self) -> None:
        """Menginisialisasi koleksi dan state internal InMemoryPrivateArtifactStore untuk satu instance."""
        self._objects: dict[str, bytes] = {}

    def put_immutable(
        self,
        *,
        key: str,
        payload: bytes,
        content_type: str,
        metadata: dict[str, str],
    ) -> PrivateArtifactRecord:
        """Menyimpan artefak privat di memori secara immutable dengan verifikasi hash."""
        normalized_key = FilesystemPrivateArtifactStore._validate_key(key)
        if not payload:
            raise PrivateArtifactError("private artifact payload must be non-empty bytes")
        ref = f"private://{normalized_key}"
        digest = f"sha256:{sha256(payload).hexdigest()}"
        existing = self._objects.get(ref)
        if existing is not None and f"sha256:{sha256(existing).hexdigest()}" != digest:
            raise PrivateArtifactError("immutable private artifact hash mismatch")
        self._objects[ref] = payload
        return PrivateArtifactRecord(
            ref=ref,
            content_hash=digest,
            content_length=len(payload),
            content_type=content_type,
            created_at=datetime.now(timezone.utc),
        )

    def read(self, ref: str) -> bytes:
        """Membaca artefak privat dari penyimpanan memori berdasarkan referensinya."""
        if ref not in self._objects:
            raise PrivateArtifactError("private artifact was not found")
        return self._objects[ref]
