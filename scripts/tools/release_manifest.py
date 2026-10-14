"""Penyimpanan manifest release dan identitas sumber yang dapat ditelusuri."""

from __future__ import annotations

import ast
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
RELEASE_DIR = ROOT / "release-output"


class ReleaseError(RuntimeError):
    """Kesalahan orkestrasi release dengan pesan yang aman untuk operator."""


def _git(root: Path, *arguments: str) -> str:
    """Menjalankan git tanpa menampilkan detail perubahan atau kemungkinan secret."""
    result = subprocess.run(
        ["git", *arguments], cwd=root, check=False, capture_output=True, text=True
    )
    if result.returncode:
        raise ReleaseError("Metadata Git tidak dapat dibaca.")
    return result.stdout.strip()


def source_identity(root: Path = ROOT) -> dict[str, Any]:
    """Menghasilkan SHA commit dan penanda perubahan lokal tanpa menyalin diff."""
    commit = _git(root, "rev-parse", "HEAD")
    status = _git(root, "status", "--porcelain", "--untracked-files=all")
    marker = None
    if status:
        marker = "dirty:" + hashlib.sha256(status.encode("utf-8")).hexdigest()
    return {"commit": commit, "source_marker": marker, "source_clean": not bool(status)}


def schema_head(root: Path = ROOT) -> str:
    """Menemukan satu revision Alembic head dari metadata sumber lokal."""
    versions = root / "core-service" / "alembic" / "versions"
    revisions: set[str] = set()
    parents: set[str] = set()
    for path in versions.glob("*.py"):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError) as exc:
            raise ReleaseError("Metadata migration lokal tidak dapat dibaca.") from exc
        values: dict[str, Any] = {}
        for node in tree.body:
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                value_node = node.value
                for target in targets:
                    if isinstance(target, ast.Name) and target.id in {"revision", "down_revision"}:
                        try:
                            values[target.id] = ast.literal_eval(value_node)
                        except (ValueError, TypeError):
                            pass
        revision = values.get("revision")
        if isinstance(revision, str):
            down_revision = values.get("down_revision")
            revisions.add(revision)
            if isinstance(down_revision, str):
                parents.add(down_revision)
            elif isinstance(down_revision, tuple):
                parents.update(value for value in down_revision if isinstance(value, str))
    heads = revisions.difference(parents)
    if len(heads) != 1:
        raise ReleaseError("Migration lokal harus memiliki tepat satu schema head.")
    return next(iter(heads))


def release_path(release_id: str, directory: Path = RELEASE_DIR) -> Path:
    """Membentuk lokasi manifest setelah validasi identifier release."""
    if not release_id or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for char in release_id):
        raise ReleaseError("ID release tidak valid.")
    return directory / f"{release_id}.json"


def save_manifest(manifest: dict[str, Any], directory: Path | None = None) -> Path:
    """Menyimpan manifest secara atomik agar partial write tidak tampak sebagai release."""
    directory = directory or environment_release_dir(str(manifest.get("environment", "")))
    path = release_path(str(manifest.get("release_id", "")), directory)
    directory.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)
    return path


def load_manifest(release_id: str, directory: Path = RELEASE_DIR) -> dict[str, Any]:
    """Memuat manifest release dan menolak file rusak atau bentuk tidak dikenal."""
    path = release_path(release_id, directory)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReleaseError("Manifest release tidak tersedia atau tidak valid.") from exc
    if not isinstance(value, dict) or value.get("release_id") != release_id:
        raise ReleaseError("Manifest release tidak valid.")
    return value


def new_manifest(release_id: str, config: dict[str, str], root: Path = ROOT) -> dict[str, Any]:
    """Membuat catatan rilis awal dengan pasangan image dan schema head yang diharapkan."""
    if config.get("database_schema", "cortex") != "cortex":
        raise ReleaseError("Release baru memerlukan database_schema cortex; konfigurasi legacy harus diselaraskan.")
    return {
        "release_id": release_id,
        "environment": config["environment"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        **source_identity(root),
        "registry": config["registry"],
        "registry_server": None,
        "resources": {
            key: config[key]
            for key in ("resource_group", "core_app", "worker_job", "migrate_job", "registry")
        },
        "images": {"core": None, "worker": None},
        "digests": {"core": None, "worker": None},
        "revisions": {"core": None},
        "migration": {"job": config["migrate_job"], "execution": None, "status": "not_started"},
        "schema": {"name": config.get("database_schema", "cortex"), "head": schema_head(root)},
        "rollout": {"previous": None, "observed": None},
        "readiness": {"status": "not_checked", "smoke": "not_checked"},
        "state": "preparing",
    }


def environment_release_dir(environment: str, root: Path = ROOT) -> Path:
    """Mengembalikan folder manifest yang terisolasi berdasarkan environment."""
    if not environment or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for char in environment):
        raise ReleaseError("Nama environment tidak valid.")
    return root / "release-output" / environment
