"""Antarmuka operator untuk release, readiness, pemeriksaan, dan rollback Azure."""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import datetime, timezone

from deployment_environment import DeploymentConfigurationError, ROOT, load_deployment_environment
from release_manifest import ReleaseError, environment_release_dir, load_manifest, new_manifest, release_path, save_manifest
from release_orchestration import (
    _set_job_image,
    _has_immutable_pair,
    _matches_environment,
    azure_json,
    azure_text,
    check_readiness,
    ensure_not_suspended,
    image_digest,
    release_lock,
    release_pair,
    rollback_pair,
    run_migration,
)


REPOSITORIES = {"core": ("core-service", "core-service/Dockerfile"), "worker": ("compute-worker", "compute-worker/Dockerfile")}


def _config(environment: str) -> dict[str, str]:
    """Memuat konfigurasi environment bersama dan menambah namanya untuk manifest."""
    config = load_deployment_environment(environment)
    config["environment"] = environment
    return config


def _run(command: list[str], timeout: int = 600) -> str:
    """Menjalankan tool operator tanpa menampilkan keluaran mentah yang mungkin sensitif."""
    try:
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ReleaseError("Perintah release tidak tersedia atau melewati batas waktu.") from exc
    if result.returncode:
        raise ReleaseError("Perintah release gagal; keluaran mentah disembunyikan demi keamanan.")
    return result.stdout.strip()


def _login_registry(config: dict[str, str]) -> str:
    """Mengautentikasi Docker melalui Azure CLI dan membaca login server ACR."""
    _run(["az", "acr", "login", "--name", config["registry"]], 180)
    return azure_text(["acr", "show", "--name", config["registry"], "--query", "loginServer"])


def _build_push(config: dict[str, str], release_id: str, registry_server: str) -> dict[str, str]:
    """Membangun dan mendorong dua image ber-tag release lalu mengunci referensi digest."""
    commit = _run(["git", "rev-parse", "--short", "HEAD"], 30)
    references: dict[str, str] = {}
    digests: dict[str, str] = {}
    for service, (repository, dockerfile) in REPOSITORIES.items():
        tag = f"{registry_server}/{repository}:{release_id}"
        _run(["docker", "build", "--rm", "--build-arg", f"VCS_REF={commit}", "--target", "runtime", "-t", tag, "-f", dockerfile, "."])
        _run(["docker", "push", tag])
        digest = image_digest(config, repository, release_id)
        references[service] = f"{registry_server}/{repository}@{digest}"
        digests[service] = digest
    return {"registry_server": registry_server, "images": references, "digests": digests}


def release(config: dict[str, str], release_id: str) -> int:
    """Membangun, menyimpan, dan menerapkan pasangan release melalui satu pelaksana migrasi."""
    directory = environment_release_dir(config["environment"])
    with release_lock(config["environment"], directory):
        ensure_not_suspended(config)
        if release_path(release_id, directory).exists():
            raise ReleaseError("ID release sudah pernah digunakan; gunakan ID baru untuk mencegah migration berulang.")
        manifest = new_manifest(release_id, config)
        save_manifest(manifest)
        server = _login_registry(config)
        manifest.update(_build_push(config, release_id, server))
        save_manifest(manifest)
        try:
            release_pair(config, manifest)
        except ReleaseError:
            raise
        print(f"[release] environment={config['environment']} release={release_id} state={manifest['state']}")
        return 0


def release_check(config: dict[str, str], release_id: str) -> int:
    """Mencocokkan manifest dengan API, worker, execution migration, dan readiness aktif."""
    manifest = load_manifest(release_id, environment_release_dir(config["environment"]))
    if manifest.get("state") != "ready" or not _matches_environment(manifest, config) or not _has_immutable_pair(manifest):
        raise ReleaseError("Manifest tidak lengkap atau tidak sesuai environment.")
    core = azure_json(["containerapp", "show", "-g", config["resource_group"], "-n", config["core_app"], "--query", "{revision:properties.latestRevisionName,images:properties.template.containers[].image}"])
    worker = azure_json(["containerapp", "job", "show", "-g", config["resource_group"], "-n", config["worker_job"], "--query", "properties.template.containers[].image"])
    actual_core = core.get("images", []) if isinstance(core, dict) else []
    if not isinstance(actual_core, list) or not isinstance(worker, list):
        raise ReleaseError("Azure tidak mengembalikan daftar image workload yang valid.")
    if manifest["images"]["core"] not in actual_core or manifest["images"]["worker"] not in worker:
        raise ReleaseError("Pasangan image Azure tidak sesuai dengan manifest release yang diminta.")
    revision = core.get("revision") if isinstance(core, dict) else None
    if revision != manifest["revisions"].get("core"):
        raise ReleaseError("Azure API revision does not match the release manifest.")
    execution = manifest["migration"].get("execution")
    record = azure_json(["containerapp", "job", "execution", "show", "-g", config["resource_group"], "-n", config["migrate_job"], "--job-execution-name", execution, "--query", "{name:name,status:properties.status}"])
    if not isinstance(record, dict) or record.get("name") != execution or record.get("status") != "Succeeded":
        raise ReleaseError("Execution migration release tidak berhasil atau tidak cocok.")
    readiness = check_readiness(config)
    print(f"[release-check] environment={config['environment']} release={release_id} revision={revision} migration=Succeeded readiness={readiness['status']}")
    return 0


def legacy_command(command: str, config: dict[str, str], release_id: str | None = None) -> int:
    """Mempertahankan command operator lama dengan pemeriksaan suspended sebelum mutation."""
    if release_id:
        release_path(release_id, environment_release_dir(config["environment"]))
    elif command in {"core", "worker", "migrate", "all"}:
        if _run(["git", "status", "--porcelain", "--untracked-files=all"], 30):
            raise ReleaseError("Working tree berubah; gunakan --release ID eksplisit untuk menandai sumber dirty.")
    tag = release_id or f"commit-{_run(['git', 'rev-parse', '--short', 'HEAD'], 30)}"
    server = ""
    if command in {"core", "worker", "migrate", "all"}:
        ensure_not_suspended(config)
        server = _login_registry(config)
    images = {}
    if command in {"core", "migrate", "all"}:
        image = f"{server}/core-service:{tag}"
        _run(["docker", "build", "--rm", "--build-arg", f"VCS_REF={tag.removeprefix('commit-')}", "--target", "runtime", "-t", image, "-f", "core-service/Dockerfile", "."])
        _run(["docker", "push", image])
        images["core"] = image
    if command in {"worker", "all"}:
        image = f"{server}/compute-worker:{tag}"
        _run(["docker", "build", "--rm", "--build-arg", f"VCS_REF={tag.removeprefix('commit-')}", "--target", "runtime", "-t", image, "-f", "compute-worker/Dockerfile", "."])
        _run(["docker", "push", image])
        images["worker"] = image
    if command in {"core", "migrate", "all"}:
        run_migration(config, images["core"])
    if command in {"core", "all"}:
        ensure_not_suspended(config)
        _run(["az", "containerapp", "update", "-g", config["resource_group"], "-n", config["core_app"], "--image", images["core"], "-o", "none"])
    if command in {"worker", "all"}:
        ensure_not_suspended(config)
        _set_job_image(config, config["worker_job"], images["worker"])
    if command == "smoke":
        check_readiness(config)
    elif command == "status":
        print(f"[deploy] core={azure_text(['containerapp', 'show', '-g', config['resource_group'], '-n', config['core_app'], '--query', 'properties.template.containers[0].image'])}")
        print(f"[deploy] worker={azure_text(['containerapp', 'job', 'show', '-g', config['resource_group'], '-n', config['worker_job'], '--query', 'properties.template.containers[0].image'])}")
    elif command == "rollback":
        raise ReleaseError("Gunakan rollback --environment ENV --release ID untuk mengembalikan pasangan image.")
    return 0


def main() -> int:
    """Memvalidasi argumen dan menjalankan command deployment sesuai environment eksplisit."""
    parser = argparse.ArgumentParser(description="Orkestrasi release Azure Container Apps Cortex")
    parser.add_argument("command", choices=("release", "release-check", "readiness-check", "rollback", "core", "worker", "migrate", "all", "smoke", "status"))
    parser.add_argument("--environment", default="production")
    parser.add_argument("--release", dest="release_id")
    arguments = parser.parse_args()
    try:
        config = _config(arguments.environment)
        if arguments.command == "release":
            release_id = arguments.release_id or datetime.now(timezone.utc).strftime("release-%Y%m%dT%H%M%SZ")
            return release(config, release_id)
        if arguments.command == "release-check":
            if not arguments.release_id:
                raise ReleaseError("release-check memerlukan --release ID.")
            return release_check(config, arguments.release_id)
        if arguments.command == "readiness-check":
            result = check_readiness(config)
            print(f"[readiness] environment={arguments.environment} status={result['status']} smoke={result['smoke']}")
            return 0
        if arguments.command == "rollback":
            if not arguments.release_id:
                raise ReleaseError("rollback memerlukan --release ID.")
            with release_lock(arguments.environment):
                ensure_not_suspended(config)
                rollback_pair(config, arguments.release_id)
            print(f"[rollback] environment={arguments.environment} release={arguments.release_id} status=ready")
            return 0
        return legacy_command(arguments.command, config, arguments.release_id)
    except (DeploymentConfigurationError, ReleaseError, OSError, ValueError) as exc:
        print(f"[deploy] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
