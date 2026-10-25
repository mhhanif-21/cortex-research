"""Konfigurasi runtime, signing dan kunci publik untuk APK production."""

from __future__ import annotations

import base64
import json
import os
import re
import stat
import subprocess
from pathlib import Path

from deployment_environment import DeploymentConfigurationError, ROOT, load_deployment_environment

IMAGE = "cortex-research-client-android"
CONFIG_FIELDS = {"keystore_path", "password_file", "key_alias", "certificate_sha256"}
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
    config["environment"] = environment
    return config


def _load_signing(environment_config: dict[str, str]) -> tuple[Path, dict[str, str], str]:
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
        raise AndroidReleaseError("Konfigurasi signing wajib memuat path keystore, password, alias, dan certificate_sha256.")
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
    certificate = str(signing["certificate_sha256"]).replace(":", "").lower()
    if not re.fullmatch(r"[a-f0-9]{64}", certificate):
        raise AndroidReleaseError("certificate_sha256 signing harus berupa fingerprint SHA-256 yang diharapkan.")
    return keystore, {
        "ANDROID_KEY_ALIAS": str(signing["key_alias"]).strip(),
        "ANDROID_KEYSTORE_PASSWORD": str(passwords["store_password"]),
        "ANDROID_KEY_PASSWORD": str(passwords["key_password"]),
    }, certificate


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
    if value.startswith("sb_publishable_") and len(value) > len("sb_publishable_"):
        return value
    try:
        payload = value.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if not isinstance(claims, dict) or claims.get("role") != "anon":
            raise ValueError
    except (ValueError, IndexError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise AndroidReleaseError("APK hanya menerima publishable key atau JWT ber-role anon.") from exc
    return value

