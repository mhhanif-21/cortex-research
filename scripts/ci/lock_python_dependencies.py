"""Mengunci versi seluruh dependensi Python 3.12 melalui laporan resolver pip."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
INPUT_FILES = (
    "contracts/requirements.txt",
    "core-service/requirements.txt",
    "core-service/requirements-test.txt",
    "compute-worker/requirements.txt",
    "compute-worker/tests/requirements.txt",
    "tests/requirements.txt",
)
RESOLVE_INPUTS = (
    "core-service/requirements-test.txt",
    "compute-worker/tests/requirements.txt",
    "tests/requirements.txt",
)


def input_digest(root: Path = ROOT) -> str:
    """Menghasilkan fingerprint path dan isi seluruh input dependency."""
    digest = hashlib.sha256()
    for name in INPUT_FILES:
        digest.update(name.encode() + b"\0" + (root / name).read_bytes() + b"\0")
    return digest.hexdigest()


def render_lock(report: dict, root: Path = ROOT) -> str:
    """Mengubah hasil resolver nyata menjadi pin transitif yang terurut."""
    packages = {}
    for item in report["install"]:
        metadata = item["metadata"]
        name = re.sub(r"[-_.]+", "-", metadata["name"]).lower()
        version = metadata["version"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name) or not re.fullmatch(r"[A-Za-z0-9.+!_-]+", version):
            raise ValueError("Metadata dependency tidak valid.")
        packages[name] = version
    if not packages:
        raise ValueError("Resolver tidak menghasilkan dependensi.")
    header = (
        "# Dependency Python 3.12 Linux; diperbarui melalui make lock-python.\n"
        f"# Input SHA-256: {input_digest(root)}\n"
    )
    return header + "".join(f"{name}=={version}\n" for name, version in sorted(packages.items()))


def main() -> int:
    """Menjalankan resolver dengan pin existing lalu mengganti lock secara atomik."""
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError("Lock harus dibuat menggunakan Python 3.12 melalui Make/Docker.")
    lock = ROOT / "requirements.lock"
    with TemporaryDirectory() as directory:
        report = Path(directory) / "pip-report.json"
        command = [sys.executable, "-m", "pip", "install", "--dry-run", "--ignore-installed", "--quiet", "--report", str(report)]
        if lock.exists():
            command.extend(["-c", str(lock)])
        for name in RESOLVE_INPUTS:
            command.extend(["-r", str(ROOT / name)])
        subprocess.run(command, cwd=ROOT, check=True)
        content = render_lock(json.loads(report.read_text()))
    temporary = lock.with_suffix(".lock.tmp")
    temporary.write_text(content)
    temporary.replace(lock)
    print("Lock dependency Python tersimpan; pin existing dipertahankan.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
