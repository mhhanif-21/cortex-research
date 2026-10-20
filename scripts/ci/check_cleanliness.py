#!/usr/bin/env python3
"""Pemeriksa kebersihan kode: emoji, garis dekoratif, dan batas ukuran file."""

from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path

DEFAULT_SCAN_DIRS = [
    "contracts",
    "persistence",
    "core-service/src",
    "compute-worker/src",
    "client/lib",
    "client/test",
    "scripts",
]

DOCSTRING_SCAN_DIRS = [
    "contracts",
    "persistence",
    "core-service/src",
    "compute-worker/src",
]

DOCSTRING_BASELINE_PATH = Path("scripts/ci/docstring_baseline.txt")

SIZE_RULES = [
    ("persistence", ".py", 350),
    ("core-service/src", ".py", 350),
    ("compute-worker/src", ".py", 350),
    ("contracts", ".py", 350),
    ("scripts", ".py", 350),
    ("client/lib", ".dart", 600),
    ("client/test", ".dart", 600),
]

SKIP_DIR_NAMES = {
    "__pycache__",
    ".git",
    ".dart_tool",
    "build",
    ".gradle",
    ".pytest_cache",
    ".idea",
}

EMOJI_PATTERN = re.compile(
    "["
    "\U0001F1E6-\U0001F1FF"
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U00002B00-\U00002BFF"
    "\U0000FE00-\U0000FE0F"
    "]"
)

SEPARATOR_PATTERN = re.compile(
    r"^\s*(?:#|//|;|/\*|\*|<!--)?\s*([=\-_*~#+])\1{5,}\s*(?:\*/|-->)?\s*$"
)

BOX_DRAWING_PATTERN = re.compile(r"[\u2500-\u257F]{4,}")

BOX_ONLY_LINE_PATTERN = re.compile(r"^\s*[\u2500-\u257F\s]+$")


def iter_files(scan_dirs: list[str]) -> list[Path]:
    """Mengumpulkan berkas sumber yang akan diperiksa dari direktori terpilih."""
    files: list[Path] = []
    for scan_dir in scan_dirs:
        root = Path(scan_dir)
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            if any(part in SKIP_DIR_NAMES for part in path.parts):
                continue
            if path.suffix not in {".py", ".dart"}:
                continue
            files.append(path)
    return sorted(files)


def check_cleanliness(path: Path) -> list[str]:
    """Memeriksa emoji dan garis dekoratif pada satu berkas sumber."""
    findings: list[str] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (UnicodeDecodeError, OSError):
        return findings
    for number, line in enumerate(lines, start=1):
        if EMOJI_PATTERN.search(line):
            findings.append(f"{path}:{number}: emoji terdeteksi")
        if SEPARATOR_PATTERN.match(line):
            findings.append(f"{path}:{number}: garis pembatas dekoratif terdeteksi")
        if BOX_DRAWING_PATTERN.search(line) and not BOX_ONLY_LINE_PATTERN.match(line):
            findings.append(f"{path}:{number}: garis pembatas kotak terdeteksi")
    return findings


def check_file_size(path: Path) -> list[str]:
    """Memeriksa batas jumlah baris berkas backend dan frontend."""
    text = str(path)
    limit = None
    for prefix, suffix, rule_limit in SIZE_RULES:
        if path.suffix == suffix and text.startswith(prefix):
            limit = rule_limit
            break
    if limit is None:
        return []
    try:
        line_count = len(path.read_text(encoding="utf-8").splitlines())
    except (UnicodeDecodeError, OSError):
        return []
    if line_count > limit:
        return [f"{path}: {line_count} baris melebihi batas {limit}"]
    return []


def collect_missing_docstrings(path: Path) -> list[str]:
    """Mengumpulkan penanda docstring modul, kelas publik, dan fungsi publik yang hilang."""

    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError, OSError):
        return []

    markers: list[str] = []
    rel = str(path)

    def record(node: ast.AST, qualname: str) -> None:
        if not ast.get_docstring(node, clean=False):
            markers.append(f"{rel}::{qualname}")

    record(tree, "<module>")
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            if not node.name.startswith("_"):
                record(node, node.name)
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and not child.name.startswith("_"):
                        record(child, f"{node.name}.{child.name}")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
            record(node, node.name)
    return markers


def load_docstring_baseline() -> set[str]:
    """Memuat daftar docstring hilang yang telah dibaselined agar lint tetap lulus."""

    if not DOCSTRING_BASELINE_PATH.exists():
        return set()
    return {
        line.strip()
        for line in DOCSTRING_BASELINE_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }


def main() -> int:
    """Menjalankan seluruh pemeriksaan dan mengembalikan kode keluar proses."""
    parser = argparse.ArgumentParser(description="Pemeriksa kebersihan kode Cortex Research.")
    parser.add_argument(
        "paths",
        nargs="*",
        default=DEFAULT_SCAN_DIRS,
        help="Direktori yang diperiksa, default ke direktori sumber utama.",
    )
    args = parser.parse_args()

    files = iter_files(args.paths)
    findings: list[str] = []
    for path in files:
        findings.extend(check_cleanliness(path))
        findings.extend(check_file_size(path))

    baseline = load_docstring_baseline()
    docstring_files = [path for path in iter_files(DOCSTRING_SCAN_DIRS) if path.suffix == ".py"]
    for path in docstring_files:
        for marker in collect_missing_docstrings(path):
            if marker not in baseline:
                findings.append(f"{marker}: docstring publik hilang (pelanggaran baru)")

    if findings:
        print("Pemeriksaan kebersihan GAGAL:")
        for finding in findings:
            print(f"  {finding}")
        print(f"Total pelanggaran: {len(findings)} dari {len(files)} berkas.")
        return 1

    print(f"Pemeriksaan kebersihan LULUS untuk {len(files)} berkas.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
