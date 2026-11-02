"""Inspeksi biner APK dan provenance terhadap pasangan backend release."""

from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path
from typing import Any

from android_release_config import AndroidReleaseError, IMAGE, ROOT
from release_manifest import ReleaseError, environment_release_dir, load_manifest, release_path
from release_state import has_immutable_pair, matches_environment
from android_source import validate_client_source


def run(arguments: list[str], *, environment: dict[str, str] | None = None) -> str:
    """Menjalankan tool Android dengan argv dan keluaran tertangkap tanpa mencetak rahasia."""
    try:
        result = subprocess.run(arguments, cwd=ROOT, env=environment, capture_output=True, text=True, check=False, timeout=1800)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AndroidReleaseError("Tool Android tidak tersedia atau melewati batas waktu.") from exc
    if result.returncode:
        raise AndroidReleaseError("Perintah Android gagal; keluaran mentah disembunyikan.")
    return result.stdout


def sha256_file(path: Path) -> str:
    """Menghitung SHA-256 berkas tanpa memuat seluruh APK ke memori."""
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def safe_release_id(release_id: str) -> str:
    """Menolak identifier release kosong atau yang tidak aman sebagai nama direktori."""
    if not isinstance(release_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", release_id):
        raise AndroidReleaseError("Build/verifikasi APK memerlukan ID release yang valid.")
    return release_id


def apk_path(environment: str) -> Path:
    """Menghasilkan path APK terbaru untuk environment production yang didukung."""
    if environment != "production":
        raise AndroidReleaseError("APK hanya mendukung environment production.")
    return ROOT / "apk-output" / f"cortex-research-client-{environment}-release.apk"


def metadata_path(apk: Path) -> Path:
    """Menghasilkan lokasi sidecar provenance yang tidak memuat rahasia."""
    return apk.with_suffix(".metadata.json")


def inspect_apk(apk: Path) -> dict[str, Any]:
    """Memverifikasi signature lalu membaca package, versi, SDK dan ABI dari biner APK."""
    resolved = apk.resolve()
    if not resolved.is_relative_to(ROOT.resolve()) or not resolved.is_file():
        raise AndroidReleaseError("APK harus berupa file di dalam proyek.")
    container_path = "/workspace/" + resolved.relative_to(ROOT.resolve()).as_posix()
    result = run([
        "docker", "run", "--rm", "-v", f"{ROOT}:/workspace:ro", IMAGE, "sh", "-c",
        '"$ANDROID_HOME/build-tools/34.0.0/apksigner" verify --print-certs "$1" && '
        '"$ANDROID_HOME/build-tools/34.0.0/aapt" dump badging "$1" && '
        '"$ANDROID_HOME/build-tools/34.0.0/aapt" dump xmltree "$1" AndroidManifest.xml', "sh", container_path,
    ])
    return parse_inspection(result)


def parse_inspection(output: str) -> dict[str, Any]:
    """Mengurai identitas APK dan menolak signature ganda, debug, atau metadata biner tidak lengkap."""
    certificates = re.findall(r"Signer #\d+ certificate SHA-256 digest: ([0-9a-fA-F:]+)", output)
    package = re.search(r"^package: (.+)$", output, re.M)
    sdk = re.search(r"^sdkVersion:'(\d+)'", output, re.M)
    abis = re.search(r"^native-code: (.+)$", output, re.M)
    if len(certificates) != 1 or package is None or sdk is None or abis is None or re.search(r"certificate DN:.*CN=Android Debug", output, re.I):
        raise AndroidReleaseError("Signature release, versi, SDK atau ABI APK tidak dapat diverifikasi.")
    fields = dict(re.findall(r"(\w+)='([^']*)'", package.group(1)))
    certificate = certificates[0].replace(":", "").lower()
    try:
        code = int(fields["versionCode"])
        name = fields["versionName"]
        application = fields["name"]
        architectures = re.findall(r"'([^']+)'", abis.group(1))
        if not 1 <= code <= 2100000000 or not name or not architectures or not re.fullmatch(r"[a-f0-9]{64}", certificate):
            raise ValueError
    except (KeyError, ValueError) as exc:
        raise AndroidReleaseError("Metadata versi atau sertifikat APK tidak valid.") from exc
    identity = {"application_id": application, "certificate_sha256": certificate, "version_code": code,
                "version_name": name, "minimum_sdk": int(sdk.group(1)), "abis": architectures}
    for block in re.findall(r"E: meta-data\b(.*?)(?=\n\s*E:|\Z)", output, re.S):
        if '="com.cortexresearch.client.CLIENT_COMMIT"' not in block:
            continue
        value = re.search(r'android:value\([^)]*\)="([^"]+)"', block)
        if value is None or not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", value.group(1)):
            raise AndroidReleaseError("Commit frontend pada manifest biner tidak valid.")
        identity["client_commit"] = value.group(1)
    return identity


def load_backend(config: dict[str, str], release_id: str) -> tuple[dict[str, Any], str]:
    """Memuat pasangan backend siap pakai dengan sumber bersih dan provenance commit yang sah."""
    safe_release_id(release_id)
    directory = environment_release_dir(config["environment"], root=ROOT)
    try:
        manifest = load_manifest(release_id, directory)
        valid = matches_environment(manifest, config) and has_immutable_pair(manifest)
    except (ReleaseError, TypeError, KeyError, AttributeError) as exc:
        raise AndroidReleaseError("Manifest backend release tidak valid.") from exc
    schema = manifest.get("schema", {})
    migration = manifest.get("migration", {})
    readiness = manifest.get("readiness", {})
    if (
        not valid or manifest.get("state") != "ready" or manifest.get("source_clean") is not True
        or not re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", str(manifest.get("commit", "")))
    ):
        raise AndroidReleaseError("APK memerlukan backend release ready dari commit bersih yang dapat ditelusuri.")
    if (
        not isinstance(migration, dict) or not migration.get("execution")
        or migration.get("status") != "Succeeded" or migration.get("job") != config["migrate_job"]
        or schema.get("applied_head") != schema.get("head") or not schema.get("head")
        or not isinstance(readiness, dict) or readiness.get("status") != "ready" or readiness.get("smoke") != "passed"
    ):
        raise AndroidReleaseError("Manifest backend belum membuktikan migration dan readiness release.")
    return manifest, sha256_file(release_path(release_id, directory))


def validate_identity(identity: dict[str, Any], config: dict[str, str], certificate: str) -> None:
    """Mencocokkan package dan sertifikat biner dengan konfigurasi yang dipercaya operator."""
    if identity["application_id"] != config["android_application_id"] or identity["certificate_sha256"] != certificate:
        raise AndroidReleaseError("Package atau sertifikat APK berbeda dari konfigurasi signing yang diharapkan.")


def release_metadata(apk: Path, config: dict[str, str], release_id: str, identity: dict[str, Any], anon_key: str, *, client_commit: str | None = None) -> dict[str, Any]:
    """Membangun provenance APK dari biner aktual dan hash manifest backend immutable."""
    backend, manifest_hash = load_backend(config, release_id)
    if client_commit is not None:
        if identity.get("client_commit") != client_commit:
            raise AndroidReleaseError("Commit frontend pada biner APK tidak cocok dengan sumber build.")
        validate_client_source(ROOT, client_commit, backend["commit"])
    return {
        "metadata_version": 2 if client_commit else 1, "environment": config["environment"], "release_id": release_id,
        **({"backend_commit": backend["commit"]} if client_commit else {}),
        "commit": client_commit or backend["commit"], "backend_manifest_sha256": manifest_hash,
        "backend_images": backend["images"], "schema_head": backend["schema"]["head"],
        "core_api_url": config["core_api_url"], "supabase_url": config["supabase_url"],
        "supabase_anon_key_sha256": hashlib.sha256(anon_key.encode()).hexdigest(),
        "apk_sha256": sha256_file(apk), **identity,
    }
