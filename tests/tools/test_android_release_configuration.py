"""Pengujian konfigurasi, provenance, signature dan preservasi artefak APK release."""

import base64
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import android_apk
import android_release
import android_release_config as configuration


CERTIFICATE = hashlib.sha256(b"release-certificate-fixture").hexdigest()
COMMIT = "a" * 40
RELEASE = "backend-001"


@pytest.fixture
def project(tmp_path, monkeypatch):
    """Menyiapkan file konfigurasi nyata dengan boundary signer/build yang terisolasi."""
    for module in (configuration, android_apk, android_release):
        monkeypatch.setattr(module, "ROOT", tmp_path)
    client = tmp_path / "client"
    client.mkdir()
    (client / "pubspec.yaml").write_text("version: 1.2.3+7\n")
    (client / "release.jks").write_bytes(b"keystore-fixture-never-used-by-real-signer")
    passwords = client / "passwords.local.json"
    passwords.write_text(json.dumps({"store_password": "fixture-store", "key_password": "fixture-key"}))
    passwords.chmod(0o600)
    (client / "signing.local.json").write_text(json.dumps({
        "keystore_path": "client/release.jks", "password_file": "client/passwords.local.json",
        "key_alias": "release", "certificate_sha256": CERTIFICATE,
    }))
    (client / "anon.local.txt").write_text("sb_publishable_fixture")
    config = {
        "resource_group": "cortex-production-rg", "core_app": "cortex-core", "worker_job": "cortex-worker",
        "migrate_job": "cortex-migrate", "registry": "cortexregistry", "database_schema": "cortex",
        "android_application_id": "io.example.production", "core_api_url": "https://api.example.invalid",
        "supabase_url": "https://project.example.invalid", "supabase_anon_key_file": "client/anon.local.txt",
    }
    monkeypatch.setattr(configuration, "load_deployment_environment", lambda *_a, **_k: dict(config))
    loaded = configuration._load_environment("production")
    directory = tmp_path / "release-output/production"
    directory.mkdir(parents=True)
    digest = {name: "sha256:" + hashlib.sha256(name.encode()).hexdigest() for name in ("core", "worker")}
    backend = {
        "release_id": RELEASE, "environment": "production", "registry": config["registry"],
        "registry_server": "registry.example", "state": "ready", "commit": COMMIT, "source_clean": True,
        "resources": {name: config[name] for name in ("resource_group", "core_app", "worker_job", "migrate_job", "registry")},
        "images": {"core": "registry.example/core-service@" + digest["core"], "worker": "registry.example/compute-worker@" + digest["worker"]},
        "digests": digest, "schema": {"name": "cortex", "head": "schema-head", "applied_head": "schema-head"},
        "migration": {"job": "cortex-migrate", "execution": "migration-001", "status": "Succeeded"},
        "readiness": {"status": "ready", "smoke": "passed"},
    }
    (directory / f"{RELEASE}.json").write_text(json.dumps(backend))
    identity = {"application_id": config["android_application_id"], "certificate_sha256": CERTIFICATE,
                "version_name": "1.2.3", "version_code": 7, "minimum_sdk": 23, "abis": ["arm64-v8a"]}
    monkeypatch.setattr(android_release, "inspect_apk", lambda _: dict(identity))
    monkeypatch.setattr(android_release, "source_identity", lambda _: {"source_clean": True, "commit": COMMIT})
    return tmp_path, loaded, identity


def test_environment_requires_android_runtime_fields(monkeypatch):
    """Menolak runtime yang belum memiliki package ID, API atau Supabase URL."""
    monkeypatch.setattr(configuration, "load_deployment_environment", lambda *_a, **_k: {})
    with pytest.raises(configuration.AndroidReleaseError, match="android_application_id"):
        configuration._load_environment("production")


def test_preflight_reports_missing_signing_safely(project):
    """Meminta konfigurasi signing tanpa membuat keystore baru atau menampilkan password."""
    root, _, _ = project
    (root / "client/signing.local.json").unlink()
    with pytest.raises(configuration.AndroidReleaseError, match="konfigurasi signing") as error:
        android_release.preflight("production")
    assert "fixture-store" not in str(error.value)


@pytest.mark.parametrize("field", ["keystore_path", "password_file"])
def test_signing_rejects_path_traversal(project, field):
    """Menolak seluruh path signing yang keluar dari root proyek."""
    root, config, _ = project
    path = root / "client/signing.local.json"
    signing = json.loads(path.read_text())
    signing[field] = "../outside"
    path.write_text(json.dumps(signing))
    with pytest.raises(configuration.AndroidReleaseError, match="Path"):
        configuration._load_signing(config)


@pytest.mark.parametrize("key", ["sb_secret_private", "invalid", "jwt-service-role"])
def test_anon_key_rejects_private_or_unknown_credentials(project, key):
    """Mencegah service-role/provider credential masuk ke input build APK."""
    root, config, _ = project
    if key == "jwt-service-role":
        payload = base64.urlsafe_b64encode(json.dumps({"role": "service_role"}).encode()).decode().rstrip("=")
        key = "header." + payload + ".signature"
    (root / "client/anon.local.txt").write_text(key)
    with pytest.raises(configuration.AndroidReleaseError, match="publishable"):
        configuration._load_anon_key(config)


@pytest.mark.parametrize("field", ["environment", "commit", "release_id", "version_code", "certificate_sha256", "apk_sha256", "backend_manifest_sha256"])
def test_verify_rejects_metadata_mismatch(project, field):
    """Mencocokkan identitas biner dan provenance independen terhadap setiap field sidecar."""
    _, config, identity = project
    apk = android_apk.apk_path("production")
    apk.parent.mkdir()
    apk.write_bytes(b"apk-integrity-fixture")
    metadata = android_apk.release_metadata(apk, config, RELEASE, identity, "sb_publishable_fixture")
    sidecar = android_apk.metadata_path(apk)
    sidecar.write_text(json.dumps(metadata))
    assert android_release.verify_release("production", RELEASE) == apk
    metadata[field] = "mismatch"
    sidecar.write_text(json.dumps(metadata))
    with pytest.raises(configuration.AndroidReleaseError, match="metadata tidak cocok"):
        android_release.verify_release("production", RELEASE)


def test_verify_rejects_wrong_actual_certificate(project):
    """Tidak mempercayai certificate sidecar bila signer biner berbeda dari signing config."""
    _, _, identity = project
    apk = android_apk.apk_path("production")
    apk.parent.mkdir()
    apk.write_bytes(b"apk-integrity-fixture")
    android_apk.metadata_path(apk).write_text("{}")
    identity["certificate_sha256"] = "b" * 64
    with pytest.raises(configuration.AndroidReleaseError, match="sertifikat"):
        android_release.verify_release("production", RELEASE)


def test_build_archives_provenance_and_passes_only_public_runtime_defines(project, monkeypatch):
    """Menguji coordinator build nyata dengan Docker/signer sebagai boundary terisolasi."""
    root, _, identity = project
    calls = []

    def run(command, **kwargs):
        """Merekam argv build dan menyimpan keluaran boundary APK tanpa menjalankan Flutter."""
        calls.append((command, kwargs))
        if command[:2] == ["docker", "run"]:
            output = next(value[:-5] for value in command if value.endswith(":/out"))
            (Path(output) / "app-release.apk").write_bytes(b"apk-build-boundary")
            identity["client_commit"] = kwargs["environment"]["ANDROID_CLIENT_COMMIT"]
        return ""

    monkeypatch.setattr(android_release, "run", run)
    apk = android_release.build_release("production", RELEASE)
    archive = root / f"apk-output/releases/{RELEASE}/cortex-research-client-production-1.2.3+7.apk"
    assert apk.read_bytes() == archive.read_bytes()
    metadata = json.loads(android_apk.metadata_path(apk).read_text())
    assert metadata["commit"] == COMMIT and metadata["release_id"] == RELEASE
    assert metadata["version_code"] == 7 and metadata["certificate_sha256"] == CERTIFICATE
    command, kwargs = calls[-1]
    assert "--release" in command[-1] and '--build-number="$ANDROID_BUILD_NUMBER"' in command[-1]
    forwarded = {command[index + 1] for index, item in enumerate(command[:-1]) if item == "-e"}
    assert not any("SERVICE_ROLE" in name or "GEMINI" in name for name in forwarded)
    assert kwargs["environment"]["ANDROID_BUILD_NUMBER"] == "7"
    assert "fixture-store" not in " ".join(command)
    with pytest.raises(configuration.AndroidReleaseError, match="sudah ada"):
        android_release.build_release("production", RELEASE)
    assert archive.read_bytes() == b"apk-build-boundary"


def test_dirty_or_different_source_cannot_build(project, monkeypatch):
    """Mencegah APK production mengaku berasal dari candidate backend bila sumber berbeda."""
    monkeypatch.setattr(android_release, "source_identity", lambda _: {"source_clean": False, "commit": COMMIT})
    monkeypatch.setattr(android_release, "run", lambda *_a, **_k: pytest.fail("Build forbidden"))
    with pytest.raises(configuration.AndroidReleaseError, match="checkout bersih"):
        android_release.build_release("production", RELEASE)


@pytest.mark.parametrize("number", [0, -1, 2100000001])
def test_build_number_is_bounded(project, number):
    """Menolak versionCode yang tidak bisa dipakai untuk APK Android production."""
    with pytest.raises(configuration.AndroidReleaseError, match="build number"):
        android_release.resolve_version("1.2.3", number)


def test_binary_inspection_parses_version_sdk_and_certificate():
    """Membaca metadata dari keluaran apksigner/aapt dan menolak debug serta signer tambahan."""
    output = f"Signer #1 certificate SHA-256 digest: {CERTIFICATE}\npackage: name='io.example.production' versionCode='7' versionName='1.2.3'\nsdkVersion:'23'\nnative-code: 'arm64-v8a' 'armeabi-v7a'\n"
    identity = android_apk.parse_inspection(output)
    assert identity["version_code"] == 7 and identity["minimum_sdk"] == 23
    assert identity["abis"] == ["arm64-v8a", "armeabi-v7a"]
    for suffix in ("Signer #2 certificate SHA-256 digest: " + CERTIFICATE, "Signer #1 certificate DN: CN=Android Debug"):
        with pytest.raises(configuration.AndroidReleaseError):
            android_apk.parse_inspection(output + suffix)


def test_binary_inspection_reads_client_commit_from_signed_manifest():
    """Identitas frontend berasal dari AndroidManifest biner, bukan sidecar yang dapat diganti."""
    output = (
        f"Signer #1 certificate SHA-256 digest: {CERTIFICATE}\n"
        "package: name='io.example.production' versionCode='7' versionName='1.2.3'\n"
        "sdkVersion:'23'\nnative-code: 'arm64-v8a'\n"
        "  E: meta-data (line=8)\n"
        '    A: android:name(0x01010003)="com.cortexresearch.client.CLIENT_COMMIT"\n'
        f'    A: android:value(0x01010024)="{COMMIT}"\n'
    )
    assert android_apk.parse_inspection(output)["client_commit"] == COMMIT
    with pytest.raises(configuration.AndroidReleaseError, match="manifest biner"):
        android_apk.parse_inspection(output.replace(COMMIT, "development"))


@pytest.mark.parametrize("field", ["commit", "client_commit", "backend_commit", "metadata_version"])
def test_verify_binds_frontend_sidecar_to_signed_binary(project, field):
    """Commit dan versi provenance yang diubah tidak melewati verifikasi biner."""
    _, config, identity = project
    identity["client_commit"] = COMMIT
    apk = android_apk.apk_path("production")
    apk.parent.mkdir()
    apk.write_bytes(b"apk-signed-metadata-boundary")
    sidecar = android_apk.metadata_path(apk)
    metadata = android_apk.release_metadata(apk, config, RELEASE, identity, "sb_publishable_fixture", client_commit=COMMIT)
    sidecar.write_text(json.dumps(metadata))
    assert android_release.verify_release("production", RELEASE) == apk
    metadata[field] = 1 if field == "metadata_version" else "b" * 40
    sidecar.write_text(json.dumps(metadata))
    with pytest.raises(configuration.AndroidReleaseError, match="metadata tidak cocok"):
        android_release.verify_release("production", RELEASE)


def test_build_tracks_different_frontend_and_backend_commits(project, monkeypatch):
    """Build frontend-only mempertahankan backend immutable dan merekam commit biner berbeda."""
    root, _, identity = project
    client_commit = "b" * 40
    monkeypatch.setattr(android_release, "source_identity", lambda _: {"source_clean": True, "commit": client_commit})
    monkeypatch.setattr("android_source.subprocess.run", lambda *_a, **_k:
                        SimpleNamespace(returncode=0, stdout=""))

    def run(command, **kwargs):
        """Menghasilkan keluaran APK hanya pada boundary Docker build yang diisolasi."""
        if command[:2] == ["docker", "run"]:
            target = next(value[:-5] for value in command if value.endswith(":/out"))
            (Path(target) / "app-release.apk").write_bytes(b"frontend-only-apk-boundary")
            identity["client_commit"] = kwargs["environment"]["ANDROID_CLIENT_COMMIT"]
        return ""

    monkeypatch.setattr(android_release, "run", run)
    apk = android_release.build_release("production", RELEASE)
    metadata = json.loads(android_apk.metadata_path(apk).read_text())
    assert metadata["metadata_version"] == 2
    assert metadata["client_commit"] == metadata["commit"] == client_commit
    assert metadata["backend_commit"] == COMMIT
    assert android_release.verify_release("production", RELEASE) == apk
