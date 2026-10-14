"""Menyiapkan what-if dan penerapan Azure validation secara bertahap dan terkunci."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from deployment_audit_config import redact

ROOT = Path(__file__).resolve().parents[2]
RESOURCE_GROUP = "cortex-research-validation-rg"
LOCATION = "indonesiacentral"
CONTAINER_APPS_ENVIRONMENT_ID = (
    "/subscriptions/3826b04d-f051-45cb-8722-d6c5adbc77de/resourceGroups/"
    "cortex-research-prod-rg/providers/Microsoft.App/managedEnvironments/cortexresearchprodrgaca"
)
PARAMETER_FILES = {
    "foundation": ROOT / "infra/azure/validation-foundation.local.bicepparam",
    "workloads": ROOT / "infra/azure/validation-workloads.local.bicepparam",
}
COMPILED_TEMPLATE = ROOT / "diagnostics/validation-main.json"
COMPILED_PARAMETERS = {
    phase: ROOT / f"diagnostics/validation-{phase}-parameters.json" for phase in PARAMETER_FILES
}
WORKLOAD_NAMES = {
    "core_app": "cortex-validation-core",
    "worker_job": "cortex-validation-worker",
    "migrate_job": "cortex-validation-migrate",
}


class ProvisionError(RuntimeError):
    """Kesalahan validasi atau eksekusi tanpa menampilkan parameter sensitif."""


def _read_parameters(phase: str) -> str:
    """Membaca berkas Bicep lokal yang sesuai dengan fase yang diminta."""
    path = PARAMETER_FILES[phase]
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProvisionError(f"Berkas parameter fase {phase} belum tersedia.") from exc


def _parameter(text: str, name: str) -> str | None:
    """Mengambil literal string atau boolean tanpa mencetak isi berkas parameter."""
    match = re.search(rf"^param {re.escape(name)}\s*=\s*'([^']*)'\s*$", text, re.M)
    if match:
        return match.group(1)
    match = re.search(rf"^param {re.escape(name)}\s*=\s*(true|false)\s*$", text, re.M)
    return match.group(1) if match else None


def _validate_parameters(phase: str, text: str) -> None:
    """Menolak file yang tidak mengarah ke boundary validation atau belum siap."""
    if _parameter(text, "resourceGroupName") != RESOURCE_GROUP:
        raise ProvisionError("Resource group harus persis cortex-research-validation-rg.")
    if _parameter(text, "environmentTag") != "validation" or _parameter(text, "location") != LOCATION:
        raise ProvisionError("Environment dan lokasi parameter harus cocok dengan target validation.")
    if _parameter(text, "existingContainerAppsEnvironmentId") != CONTAINER_APPS_ENVIRONMENT_ID:
        raise ProvisionError("Container Apps Environment harus cocok dengan resource bersama yang telah diverifikasi.")
    if _parameter(text, "deployWorkloads") != ("false" if phase == "foundation" else "true"):
        raise ProvisionError("Sakelar workload tidak sesuai dengan fase deployment.")
    if phase != "workloads":
        return
    for key in ("coreImageDigest", "workerImageDigest"):
        digest = _parameter(text, key)
        if not digest or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest) or set(digest[7:]) == {"0"}:
            raise ProvisionError("Fase workloads memerlukan digest SHA-256 image aktual dari ACR.")
    if not re.search(r"^param corsAllowedOrigins\s*=\s*\[\s*'https://[^']+'", text, re.M):
        raise ProvisionError("Fase workloads memerlukan origin HTTPS validation yang sudah ditentukan.")


def _run_azure(arguments: list[str], timeout: int = 900) -> str:
    """Menjalankan Azure CLI dan menyembunyikan keluaran mentah saat gagal."""
    try:
        result = subprocess.run(["az", *arguments], cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProvisionError("Azure CLI tidak tersedia atau melewati batas waktu.") from exc
    if result.returncode:
        # Bundle tersensor mempertahankan alasan ARM tanpa mencetak parameter rahasia.
        folder = ROOT / "diagnostics"
        folder.mkdir(exist_ok=True)
        (folder / "validation-provision-error.log").write_text(
            redact(result.stderr or result.stdout or "Azure CLI tidak memberikan detail."),
            encoding="utf-8",
        )
        raise ProvisionError("Azure CLI gagal; baca diagnostics/validation-provision-error.log yang tersensor.")
    return result.stdout


def _compile(phase: str) -> None:
    """Mengompilasi template dan parameter di Azure CLI Docker tanpa bootstrap lokal."""
    folder = ROOT / "diagnostics"
    folder.mkdir(exist_ok=True)
    commands = (
        ["az", "bicep", "build", "--file", "infra/azure/main.bicep", "--outfile", "diagnostics/validation-main.json"],
        [
            "az", "bicep", "build-params", "--file",
            str(PARAMETER_FILES[phase].relative_to(ROOT)), "--outfile",
            str(COMPILED_PARAMETERS[phase].relative_to(ROOT)),
        ],
    )
    for stage, command in zip(("template", "parameter"), commands):
        docker_command = [
            "docker", "run", "--rm", "-v", f"{ROOT}:/workspace", "-w", "/workspace",
            "-e", "AZURE_CONFIG_DIR=/workspace/diagnostics/bicep-cli",
            "mcr.microsoft.com/azure-cli:latest", *command,
        ]
        try:
            result = subprocess.run(docker_command, cwd=ROOT, capture_output=True, text=True, timeout=180)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ProvisionError("Kompilasi Bicep melalui Docker tidak tersedia atau melewati batas waktu.") from exc
        if result.returncode:
            raise ProvisionError(f"Kompilasi Bicep {stage} gagal; keluaran mentah disembunyikan.")


def _deployment_command(phase: str, mode: str) -> list[str]:
    """Membentuk perintah what-if atau create pada scope subscription."""
    command = ["deployment", "sub", "what-if" if mode == "what-if" else "create"]
    command.extend(["--name", f"cortex-validation-{phase}", "--location", LOCATION])
    command.extend([
        "--template-file", str(COMPILED_TEMPLATE.relative_to(ROOT)),
        "--parameters", str(COMPILED_PARAMETERS[phase].relative_to(ROOT)),
    ])
    command.extend(["--result-format", "FullResourcePayloads", "--no-pretty-print"] if mode == "what-if" else [])
    command.extend(["--output", "json"])
    return command


def _save_what_if(phase: str, output: str) -> Path:
    """Menyimpan hasil what-if lokal agar perubahan dapat ditinjau sebelum apply."""
    folder = ROOT / "diagnostics"
    folder.mkdir(exist_ok=True)
    path = folder / f"validation-{phase}-what-if.json"
    try:
        parsed = json.loads(output)
    except ValueError as exc:
        decoder = json.JSONDecoder()
        parsed = None
        for index, character in enumerate(output):
            if character not in "[{":
                continue
            try:
                parsed, _ = decoder.raw_decode(output, index)
                break
            except ValueError:
                continue
        if parsed is None:
            (folder / f"validation-{phase}-what-if-output.log").write_text(redact(output), encoding="utf-8")
            raise ProvisionError("Hasil what-if tidak memuat JSON; keluaran tersensor disimpan di diagnostics.") from exc
    path.write_text(json.dumps(parsed, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def _write_deployment_config(outputs: dict[str, object]) -> Path:
    """Membentuk identitas lokal dari output Azure tanpa menebak nama ACR atau Key Vault."""
    acr_server = outputs.get("acrLoginServer", {}).get("value") if isinstance(outputs.get("acrLoginServer"), dict) else None
    vault_uri = outputs.get("keyVaultUri", {}).get("value") if isinstance(outputs.get("keyVaultUri"), dict) else None
    if not isinstance(acr_server, str) or not isinstance(vault_uri, str):
        raise ProvisionError("Output foundation belum memuat endpoint ACR dan Key Vault.")
    registry = acr_server.split(".", 1)[0]
    key_vault = vault_uri.removeprefix("https://").split(".", 1)[0]
    if not re.fullmatch(r"[a-z0-9]{5,50}", registry) or not re.fullmatch(r"[a-z0-9-]{3,24}", key_vault):
        raise ProvisionError("Nama resource dari output Azure tidak valid.")
    config = {
        "resource_group": RESOURCE_GROUP,
        "core_app": WORKLOAD_NAMES["core_app"],
        "worker_job": WORKLOAD_NAMES["worker_job"],
        "migrate_job": WORKLOAD_NAMES["migrate_job"],
        "registry": registry,
        "location": LOCATION,
        "database_schema": "cortex",
        "key_vault": key_vault,
    }
    path = ROOT / "infra/azure/validation.deployment.local.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return path


def _apply(phase: str) -> None:
    """Menerapkan fase hanya setelah pemanggil memberi flag apply secara eksplisit."""
    output = _run_azure(_deployment_command(phase, "apply"))
    if phase == "foundation":
        try:
            response = json.loads(output)
            outputs = response["properties"]["outputs"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ProvisionError("Deployment foundation berhasil tetapi output yang dibutuhkan tidak tersedia.") from exc
        config_path = _write_deployment_config(outputs)
        print(f"[validation-provision] config={config_path.relative_to(ROOT)}")


def main() -> int:
    """Memvalidasi fase dan menjalankan what-if kecuali apply diminta eksplisit."""
    parser = argparse.ArgumentParser(description="Validasi atau provision environment Azure validation")
    parser.add_argument("--environment", default="validation", choices=("validation",))
    parser.add_argument("--phase", choices=tuple(PARAMETER_FILES), required=True)
    parser.add_argument("--apply", action="store_true", help="Jalankan deployment setelah peninjauan what-if")
    arguments = parser.parse_args()
    try:
        text = _read_parameters(arguments.phase)
        _validate_parameters(arguments.phase, text)
        _compile(arguments.phase)
        if arguments.apply:
            _apply(arguments.phase)
            print(f"[validation-provision] environment=validation phase={arguments.phase} applied=true")
            return 0
        output = _run_azure(_deployment_command(arguments.phase, "what-if"))
        report = _save_what_if(arguments.phase, output)
        print(f"[validation-provision] environment=validation phase={arguments.phase} applied=false report={report.relative_to(ROOT)}")
        return 0
    except (ProvisionError, OSError) as exc:
        print(f"[validation-provision] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
