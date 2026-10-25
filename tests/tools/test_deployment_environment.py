"""Verifikasi pemisahan identitas dan penolakan konfigurasi deployment rahasia."""

import json
from pathlib import Path

import pytest

from deployment_environment import DeploymentConfigurationError, load_deployment_environment


def _write_config(root: Path, **extra: str) -> None:
    """Menulis parameter resource terisolasi untuk pengujian konfigurasi."""
    directory = root / "infra" / "azure"
    directory.mkdir(parents=True)
    config = dict(resource_group="test-rg", core_app="test-api", worker_job="test-worker", migrate_job="test-migrate", registry="testregistry")
    config.update(extra)
    (directory / "production.deployment.local.json").write_text(json.dumps(config))


@pytest.mark.parametrize("environment", ["validation", "staging", "unknown", "../production"])
def test_nonproduction_is_rejected_before_loading_identity(tmp_path: Path, environment: str) -> None:
    """Target selain production ditolak meskipun konfigurasi production tersedia."""
    _write_config(tmp_path)
    with pytest.raises(DeploymentConfigurationError, match="Hanya environment production"):
        load_deployment_environment(environment, root=tmp_path)


def test_explicit_identity_and_project_paths(tmp_path: Path) -> None:
    """Identitas dan referensi konfigurasi di dalam proyek diterima tanpa membaca rahasia."""
    _write_config(tmp_path, android_signing_config="client/android/signing.local.json")
    config = load_deployment_environment("production", root=tmp_path)
    assert config["core_app"] == "test-api"
    assert config["database_schema"] == "cortex"


@pytest.mark.parametrize("extra", [
    {"password": "must-not-echo"},
    {"core_api_url": "https://user:must-not-echo@example.com"},
    {"core_api_url": "http://example.com"},
    {"supabase_anon_key_file": "../outside.secret"},
    {"resource_group": "test\ninvalid"},
])
def test_invalid_parameters_fail_without_echo(tmp_path: Path, extra: dict[str, str]) -> None:
    """Parameter rahasia, path keluar proyek, dan URL tidak aman ditolak tanpa nilainya."""
    _write_config(tmp_path, **extra)
    with pytest.raises(DeploymentConfigurationError) as error:
        load_deployment_environment("production", root=tmp_path)
    assert "must-not-echo" not in str(error.value)
