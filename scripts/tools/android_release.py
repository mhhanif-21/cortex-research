"""Pemeriksaan konfigurasi dan pengemasan APK Android release bertanda tangan."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

from deployment_environment import (
    DeploymentConfigurationError,
    ROOT,
    load_deployment_environment,
)

IMAGE = "cortex-research-client-android"
CONFIG_FIELDS = {"keystore_path", "password_file", "key_alias"}
PASSWORD_FIELDS = {"store_password", "key_password"}


class AndroidReleaseError(RuntimeError):
    """Kegagalan release dengan pesan aman tanpa nilai rahasia."""


def _project_file(relative_path: str, label: str) -> Path:
    """Memastikan path lokal tetap berada di dalam root proyek."""
    candidate = Path(relative_path)
    if candidate.is_absolute():
        raise AndroidReleaseError(f"Path {label} harus relatif terhadap proyek.")
    resolved = (ROOT / candidate).resolve()
    if resolved == ROOT.resolve() or ROOT.resolve() not in resolved.parents:
        raise AndroidReleaseError(f"Path {label} harus berada di dalam proyek.")
    return resolved


def _read_json(path: Path, message: str) -> dict[str, object]:
    """Membaca JSON lokal dan menyembunyikan detail isi file saat gagal."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise AndroidReleaseError(message) from exc
    if not isinstance(value, dict):
        raise AndroidReleaseError(message)
    return value


def _load_environment(environment: str) -> dict[str, str]:
    """Memuat deployment dan memastikan seluruh nilai runtime Android tersedia."""
    try:
        config = load_deployment_environment(environment, root=ROOT)
    except DeploymentConfigurationError as exc:
        raise AndroidReleaseError(str(exc)) from exc
    required = ("android_application_id", "core_api_url", "supabase_url")
    if any(not config.get(key) for key in required):
        raise AndroidReleaseError(
            "Environment memerlukan android_application_id, core_api_url, dan supabase_url."
        )
    if not re.fullmatch(
        r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+",
        config["android_application_id"],
    ):
        raise AndroidReleaseError("android_application_id bukan nama paket Android yang valid.")
    return config


def _load_signing(environment_config: dict[str, str]) -> tuple[Path, dict[str, str]]:
    """Memuat keystore dan password lokal yang tidak boleh masuk image atau log."""
    config_path = _project_file(
        environment_config.get("android_signing_config", "client/signing.local.json"),
        "konfigurasi signing",
    )
    signing = _read_json(config_path, "File konfigurasi signing tidak tersedia atau tidak valid.")
    if set(signing) != CONFIG_FIELDS or any(
        not isinstance(signing.get(key), str) or not str(signing[key]).strip()
        for key in CONFIG_FIELDS
    ):
        raise AndroidReleaseError("Konfigurasi signing wajib memuat path keystore, password, dan alias.")
    keystore = _project_file(str(signing["keystore_path"]), "keystore")
    password_path = _project_file(str(signing["password_file"]), "file password")
    if not keystore.is_file():
        raise AndroidReleaseError("Keystore release belum tersedia di path proyek yang dikonfigurasi.")
    if not password_path.is_file():
        raise AndroidReleaseError("File password signing belum tersedia.")
    if os.name == "posix" and stat.S_IMODE(password_path.stat().st_mode) & 0o077:
        raise AndroidReleaseError("Izin file password signing harus dibatasi hanya untuk pemilik.")
    passwords = _read_json(password_path, "File password signing tidak tersedia atau tidak valid.")
    if set(passwords) != PASSWORD_FIELDS or any(
        not isinstance(passwords.get(key), str)
        or not passwords[key]
        or "\n" in passwords[key]
        or "\r" in passwords[key]
        for key in PASSWORD_FIELDS
    ):
        raise AndroidReleaseError("File password signing wajib memiliki dua password satu baris.")
    return keystore, {
        "ANDROID_KEY_ALIAS": str(signing["key_alias"]).strip(),
        "ANDROID_KEYSTORE_PASSWORD": str(passwords["store_password"]),
        "ANDROID_KEY_PASSWORD": str(passwords["key_password"]),
    }


def _load_anon_key(environment_config: dict[str, str]) -> str:
    """Membaca kunci publik Supabase dari file lokal atau Key Vault tanpa mencetaknya."""
    key_file = environment_config.get("supabase_anon_key_file")
    if key_file:
        path = _project_file(key_file, "kunci anon Supabase")
        try:
            value = path.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise AndroidReleaseError("File kunci anon Supabase tidak dapat dibaca.") from exc
    else:
        vault = environment_config.get("key_vault")
        secret_name = environment_config.get("supabase_anon_key_secret_name")
        if not vault or not secret_name:
            raise AndroidReleaseError(
                "Konfigurasikan supabase_anon_key_file atau Key Vault dan nama secret anon key."
            )
        try:
            result = subprocess.run(
                [
                    "az", "keyvault", "secret", "show", "--vault-name", vault,
                    "--name", secret_name, "--query", "value", "-o", "tsv",
                ],
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise AndroidReleaseError("Kunci anon Supabase tidak dapat dimuat dari Key Vault.") from exc
        if result.returncode:
            raise AndroidReleaseError("Key Vault menolak pembacaan kunci anon Supabase.")
        value = result.stdout.strip()
    if not value or "\n" in value or "\r" in value:
        raise AndroidReleaseError("Kunci anon Supabase kosong atau formatnya tidak valid.")
    return value


def _run(arguments: list[str], *, environment: dict[str, str] | None = None) -> str:
    """Menjalankan tool Android tanpa meneruskan keluaran yang mungkin sensitif."""
    try:
        result = subprocess.run(
            arguments,
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
            timeout=1800,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AndroidReleaseError(
            "Perintah Android release gagal dijalankan atau melewati batas waktu."
        ) from exc
    if result.returncode:
        raise AndroidReleaseError(
            "Perintah Android release gagal; periksa prasyarat tanpa membagikan log rahasia."
        )
    return result.stdout


def _apk_path(environment: str) -> Path:
    """Menghasilkan path APK tetap per environment di folder unduhan proyek."""
    return ROOT / "apk-output" / f"cortex-research-client-{environment}-release.apk"


def _metadata_path(apk: Path) -> Path:
    """Menghasilkan path sidecar metadata APK tanpa menaruh rahasia."""
    return apk.with_suffix(".metadata.json")


def _inspect_apk(apk: Path) -> tuple[str, str]:
    """Memeriksa signature dan application ID aktual melalui Android build tools."""
    try:
        relative = apk.relative_to(ROOT)
    except ValueError as exc:
        raise AndroidReleaseError("APK harus berada di dalam proyek.") from exc
    container_path = f"/workspace/{relative.as_posix()}"
    result = _run(
        [
            "docker", "run", "--rm", "-v", f"{ROOT}:/workspace:ro", IMAGE,
            "sh", "-c",
            "apksigner verify --print-certs \"$1\" && aapt dump badging \"$1\"",
            "sh", container_path,
        ]
    )
    cert_match = re.search(
        r"Signer #1 certificate SHA-256 digest: ([0-9a-fA-F:]+)", result
    )
    app_match = re.search(r"^package: name='([^']+)'", result, re.M)
    if cert_match is None or app_match is None:
        raise AndroidReleaseError("Signature atau application ID APK tidak dapat diverifikasi.")
    return app_match.group(1), cert_match.group(1).replace(":", "").lower()


def preflight(environment: str) -> Path:
    """Memastikan semua konfigurasi release tersedia tanpa memulai build."""
    config = _load_environment(environment)
    _load_signing(config)
    _load_anon_key(config)
    return _apk_path(environment)


def build_release(environment: str) -> Path:
    """Membangun APK signed release dan mencatat hash environment nonrahasia."""
    config = _load_environment(environment)
    keystore, signing_environment = _load_signing(config)
    anon_key = _load_anon_key(config)
    apk = _apk_path(environment)
    apk.parent.mkdir(parents=True, exist_ok=True)
    image_environment = os.environ.copy()
    image_environment.update(signing_environment)
    image_environment.update(
        {
            "ANDROID_APPLICATION_ID": config["android_application_id"],
            "ANDROID_KEYSTORE_PATH": "/run/secrets/release.keystore",
            "CORE_API_BASE_URL": config["core_api_url"],
            "SUPABASE_URL": config["supabase_url"],
            "SUPABASE_ANON_KEY": anon_key,
        }
    )
    _run(["docker", "build", "-f", "client/Dockerfile.android", "-t", IMAGE, "client"])
    command = (
        "flutter build apk --release "
        "--dart-define=CORE_API_BASE_URL=\"$CORE_API_BASE_URL\" "
        "--dart-define=SUPABASE_URL=\"$SUPABASE_URL\" "
        "--dart-define=SUPABASE_ANON_KEY=\"$SUPABASE_ANON_KEY\" "
        "--dart-define=ANDROID_APPLICATION_ID=\"$ANDROID_APPLICATION_ID\" "
        "--dart-define=CLIENT_RUNTIME_MODE=production "
        "--dart-define=CLIENT_REPOSITORY_BINDING=core-http && "
        f"cp build/app/outputs/flutter-apk/app-release.apk /out/{apk.name}"
    )
    _run(
        [
            "docker", "run", "--rm", "-v", f"{apk.parent}:/out",
            "-v", f"{keystore}:/run/secrets/release.keystore:ro",
            "-v", "cortex-research-android-gradle:/root/.gradle",
            "-e", "ANDROID_APPLICATION_ID", "-e", "ANDROID_KEYSTORE_PATH",
            "-e", "ANDROID_KEYSTORE_PASSWORD", "-e", "ANDROID_KEY_ALIAS",
            "-e", "ANDROID_KEY_PASSWORD", "-e", "CORE_API_BASE_URL",
            "-e", "SUPABASE_URL", "-e", "SUPABASE_ANON_KEY",
            IMAGE, "sh", "-c", command,
        ],
        environment=image_environment,
    )
    package_id, certificate_digest = _inspect_apk(apk)
    metadata = {
        "environment": environment,
        "application_id": package_id,
        "core_api_url": config["core_api_url"],
        "supabase_url": config["supabase_url"],
        "supabase_anon_key_sha256": hashlib.sha256(anon_key.encode()).hexdigest(),
        "certificate_sha256": certificate_digest,
        "apk_sha256": hashlib.sha256(apk.read_bytes()).hexdigest(),
    }
    if package_id != config["android_application_id"]:
        apk.unlink(missing_ok=True)
        raise AndroidReleaseError("Application ID APK tidak cocok dengan environment deployment.")
    _metadata_path(apk).write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return apk


def verify_release(environment: str) -> Path:
    """Memverifikasi signature, sertifikat, hash APK, dan metadata environment."""
    config = _load_environment(environment)
    apk = _apk_path(environment)
    metadata_path = _metadata_path(apk)
    if not apk.is_file() or not metadata_path.is_file():
        raise AndroidReleaseError("APK atau metadata release belum tersedia di apk-output.")
    metadata = _read_json(metadata_path, "Metadata release tidak dapat dibaca.")
    anon_key = _load_anon_key(config)
    package_id, certificate_digest = _inspect_apk(apk)
    actual = {
        "environment": environment,
        "application_id": package_id,
        "core_api_url": config.get("core_api_url"),
        "supabase_url": config.get("supabase_url"),
        "supabase_anon_key_sha256": hashlib.sha256(anon_key.encode()).hexdigest(),
        "certificate_sha256": certificate_digest,
        "apk_sha256": hashlib.sha256(apk.read_bytes()).hexdigest(),
    }
    if metadata != actual or package_id != config.get("android_application_id"):
        raise AndroidReleaseError(
            "Signature, hash, application ID, atau environment metadata tidak cocok."
        )
    return apk


def main() -> int:
    """Menjalankan preflight, build, atau verifikasi APK release dari CLI."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preflight", "build", "verify"))
    parser.add_argument("--environment", required=True)
    arguments = parser.parse_args()
    try:
        if arguments.action == "preflight":
            result = preflight(arguments.environment)
            print(f"Konfigurasi release siap; keluaran APK: {result.relative_to(ROOT)}")
        elif arguments.action == "build":
            result = build_release(arguments.environment)
            print(f"APK release bertanda tangan: {result.relative_to(ROOT)}")
        else:
            result = verify_release(arguments.environment)
            print(f"Verifikasi APK berhasil: {result.relative_to(ROOT)}")
    except AndroidReleaseError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
