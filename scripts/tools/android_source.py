"""Memverifikasi APK frontend mandiri terhadap input runtime backend yang sudah dirilis."""

import re
import subprocess
from pathlib import Path

from android_release_config import AndroidReleaseError

# Path mengikuti COPY runtime kedua Dockerfile, dependensi dan konfigurasi build-nya.
BACKEND_INPUTS = (
    "contracts", "persistence", "core-service/src", "core-service/alembic",
    "core-service/alembic.ini", "core-service/requirements.txt", "core-service/Dockerfile",
    "compute-worker/src", "compute-worker/requirements.txt", "compute-worker/Dockerfile",
    "requirements.lock", ".dockerignore",
)


def validate_client_source(root: Path, client_commit: str, backend_commit: str) -> None:
    """Mengizinkan commit frontend berbeda hanya bila seluruh input runtime backend identik."""
    if not all(isinstance(value, str) and re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", value)
               for value in (client_commit, backend_commit)):
        raise AndroidReleaseError("Identitas commit frontend atau backend APK tidak valid.")
    if client_commit == backend_commit:
        return
    try:
        result = subprocess.run(
            ["git", "diff", "--name-only", "--no-renames", backend_commit, client_commit, "--", *BACKEND_INPUTS],
            cwd=root, capture_output=True, text=True, check=False, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AndroidReleaseError("Riwayat sumber frontend/backend tidak dapat diperiksa.") from exc
    if result.returncode:
        raise AndroidReleaseError("Commit frontend/backend tidak tersedia untuk pemeriksaan kompatibilitas.")
    if result.stdout.strip():
        raise AndroidReleaseError("Input runtime backend berubah; deploy backend baru sebelum membangun APK ini.")
