"""Uji batas konfigurasi, keamanan path, dan verifikasi APK Android release."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import android_release


def _environment_config() -> dict[str, str]:
    """Menyediakan konfigurasi environment tanpa nilai rahasia."""
    return {
        "android_application_id": "io.example.validation",
        "core_api_url": "https://api.example.invalid",
        "supabase_url": "https://project.example.invalid",
    }


def test_environment_requires_android_runtime_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Environment tanpa application ID, API, atau Supabase URL gagal tertutup."""
    monkeypatch.setattr(
        android_release,
        "load_deployment_environment",
        lambda *_args, **_kwargs: {"core_api_url": "https://api.example.invalid"},
    )

    with pytest.raises(android_release.AndroidReleaseError, match="android_application_id"):
        android_release._load_environment("validation")


def test_preflight_reports_missing_signing_configuration_safely(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Preflight meminta konfigurasi signing lokal tanpa membaca password apa pun."""
    monkeypatch.setattr(android_release, "ROOT", tmp_path)
    monkeypatch.setattr(
        android_release, "load_deployment_environment", lambda *_args, **_kwargs: _environment_config()
    )

    with pytest.raises(android_release.AndroidReleaseError, match="konfigurasi signing") as error:
        android_release.preflight("validation")

    assert "password" not in str(error.value).lower()


@pytest.mark.parametrize(
    ("keystore_path", "password_path"),
    [
        ("../outside/release.jks", "client/signing-passwords.local.json"),
        ("client/android/keys/release.jks", "../outside/passwords.json"),
    ],
)
def test_signing_configuration_rejects_path_traversal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    keystore_path: str,
    password_path: str,
) -> None:
    """Path konfigurasi keystore yang keluar dari root proyek ditolak."""
    monkeypatch.setattr(android_release, "ROOT", tmp_path)
    client_directory = tmp_path / "client"
    client_directory.mkdir()
    (client_directory / "signing.local.json").write_text(
        json.dumps(
            {
                "keystore_path": keystore_path,
                "password_file": password_path,
                "key_alias": "release",
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(
        android_release.AndroidReleaseError,
        match="Path (keystore|file password)",
    ):
        android_release._load_signing({})


def test_verify_release_rejects_environment_metadata_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Metadata yang tidak cocok dengan APK dan environment menyebabkan penolakan."""
    monkeypatch.setattr(android_release, "ROOT", tmp_path)
    monkeypatch.setattr(android_release, "_load_environment", lambda _name: _environment_config())
    monkeypatch.setattr(android_release, "_load_anon_key", lambda _config: "")
    monkeypatch.setattr(
        android_release,
        "_inspect_apk",
        lambda _apk: ("io.example.validation", "certificate-digest"),
    )
    apk = android_release._apk_path("validation")
    apk.parent.mkdir(parents=True)
    apk.write_bytes(b"apk bytes for integrity hashing")
    android_release._metadata_path(apk).write_text(
        json.dumps({"environment": "production"}),
        encoding="utf-8",
    )

    with pytest.raises(android_release.AndroidReleaseError, match="metadata tidak cocok"):
        android_release.verify_release("validation")
