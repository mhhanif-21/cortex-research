"""Menguji penguncian target dan kesiapan fase provision validation."""

import json
from types import SimpleNamespace

import pytest

import validation_provision
from validation_provision import (
    LOCATION,
    RESOURCE_GROUP,
    ProvisionError,
    _deployment_command,
    _compile,
    _validate_parameters,
    _write_deployment_config,
)


def _parameters(*, phase: str = "foundation", digest: str | None = None, origin: str = "") -> str:
    """Membentuk parameter kecil untuk memeriksa guard tanpa akses Azure."""
    workload = phase == "workloads"
    image_digest = digest or "sha256:" + "0" * 64
    origins = f"['{origin}']" if origin else "[]"
    return "\n".join((
        f"param resourceGroupName = '{RESOURCE_GROUP}'",
        f"param environmentTag = 'validation'",
        f"param location = '{LOCATION}'",
        f"param existingContainerAppsEnvironmentId = '{validation_provision.CONTAINER_APPS_ENVIRONMENT_ID}'",
        f"param deployWorkloads = {'true' if workload else 'false'}",
        f"param coreImageDigest = '{image_digest}'",
        f"param workerImageDigest = '{image_digest}'",
        f"param corsAllowedOrigins = {origins}",
    ))


def test_foundation_phase_is_locked_to_validation_resource_group() -> None:
    """Fase foundation hanya menerima RG validation terisolasi dan workload mati."""
    _validate_parameters("foundation", _parameters())
    with pytest.raises(ProvisionError, match="Resource group"):
        _validate_parameters("foundation", _parameters().replace(RESOURCE_GROUP, "cortex-research-prod-rg"))


def test_foundation_requires_the_verified_shared_container_apps_environment() -> None:
    """Menolak ID ACA lain agar validasi tetap pada environment yang telah diaudit."""
    text = _parameters().replace(validation_provision.CONTAINER_APPS_ENVIRONMENT_ID, "/subscriptions/other")
    with pytest.raises(ProvisionError, match="Environment"):
        _validate_parameters("foundation", text)


def test_workload_phase_requires_real_image_digests_and_https_origin() -> None:
    """Fase workload menolak digest contoh serta origin kosong atau bukan HTTPS."""
    with pytest.raises(ProvisionError, match="digest SHA-256"):
        _validate_parameters("workloads", _parameters(phase="workloads", origin="https://validation.example"))
    digest = "sha256:" + "a" * 64
    _validate_parameters("workloads", _parameters(phase="workloads", digest=digest, origin="https://validation.example"))
    with pytest.raises(ProvisionError, match="origin HTTPS"):
        _validate_parameters("workloads", _parameters(phase="workloads", digest=digest, origin="http://validation.example"))


def test_provision_defaults_to_what_if_and_separates_phases() -> None:
    """Perintah standar membentuk what-if dan deployment bernama terpisah per fase."""
    foundation = _deployment_command("foundation", "what-if")
    workloads = _deployment_command("workloads", "apply")
    assert foundation[2] == "what-if"
    assert "--no-pretty-print" in foundation
    assert "cortex-validation-foundation" in foundation
    assert "cortex-validation-workloads" in workloads
    assert workloads[2] == "create"
    assert foundation[-2:] == ["--output", "json"]


def test_deployment_config_uses_dynamic_foundation_outputs(tmp_path, monkeypatch) -> None:
    """Identitas lokal mengambil ACR dan Key Vault dari output foundation aktual."""
    monkeypatch.setattr(validation_provision, "ROOT", tmp_path)
    outputs = {
        "acrLoginServer": {"value": "validationacr123.azurecr.io"},
        "keyVaultUri": {"value": "https://validation-kv123.vault.azure.net/"},
    }
    path = _write_deployment_config(outputs)
    config = json.loads(path.read_text(encoding="utf-8"))
    assert config["registry"] == "validationacr123"
    assert config["key_vault"] == "validation-kv123"
    assert config["resource_group"] == RESOURCE_GROUP


def test_bicep_compile_runs_in_docker_with_template_and_parameter_outputs(tmp_path, monkeypatch) -> None:
    """Kompilasi template dan parameter memakai Docker serta tidak memakai Azure lokal."""
    monkeypatch.setattr(validation_provision, "ROOT", tmp_path)
    monkeypatch.setattr(validation_provision, "PARAMETER_FILES", {
        "foundation": tmp_path / "infra/azure/validation-foundation.local.bicepparam",
        "workloads": tmp_path / "infra/azure/validation-workloads.local.bicepparam",
    })
    monkeypatch.setattr(validation_provision, "COMPILED_TEMPLATE", tmp_path / "diagnostics/validation-main.json")
    monkeypatch.setattr(validation_provision, "COMPILED_PARAMETERS", {
        phase: tmp_path / f"diagnostics/validation-{phase}-parameters.json"
        for phase in validation_provision.PARAMETER_FILES
    })
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(validation_provision.subprocess, "run", fake_run)
    _compile("foundation")
    assert len(calls) == 2
    assert all(command[:3] == ["docker", "run", "--rm"] for command in calls)
    assert any("build-params" in command for command in calls)
    assert all("AZURE_CONFIG_DIR=/workspace/diagnostics/bicep-cli" in command for command in calls)
