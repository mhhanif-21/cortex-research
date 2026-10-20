#!/usr/bin/env python3
"""Memeriksa batas panjang baris source backend dan frontend."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_LIMIT = 350
CLIENT_LIMIT = 600
BACKEND_PATHS = (
    "contracts",
    "core-service/src",
    "compute-worker/src",
    "persistence",
    "scripts",
)
BACKEND_TEST_PATHS = (
    "core-service/tests",
    "compute-worker/tests",
    "tests/contracts",
    "tests/core-service",
    "tests/compute_worker",
    "tests/e2e",
    "tests/tools",
)
CLIENT_PATHS = ("client/lib", "client/test")
SKIP_DIRECTORIES = {
    ".dart_tool",
    ".git",
    ".gradle",
    ".pytest_cache",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "vendor",
}
GENERATED_SUFFIXES = (".g.dart", ".freezed.dart", ".generated.py")
GENERATED_NAMES = {"*_pb2.py", "*_pb2_grpc.py"}


def is_generated(path: Path) -> bool:
    """Mengenali berkas hasil generator yang tidak menjadi sumber utama."""

    return path.name.endswith(GENERATED_SUFFIXES) or any(
        path.match(pattern) for pattern in GENERATED_NAMES
    )


def iter_source_files(root: Path, relative_paths: tuple[str, ...]) -> list[Path]:
    """Mengumpulkan source Python dan Dart sambil melewati artefak build."""

    files: list[Path] = []
    for relative_path in relative_paths:
        source_root = root / relative_path
        if not source_root.exists():
            continue
        for path in source_root.rglob("*"):
            if not path.is_file() or path.suffix not in {".py", ".dart"}:
                continue
            if any(part in SKIP_DIRECTORIES for part in path.relative_to(root).parts):
                continue
            if not is_generated(path):
                files.append(path)
    return sorted(set(files))


def check_line_limits(root: Path, *, include_backend_tests: bool = False) -> list[str]:
    """Memeriksa batas source dan frontend, dengan test backend sebagai opsi."""

    findings: list[str] = []
    backend_paths = BACKEND_PATHS
    if include_backend_tests:
        backend_paths += BACKEND_TEST_PATHS
    groups = ((backend_paths, BACKEND_LIMIT), (CLIENT_PATHS, CLIENT_LIMIT))
    for relative_paths, limit in groups:
        for path in iter_source_files(root, relative_paths):
            try:
                line_count = len(path.read_text(encoding="utf-8").splitlines())
            except (OSError, UnicodeDecodeError) as error:
                findings.append(f"{path}: tidak dapat dibaca ({error})")
                continue
            if line_count > limit:
                findings.append(f"{path}: {line_count} baris melebihi batas {limit}")
    return findings


def main(argv: list[str] | None = None) -> int:
    """Menjalankan pemeriksaan dan mengembalikan status untuk integrasi CI."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="direktori proyek yang menjadi akar pemeriksaan",
    )
    parser.add_argument(
        "--include-backend-tests",
        action="store_true",
        help="sertakan suite test backend lama dalam pemeriksaan batas baris",
    )
    arguments = parser.parse_args(argv)
    findings = check_line_limits(
        arguments.root.resolve(),
        include_backend_tests=arguments.include_backend_tests,
    )
    if findings:
        print("\n".join(findings), file=sys.stderr)
        return 1
    print("Batas baris backend dan client terpenuhi.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
