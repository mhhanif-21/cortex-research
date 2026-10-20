#!/usr/bin/env python3
"""Memeriksa warna mentah pada kode UI yang wajib mengikuti token tema."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

DEFAULT_PATHS = ("client/lib/features",)
EXEMPT_PREFIXES = ("client/lib/core/theme", "client/lib/features/reader")
RAW_COLOR_PATTERN = re.compile(r"Color\(0x|Colors\.|AppColors\.")


def iter_dart_files(targets: list[str]) -> list[Path]:
    """Mengumpulkan berkas Dart dari path yang diberikan."""
    files: list[Path] = []
    for target in targets:
        path = Path(target)
        if path.is_file() and path.suffix == ".dart":
            files.append(path)
        elif path.is_dir():
            files.extend(sorted(path.rglob("*.dart")))
    return files


def is_exempt(path: Path) -> bool:
    """Menentukan berkas yang dikecualikan dari pemeriksaan warna mentah."""
    return any(str(path).startswith(prefix) for prefix in EXEMPT_PREFIXES)


def scan_line(line: str) -> bool:
    """Mengembalikan benar bila baris memuat warna mentah yang dilarang."""
    stripped = line.strip()
    if stripped.startswith("//"):
        return False
    normalized = stripped.replace("Colors.transparent", "")
    return bool(RAW_COLOR_PATTERN.search(normalized))


def main() -> int:
    """Menjalankan pemeriksaan dan mengembalikan kode keluar."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--paths",
        nargs="+",
        default=list(DEFAULT_PATHS),
        help="Path berkas atau direktori yang diperiksa.",
    )
    args = parser.parse_args()
    violations: list[str] = []
    for path in iter_dart_files(args.paths):
        if is_exempt(path):
            continue
        for number, line in enumerate(path.read_text().splitlines(), start=1):
            if scan_line(line):
                violations.append(f"{path}:{number}: {line.strip()}")
    if not violations:
        print("Pemeriksaan warna mentah LULUS.")
        return 0
    print("Ditemukan warna mentah pada UI:")
    for violation in violations:
        print(f"  {violation}")
    print(
        "Gunakan AppThemeTokens melalui context.appThemeTokens atau Theme.of(context)."
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
