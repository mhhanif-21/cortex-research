"""Build dan verifikasi signed APK production dengan provenance backend release."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

from android_release_config import AndroidReleaseError, IMAGE, ROOT, _load_anon_key, _load_environment, _load_signing, _read_json
from android_apk import apk_path, inspect_apk, load_backend, metadata_path, release_metadata, run, safe_release_id, validate_identity
from release_manifest import ReleaseError, source_identity
from android_source import validate_client_source


def resolve_version(build_name: str | None, build_number: int | None) -> tuple[str, int]:
    """Memilih versi eksplisit atau pubspec dan memvalidasi rentang versionCode Android."""
    source = (ROOT / "client/pubspec.yaml").read_text(encoding="utf-8")
    match = re.search(r"^version:\s*([^#\s]+)", source, re.M)
    if match is None:
        raise AndroidReleaseError("Versi client/pubspec.yaml tidak tersedia.")
    parts = match.group(1).split("+", 1)
    name = build_name or parts[0]
    try:
        number = build_number if build_number is not None else int(parts[1] if len(parts) == 2 else "1")
        if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[.-][A-Za-z0-9]+)*", name) or isinstance(number, bool) or not 1 <= number <= 2100000000:
            raise ValueError
    except (ValueError, TypeError) as exc:
        raise AndroidReleaseError("Build name atau build number Android tidak valid.") from exc
    return name, number


def preflight(environment: str) -> Path:
    """Memeriksa runtime, signing dan kunci publik tanpa membangun APK atau membuat keystore."""
    config = _load_environment(environment)
    _load_signing(config)
    _load_anon_key(config)
    resolve_version(None, None)
    return apk_path(environment)


def build_release(environment: str, release_id: str, build_name: str | None = None, build_number: int | None = None) -> Path:
    """Membangun APK signed di staging lalu menyimpan artefak berversi dan alias terbaru."""
    safe_release_id(release_id)
    config = _load_environment(environment)
    keystore, signing_environment, certificate = _load_signing(config)
    anon_key = _load_anon_key(config)
    backend, _ = load_backend(config, release_id)
    try:
        identity = source_identity(ROOT)
    except ReleaseError as exc:
        raise AndroidReleaseError("Identitas sumber APK tidak dapat dibaca.") from exc
    if not identity["source_clean"]:
        raise AndroidReleaseError("APK harus dibangun dari checkout bersih yang dapat ditelusuri.")
    validate_client_source(ROOT, identity["commit"], backend["commit"])
    version, number = resolve_version(build_name, build_number)
    latest = apk_path(environment)
    archive = latest.parent / "releases" / release_id / f"cortex-research-client-{environment}-{version}+{number}.apk"
    if archive.exists() or metadata_path(archive).exists():
        raise AndroidReleaseError("Artefak versi ini sudah ada; gunakan build number baru tanpa menimpa APK lama.")
    latest.parent.mkdir(parents=True, exist_ok=True)
    # Hanya environment allowlist ini yang diteruskan ke proses build di dalam container.
    build_environment = os.environ.copy()
    build_environment.update(signing_environment)
    build_environment.update({
        "ANDROID_CLIENT_COMMIT": identity["commit"],
        "ANDROID_APPLICATION_ID": config["android_application_id"],
        "ANDROID_KEYSTORE_PATH": "/run/secrets/release.keystore",
        "CORE_API_BASE_URL": config["core_api_url"], "SUPABASE_URL": config["supabase_url"],
        "SUPABASE_ANON_KEY": anon_key, "ANDROID_BUILD_NAME": version, "ANDROID_BUILD_NUMBER": str(number),
    })
    print("[apk] phase=build-image", flush=True)
    run(["docker", "build", "-f", "client/Dockerfile.android", "-t", IMAGE, "client"])
    command = (
        'flutter build apk --release --build-name="$ANDROID_BUILD_NAME" --build-number="$ANDROID_BUILD_NUMBER" '
        '--dart-define=CORE_API_BASE_URL="$CORE_API_BASE_URL" '
        '--dart-define=SUPABASE_URL="$SUPABASE_URL" --dart-define=SUPABASE_ANON_KEY="$SUPABASE_ANON_KEY" '
        '--dart-define=ANDROID_APPLICATION_ID="$ANDROID_APPLICATION_ID" '
        '--dart-define=CLIENT_RUNTIME_MODE=production --dart-define=CLIENT_REPOSITORY_BINDING=core-http '
        '&& cp build/app/outputs/flutter-apk/app-release.apk /out/app-release.apk'
    )
    with tempfile.TemporaryDirectory(prefix=".build-", dir=latest.parent) as temporary:
        staging = Path(temporary)
        arguments = ["docker", "run", "--rm", "-v", f"{staging}:/out", "-v", f"{keystore}:/run/secrets/release.keystore:ro", "-v", "cortex-research-android-gradle:/root/.gradle"]
        for key in (*signing_environment, "ANDROID_CLIENT_COMMIT", "ANDROID_APPLICATION_ID", "ANDROID_KEYSTORE_PATH", "CORE_API_BASE_URL", "SUPABASE_URL", "SUPABASE_ANON_KEY", "ANDROID_BUILD_NAME", "ANDROID_BUILD_NUMBER"):
            arguments.extend(["-e", key])
        print("[apk] phase=build-binary", flush=True)
        run([*arguments, IMAGE, "sh", "-c", command], environment=build_environment)
        staged_apk = staging / "app-release.apk"
        actual = inspect_apk(staged_apk)
        validate_identity(actual, config, certificate)
        if (actual["version_name"], actual["version_code"]) != (version, number):
            raise AndroidReleaseError("Versi biner APK berbeda dari input build.")
        metadata = release_metadata(staged_apk, config, release_id, actual, anon_key, client_commit=identity["commit"])
        archive.parent.mkdir(parents=True, exist_ok=True)
        # Mode eksklusif melindungi APK historis dari build ulang dengan versi yang sama.
        with archive.open("xb") as destination, staged_apk.open("rb") as source:
            shutil.copyfileobj(source, destination)
        metadata_path(archive).write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        shutil.copyfile(archive, latest.with_suffix(".apk.tmp"))
        latest.with_suffix(".apk.tmp").replace(latest)
        metadata_path(latest).write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return latest


def verify_release(environment: str, release_id: str, apk: Path | None = None) -> Path:
    """Mencocokkan biner dan sidecar dengan signing terpercaya serta manifest backend yang sama."""
    config = _load_environment(environment)
    _, _, certificate = _load_signing(config)
    selected = apk or apk_path(environment)
    if not selected.is_file() or not metadata_path(selected).is_file():
        raise AndroidReleaseError("APK atau metadata release belum tersedia.")
    actual = inspect_apk(selected)
    validate_identity(actual, config, certificate)
    stored = _read_json(metadata_path(selected), "Metadata release tidak dapat dibaca.")
    version = stored.get("metadata_version")
    if version not in (1, 2) or (version == 1 and "client_commit" in actual):
        raise AndroidReleaseError("Versi metadata tidak cocok dengan identitas biner APK.")
    client_commit = actual.get("client_commit") if version == 2 else None
    if version == 2 and client_commit is None:
        raise AndroidReleaseError("Commit frontend pada biner APK tidak tersedia.")
    expected = release_metadata(selected, config, release_id, actual, _load_anon_key(config), client_commit=client_commit)
    if stored != expected:
        raise AndroidReleaseError("Provenance, hash, versi atau environment metadata tidak cocok.")
    return selected


def main() -> int:
    """Menjalankan preflight, build dan verifikasi APK melalui argumen CLI yang eksplisit."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preflight", "build", "verify"))
    parser.add_argument("--environment", required=True)
    parser.add_argument("--release", default="")
    parser.add_argument("--build-name")
    parser.add_argument("--build-number", type=int)
    args = parser.parse_args()
    try:
        if args.action == "preflight":
            result = preflight(args.environment)
        elif args.action == "build":
            result = build_release(args.environment, args.release, args.build_name, args.build_number)
        else:
            result = verify_release(args.environment, args.release)
        print(f"[apk] action={args.action} path={result.relative_to(ROOT)} status=ready")
    except (AndroidReleaseError, OSError, ValueError) as exc:
        print(str(exc) if isinstance(exc, AndroidReleaseError) else "Operasi APK gagal; periksa konfigurasi lokal.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
