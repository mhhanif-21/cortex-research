"""Orkestrasi Azure release, pemeriksaan kesiapan, dan rollback pasangan image."""

from __future__ import annotations

import fcntl
import json
import re
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator
from urllib.error import URLError
from urllib.request import Request, urlopen

from release_manifest import RELEASE_DIR, ReleaseError, load_manifest, new_manifest, save_manifest
from release_state import has_immutable_pair as _has_immutable_pair
from release_state import matches_environment as _matches_environment
from release_state import read_active_pair


SUSPENDED_STATES = {"suspended", "suspend", "maintenance"}


class MigrationExecutionError(ReleaseError):
    """Kegagalan migration yang menyimpan nama execution tepat dan status Azure."""

    def __init__(self, execution: str | None, status: str) -> None:
        self.execution = execution
        self.status = status
        super().__init__(f"Migration {status.lower()} pada execution {execution}.")


def azure_json(arguments: list[str], runner=subprocess.run) -> Any:
    """Menjalankan Azure CLI dan menyembunyikan keluaran yang mungkin memuat data sensitif."""
    try:
        result = runner(["az", *arguments, "-o", "json"], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ReleaseError("Azure CLI tidak tersedia atau melewati batas waktu.") from exc
    if result.returncode:
        raise ReleaseError("Azure menolak operasi release; periksa login dan izin operator.")
    try:
        return json.loads(result.stdout or "null")
    except ValueError as exc:
        raise ReleaseError("Azure CLI menghasilkan respons yang tidak valid.") from exc


def azure_text(arguments: list[str], runner=subprocess.run) -> str:
    """Membaca satu nilai Azure CLI tanpa meneruskan stderr ke terminal."""
    try:
        result = runner(["az", *arguments, "-o", "tsv"], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ReleaseError("Azure CLI tidak tersedia atau melewati batas waktu.") from exc
    if result.returncode or not result.stdout.strip():
        raise ReleaseError("Azure tidak mengembalikan metadata release yang diwajibkan.")
    return result.stdout.strip()


@contextmanager
def release_lock(environment: str, directory: Path | None = None) -> Iterator[None]:
    """Menolak release serentak pada workspace yang sama dengan advisory file lock."""
    directory = directory or RELEASE_DIR / environment
    directory.mkdir(parents=True, exist_ok=True)
    handle = (directory / f".{environment}.lock").open("a", encoding="utf-8")
    try:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ReleaseError("Release environment ini sedang berjalan.") from exc
        yield
    finally:
        handle.close()


def _resource_tags(config: dict[str, str], resource: str, runner=subprocess.run) -> dict[str, str]:
    """Membaca tag operasi dari resource sebelum perintah yang mengubah deployment."""
    if resource == "core":
        value = azure_json(["containerapp", "show", "-g", config["resource_group"], "-n", config["core_app"], "--query", "tags"], runner)
    else:
        value = azure_json(["containerapp", "job", "show", "-g", config["resource_group"], "-n", config["worker_job"], "--query", "tags"], runner)
    return value if isinstance(value, dict) else {}


def ensure_not_suspended(config: dict[str, str], runner=subprocess.run) -> None:
    """Menghentikan release saat tag salah satu workload menandai operasi suspended."""
    for resource in ("core", "worker"):
        tags = _resource_tags(config, resource, runner)
        state = str(tags.get("cortexOperationState", "")).strip().lower()
        if state in SUSPENDED_STATES:
            raise ReleaseError(f"Release ditolak karena {resource} berstatus suspended.")


def _job_trigger(config: dict[str, str], runner=subprocess.run) -> str:
    """Memastikan job migrasi tetap berjenis Manual sebelum execution dimulai."""
    value = azure_json(["containerapp", "job", "show", "-g", config["resource_group"], "-n", config["migrate_job"], "--query", "properties.configuration.triggerType"], runner)
    if isinstance(value, dict):
        value = value.get("properties", {}).get("configuration", {}).get("triggerType")
    return str(value or "")


def _set_job_image(config: dict[str, str], job: str, image: str, runner=subprocess.run) -> None:
    """Mengubah image job tanpa menyunting konfigurasi trigger atau secret job."""
    result = runner(["az", "containerapp", "job", "update", "-g", config["resource_group"], "-n", job, "--image", image, "-o", "none"], capture_output=True, text=True, timeout=180)
    if result.returncode:
        raise ReleaseError("Pembaruan image job gagal.")


def run_migration(config: dict[str, str], image: str, runner=subprocess.run, poller=time.sleep, attempts: int = 60) -> tuple[str, str]:
    """Menjalankan satu execution migration dan memeriksa hanya execution bernama itu."""
    if _job_trigger(config, runner) != "Manual":
        raise ReleaseError("Job migrasi harus tetap memakai trigger Manual.")
    _set_job_image(config, config["migrate_job"], image, runner)
    try:
        execution = azure_text(["containerapp", "job", "start", "-g", config["resource_group"], "-n", config["migrate_job"], "--query", "name"], runner)
    except ReleaseError as exc:
        raise MigrationExecutionError(None, "StartUnconfirmed") from exc
    for attempt in range(attempts):
        try:
            record = azure_json(["containerapp", "job", "execution", "show", "-g", config["resource_group"], "-n", config["migrate_job"], "--job-execution-name", execution, "--query", "{name:name,status:properties.status}"], runner)
        except ReleaseError as exc:
            raise MigrationExecutionError(execution, "StatusUnavailable") from exc
        name = record.get("name") if isinstance(record, dict) else None
        status = record.get("status") if isinstance(record, dict) else None
        if name != execution:
            raise MigrationExecutionError(execution, "ExecutionMismatch")
        if status == "Succeeded":
            return execution, status
        if status in {"Failed", "Canceled", "Degraded"}:
            raise MigrationExecutionError(execution, str(status))
        if attempt + 1 < attempts:
            poller(10)
    raise MigrationExecutionError(execution, "TimedOut")


def image_digest(config: dict[str, str], repository: str, tag: str, runner=subprocess.run) -> str:
    """Mengambil digest immutable image dari metadata ACR setelah push."""
    digest = azure_text(["acr", "manifest", "show-metadata", "--registry", config["registry"], "--name", f"{repository}:{tag}", "--query", "digest"], runner)
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        raise ReleaseError("ACR tidak mengembalikan digest SHA-256.")
    return digest


def _read_active_pair(config: dict[str, str], runner=subprocess.run) -> dict[str, str]:
    """Membaca pasangan image aktif melalui adapter Azure yang diinjeksi."""
    return read_active_pair(config, runner, azure_json)


def check_readiness(config: dict[str, str], manifest: dict[str, Any] | None = None, timeout: int = 180) -> dict[str, Any]:
    """Memeriksa endpoint /ready dan memastikan seluruh dependency melaporkan ready."""
    base = config.get("core_api_url", "").strip().rstrip("/")
    if not base:
        fqdn = azure_text(["containerapp", "show", "-g", config["resource_group"], "-n", config["core_app"], "--query", "properties.configuration.ingress.fqdn"])
        base = f"https://{fqdn}"
    if not base.startswith(("https://", "http://")):
        raise ReleaseError("URL readiness Core tidak valid.")
    deadline = time.monotonic() + timeout
    last_status = "unavailable"
    while time.monotonic() < deadline:
        try:
            request = Request(base + "/ready", headers={"Accept": "application/json"})
            with urlopen(request, timeout=10) as response:
                payload = json.loads(response.read().decode("utf-8"))
                checks = payload.get("checks") if isinstance(payload, dict) else None
                readiness_ok = (
                    response.status == 200
                    and isinstance(payload, dict)
                    and payload.get("status") == "ready"
                    and isinstance(checks, dict)
                    and {"database", "schema", "queue"}.issubset(checks)
                    and all(value == "ready" for value in checks.values())
                )
                smoke_request = Request(base + "/health", headers={"Accept": "application/json"})
                with urlopen(smoke_request, timeout=10) as smoke_response:
                    smoke_payload = json.loads(smoke_response.read().decode("utf-8"))
                smoke_ok = (
                    smoke_response.status == 200
                    and isinstance(smoke_payload, dict)
                    and smoke_payload.get("status") == "ok"
                )
                if readiness_ok and smoke_ok:
                    result = {"status": "ready", "checks": checks, "smoke": "passed"}
                    if manifest is not None:
                        manifest["readiness"] = result
                        manifest["schema"]["applied_head"] = manifest["schema"]["head"]
                        save_manifest(manifest)
                    return result
            last_status = "not_ready"
        except (OSError, URLError, ValueError, TimeoutError):
            last_status = "unavailable"
        time.sleep(5)
    raise ReleaseError(f"Readiness Core gagal: {last_status}.")


def release_pair(config: dict[str, str], manifest: dict[str, Any], runner=subprocess.run) -> dict[str, Any]:
    """Menerapkan API lalu worker setelah migration tunggal berhasil, mencatat status parsial."""
    ensure_not_suspended(config, runner)
    manifest["rollout"] = {"previous": _read_active_pair(config, runner), "observed": None}
    save_manifest(manifest)
    core_image = manifest["images"]["core"]
    worker_image = manifest["images"]["worker"]
    try:
        execution, status = run_migration(config, core_image, runner)
    except MigrationExecutionError as exc:
        manifest["migration"].update({"execution": exc.execution, "status": exc.status})
        manifest["state"] = "migration_failed"
        save_manifest(manifest)
        raise
    manifest["migration"].update({"execution": execution, "status": status})
    manifest["state"] = "migration_succeeded"
    save_manifest(manifest)
    try:
        ensure_not_suspended(config, runner)
        core_result = runner(["az", "containerapp", "update", "-g", config["resource_group"], "-n", config["core_app"], "--image", core_image, "-o", "none"], capture_output=True, text=True, timeout=180)
        if core_result.returncode:
            raise ReleaseError("Pembaruan API gagal setelah migration.")
        observed = _read_active_pair(config, runner)
        manifest["rollout"]["observed"] = observed
        if observed["core_image"] != core_image or observed["worker_image"] != manifest["rollout"]["previous"]["worker_image"]:
            raise ReleaseError("Image Core/worker setelah update tidak cocok dengan perubahan API yang diharapkan.")
        manifest["revisions"]["core"] = observed["core_revision"]
        manifest["state"] = "core_updated"
        save_manifest(manifest)
        ensure_not_suspended(config, runner)
        worker_result = runner(["az", "containerapp", "job", "update", "-g", config["resource_group"], "-n", config["worker_job"], "--image", worker_image, "-o", "none"], capture_output=True, text=True, timeout=180)
        if worker_result.returncode:
            raise ReleaseError("Pembaruan worker gagal setelah API diperbarui; manifest menandai rollout parsial.")
        observed = _read_active_pair(config, runner)
        manifest["rollout"]["observed"] = observed
        if observed["core_image"] != core_image or observed["worker_image"] != worker_image:
            raise ReleaseError("Pasangan image setelah rollout tidak cocok dengan manifest release.")
        manifest["state"] = "pair_updated"
        save_manifest(manifest)
        try:
            check_readiness(config, manifest)
        except ReleaseError:
            manifest["readiness"] = {"status": "failed", "smoke": "failed"}
            save_manifest(manifest)
            raise
        manifest["state"] = "ready"
        save_manifest(manifest)
        return manifest
    except ReleaseError:
        if manifest["migration"].get("status") == "Succeeded" and manifest["state"] in {
            "migration_succeeded", "core_updated", "pair_updated", "partial_rollout"
        }:
            try:
                manifest["rollout"]["observed"] = _read_active_pair(config, runner)
            except ReleaseError:
                manifest["rollout"]["observed"] = None
            manifest["state"] = "partial_rollout"
            save_manifest(manifest)
        raise


def rollback_pair(config: dict[str, str], release_id: str, directory: Path | None = None, runner=subprocess.run) -> dict[str, Any]:
    """Mendelegasikan rollback ke modul kompatibilitas schema yang terpisah."""
    from release_rollback import rollback_pair as execute_rollback

    return execute_rollback(config, release_id, directory, runner)
