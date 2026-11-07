"""Penyimpanan room berversi dan lock lintas proses untuk backend lokal Studio."""

from contextlib import contextmanager
import fcntl
import hashlib
import json
from pathlib import Path
from uuid import UUID, uuid4

from compute_worker.integration.private_artifact_store import FilesystemPrivateArtifactStore
from contracts.format_studio_identity import canonical_hash as content_hash, stamp_new_messages


class StudioBusyError(RuntimeError):
    """Menandai room yang sedang diproses oleh request lain."""


class StudioStore:
    """Memakai artefak immutable existing agar draft lokal bertahan restart."""

    def __init__(self, root: Path):
        """Membatasi seluruh artefak dan lock pada direktori proyek terpilih."""
        self.root = root.resolve()
        self.artifacts = FilesystemPrivateArtifactStore(self.root)
        self._message_counts = {}

    def create(self, owner_id: str) -> dict:
        """Membuat room kosong tanpa menyuntik spesifikasi atau isi contoh."""
        room = {
            "id": str(uuid4()), "owner_id": str(UUID(owner_id)), "version": 0,
            "specification": None, "spec_version": 0, "state": "drafting",
            "messages": [], "examples": [], "runs": {}, "active_run": None,
            "summary": None, "published": None,
        }
        self.save(room)
        return room

    def _directory(self, owner_id: str, room_id: str) -> Path:
        """Menolak identifier path yang bukan UUID sebelum akses filesystem."""
        return self.root / "rooms" / str(UUID(owner_id)) / str(UUID(room_id))

    def load(self, owner_id: str, room_id: str) -> dict:
        """Memuat versi lengkap terakhir hanya untuk pemilik room yang sesuai."""
        directory = self._directory(owner_id, room_id)
        versions = sorted(path for path in directory.glob("*.json") if path.stem.isdigit())
        if not versions:
            raise FileNotFoundError("Studio room was not found")
        payload = versions[-1].read_bytes()
        manifest = json.loads(versions[-1].with_suffix(".json.manifest.json").read_bytes())
        if "sha256:" + hashlib.sha256(payload).hexdigest() != manifest["content_hash"]:
            raise ValueError("Studio room artifact is corrupted")
        room = json.loads(payload)
        if room["owner_id"] != str(UUID(owner_id)) or room["id"] != str(UUID(room_id)):
            raise ValueError("Studio room scope is invalid")
        self._message_counts[room["id"]] = len(room["messages"])
        return room

    def save(self, room: dict) -> None:
        """Menyimpan versi baru secara atomik dengan metadata scope dan hash."""
        directory = self._directory(room["owner_id"], room["id"])
        stamp_new_messages(room, self._message_counts.get(room["id"], len(room["messages"])))
        self._message_counts[room["id"]] = len(room["messages"])
        room["version"] += 1
        key = str((directory / f'{room["version"]:08d}.json').relative_to(self.root))
        self.artifacts.put_immutable(
            key=key, payload=json.dumps(room, ensure_ascii=False).encode(),
            content_type="application/json", metadata={"room_id": room["id"]},
        )

    async def checkpoint(self, room: dict) -> None:
        """Menyediakan batas async yang sama untuk filesystem pilot dan PostgreSQL produksi."""
        self.save(room)

    async def save_preview(self, run: dict, html: str) -> None:
        """Menyimpan hasil HTML pilot tanpa mengikat mesin pada penyimpanan produksi."""
        artifact = self.artifacts.put_immutable(
            key=f'reports/{run["id"]}.html', payload=html.encode(), content_type="text/html",
            metadata={"identity": run["identity"]},
        )
        run["html_ref"] = artifact.ref

    @contextmanager
    def exclusive(self, owner_id: str, room_id: str):
        """Menolak request ganda tanpa memblokir event loop saat provider bekerja."""
        directory = self._directory(owner_id, room_id)
        if not directory.is_dir():
            raise FileNotFoundError("Studio room was not found")
        with (directory / ".lock").open("ab") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise StudioBusyError("Studio room is busy") from error
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)
