"""Memverifikasi lock dependency, input build, dan isolasi konfigurasi image."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from scripts.ci.lock_python_dependencies import INPUT_FILES, input_digest, render_lock

ROOT = Path(__file__).resolve().parents[2]


def test_python_lock_pins_every_direct_dependency_and_matches_inputs() -> None:
    """Lock memuat pin tepat untuk input langsung dan fingerprint yang masih berlaku."""
    lock = (ROOT / "requirements.lock").read_text()
    assert f"# Input SHA-256: {input_digest(ROOT)}" in lock
    pins = {}
    for line in lock.splitlines():
        if line and not line.startswith("#"):
            match = re.fullmatch(r"([a-z0-9-]+)==([A-Za-z0-9.+!_-]+)", line)
            assert match is not None, line
            assert match[1] not in pins
            pins[match[1]] = match[2]
    for filename in INPUT_FILES:
        for line in (ROOT / filename).read_text().splitlines():
            if not line or line.startswith(("#", "-")):
                continue
            match = re.match(r"([A-Za-z0-9_.-]+)", line)
            assert match is not None
            assert re.sub(r"[-_.]+", "-", match[1]).lower() in pins


def test_dependency_fingerprint_changes_when_an_input_changes(tmp_path: Path) -> None:
    """Perubahan input requirements membuat fingerprint lock lama tidak berlaku."""
    for name in INPUT_FILES:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / name).read_bytes())
    assert input_digest(tmp_path) == input_digest(ROOT)
    changed = tmp_path / INPUT_FILES[0]
    changed.write_text(changed.read_text() + "\n# Perubahan dependency yang perlu ditinjau.\n")
    assert input_digest(tmp_path) != input_digest(ROOT)


def test_lock_renderer_normalizes_and_orders_resolved_metadata() -> None:
    """Metadata resolver dinormalisasi tanpa rentang versi atau URL eksternal."""
    report = {"install": [
        {"metadata": {"name": "Z_package", "version": "2.0.0"}},
        {"metadata": {"name": "a.package", "version": "1.0.0"}},
    ]}
    assert render_lock(report, ROOT).endswith("a-package==1.0.0\nz-package==2.0.0\n")


@pytest.mark.parametrize("metadata", [{"name": "bad/name", "version": "1.0"}, {"name": "valid", "version": "1\nsecret"}])
def test_lock_renderer_rejects_invalid_metadata(metadata: dict) -> None:
    """Nama atau versi yang dapat menyisipkan baris requirement ditolak."""
    with pytest.raises(ValueError, match="Metadata dependency"):
        render_lock({"install": [{"metadata": metadata}]}, ROOT)


def test_lock_renderer_rejects_an_empty_resolution() -> None:
    """Resolver kosong tidak boleh mengganti lock yang sah dengan file kosong."""
    with pytest.raises(ValueError, match="tidak menghasilkan"):
        render_lock({"install": []}, ROOT)


@pytest.mark.parametrize("filename", ["core-service/Dockerfile", "compute-worker/Dockerfile", "scripts/ci/Dockerfile"])
def test_python_images_install_with_shared_constraints(filename: str) -> None:
    """Semua stage dependency runtime dan test memakai lock yang sama serta pip check."""
    dockerfile = (ROOT / filename).read_text()
    assert "COPY requirements.lock ./requirements.lock" in dockerfile
    assert dockerfile.index("COPY requirements.lock") < dockerfile.index("RUN pip install")
    installs = [line for line in dockerfile.splitlines() if line.startswith("RUN pip install")]
    assert installs and all("-c requirements.lock" in line for line in installs)
    assert "pip check" in dockerfile


@pytest.mark.parametrize("filename", ["client/Dockerfile", "client/Dockerfile.android"])
def test_flutter_images_enforce_the_tracked_lock_before_copying_source(filename: str) -> None:
    """Image Flutter memakai lock existing dan menolak resolusi yang perlu mengubahnya."""
    dockerfile = (ROOT / filename).read_text()
    assert "COPY pubspec.yaml pubspec.lock ./" in dockerfile
    assert "RUN flutter pub get --enforce-lockfile" in dockerfile
    assert dockerfile.index("COPY pubspec.yaml pubspec.lock") < dockerfile.index("RUN flutter pub get") < dockerfile.index("COPY . .")
    assert "pubspec.lock" not in (ROOT / "client/.dockerignore").read_text().splitlines()


def test_build_context_excludes_credentials_and_private_artifacts() -> None:
    """Context Python dan Android mengecualikan secret, signing, serta artifact pengguna."""
    ignored = set((ROOT / ".dockerignore").read_text().splitlines())
    assert {".env", ".env.*", "docs", "private-artifacts", "diagnostics", "release-output", "apk-output", "*.jks", "*.keystore"} <= ignored
    client_ignored = (ROOT / "client/.dockerignore").read_text()
    assert "signing.local.json" in client_ignored
    assert "signing-passwords.local.json" in client_ignored
    assert "android/**/*.jks" in client_ignored
    assert {".env", ".env.*", "**/*.jks", "**/*.keystore"} <= set(client_ignored.splitlines())


def test_flutter_lock_update_uses_the_same_sdk_as_test_and_android_builds() -> None:
    """Pembaruan lock memakai stage SDK yang sama tanpa menjalankan pub upgrade."""
    client = (ROOT / "client/Dockerfile").read_text()
    android = (ROOT / "client/Dockerfile.android").read_text()
    client_sdk = next(line.split()[1] for line in client.splitlines() if line.startswith("FROM "))
    android_sdk = next(line.split()[1] for line in android.splitlines() if line.startswith("FROM "))
    assert client_sdk == android_sdk
    target = (ROOT / "Makefile").read_text().split("client-lock:\n", 1)[1].split("\n\n", 1)[0]
    assert "--target sdk" in target
    assert "flutter pub get" in target
    assert "pub upgrade" not in target


def test_pure_suites_use_cached_image_without_database_or_pip_install() -> None:
    """Contracts, tooling dan infra memakai image dependency tanpa database atau install ulang."""
    makefile = (ROOT / "Makefile").read_text()
    for target in ("test-contracts", "test-tools", "test-infra"):
        block = makefile.split(f"{target}: python-test-image\n", 1)[1].split("\n\n", 1)[0]
        assert "$(PYTHON_TEST_IMAGE)" in block
        assert "pip install" not in block
        assert "test_db.sh" not in block
    runner = (ROOT / "scripts/ci/run_database_tests.sh").read_text()
    assert "pip install" not in runner
    assert '"$PYTHON_TEST_IMAGE" python -m pytest "${test_targets[@]}"' in runner
