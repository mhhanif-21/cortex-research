"""Pemeriksaan perangkat dan pemasangan APK terverifikasi melalui ADB WSL."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from android_release_config import AndroidReleaseError, ROOT, _load_environment, _project_file, _read_json
from android_apk import metadata_path
from android_release import verify_release


def _adb(arguments: list[str]) -> str:
    """Menjalankan ADB dengan argv eksplisit dan menyembunyikan keluaran error mentah."""
    try:
        result = subprocess.run(["adb", *arguments], cwd=ROOT, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AndroidReleaseError("ADB WSL tidak tersedia atau melewati batas waktu.") from exc
    if result.returncode:
        raise AndroidReleaseError("ADB gagal; periksa koneksi, otorisasi USB atau kecocokan signature aplikasi lama.")
    return result.stdout


def devices() -> list[dict[str, str]]:
    """Membaca serial dan status perangkat tanpa memilih perangkat secara otomatis."""
    output = _adb(["devices", "-l"])
    if "List of devices attached" not in output:
        raise AndroidReleaseError("Daftar perangkat ADB tidak valid.")
    result = []
    for line in output.splitlines():
        if not line.strip() or line.startswith(("List of devices attached", "*")):
            continue
        parts = line.split()
        if len(parts) < 2:
            raise AndroidReleaseError("Status perangkat ADB tidak dapat dibaca.")
        result.append({"serial": parts[0], "state": parts[1]})
    return result


def _validate_serial(serial: str) -> None:
    """Menolak serial kosong atau tidak aman sebelum verifikasi APK yang memerlukan Docker."""
    if not serial or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]*", serial):
        raise AndroidReleaseError("ANDROID_SERIAL wajib diisi dengan serial perangkat yang valid.")


def _selected(serial: str) -> str:
    """Mewajibkan satu serial eksplisit yang terhubung dan telah diotorisasi pengguna."""
    _validate_serial(serial)
    matches = [device for device in devices() if device["serial"] == serial]
    if len(matches) != 1 or matches[0]["state"] != "device":
        raise AndroidReleaseError("Serial tidak terhubung, offline, ambigu, atau belum diotorisasi USB debugging.")
    return serial


def _installed(serial: str, application_id: str) -> tuple[int, str] | None:
    """Membaca versi aplikasi terpasang tanpa mengubah data atau konfigurasi perangkat."""
    output = _adb(["-s", serial, "shell", "dumpsys", "package", application_id])
    if not output.strip() or "Unable to find package" in output or "Unknown package" in output:
        return None
    code = re.search(r"\bversionCode=(\d+)", output)
    name = re.search(r"\bversionName=([^\r\n\s]+)", output)
    if code is None or name is None:
        raise AndroidReleaseError("Versi aplikasi terpasang tidak dapat diverifikasi.")
    return int(code.group(1)), name.group(1)


def device_info(environment: str, serial: str) -> dict[str, object]:
    """Membaca API, ABI dan versi aplikasi hanya dari serial yang diminta."""
    config = _load_environment(environment)
    selected = _selected(serial)
    sdk = _adb(["-s", selected, "shell", "getprop", "ro.build.version.sdk"]).strip()
    abi_text = _adb(["-s", selected, "shell", "getprop", "ro.product.cpu.abilist"]).strip()
    if not abi_text:
        abi_text = _adb(["-s", selected, "shell", "getprop", "ro.product.cpu.abi"]).strip()
    if not sdk.isdigit() or not abi_text:
        raise AndroidReleaseError("API atau ABI perangkat tidak dapat diverifikasi.")
    return {"serial": selected, "api_level": int(sdk), "abis": abi_text.split(","),
            "application_id": config["android_application_id"], "installed_version": _installed(selected, config["android_application_id"])}


def install(environment: str, release_id: str, serial: str, apk: Path | None = None) -> Path:
    """Memasang APK terverifikasi dengan install -r setelah pemeriksaan kompatibilitas dan versi."""
    _validate_serial(serial)
    verified = verify_release(environment, release_id, apk)
    metadata = _read_json(metadata_path(verified), "Metadata APK tidak dapat dibaca.")
    device = device_info(environment, serial)
    if device["api_level"] < metadata["minimum_sdk"] or not set(device["abis"]).intersection(metadata["abis"]):
        raise AndroidReleaseError("API atau ABI HP tidak cocok dengan APK release.")
    current = device["installed_version"]
    if current is not None and current[0] > metadata["version_code"]:
        raise AndroidReleaseError("VersionCode APK lebih rendah; downgrade otomatis tidak diizinkan.")
    result = _adb(["-s", serial, "install", "-r", str(verified)])
    if not re.search(r"^Success\s*$", result, re.M):
        raise AndroidReleaseError("ADB tidak melaporkan pemasangan sukses; data aplikasi tidak dihapus otomatis.")
    if _installed(serial, str(metadata["application_id"])) != (metadata["version_code"], metadata["version_name"]):
        raise AndroidReleaseError("Versi terpasang berbeda dari APK yang telah diverifikasi.")
    return verified


def open_app(environment: str, release_id: str, serial: str, apk: Path | None = None) -> None:
    """Membuka launcher aplikasi hanya setelah identitas versi terpasang sesuai APK terverifikasi."""
    _validate_serial(serial)
    verified = verify_release(environment, release_id, apk)
    metadata = _read_json(metadata_path(verified), "Metadata APK tidak dapat dibaca.")
    _selected(serial)
    application = str(metadata["application_id"])
    if _installed(serial, application) != (metadata["version_code"], metadata["version_name"]):
        raise AndroidReleaseError("Pasang APK release yang diminta sebelum membuka aplikasi.")
    output = _adb(["-s", serial, "shell", "cmd", "package", "resolve-activity", "--brief", "-c", "android.intent.category.LAUNCHER", application])
    components = [line.strip() for line in output.splitlines() if re.fullmatch(re.escape(application) + r"/[A-Za-z0-9_.]+", line.strip())]
    if len(components) != 1:
        raise AndroidReleaseError("Launcher aplikasi release tidak dapat ditentukan.")
    result = _adb(["-s", serial, "shell", "am", "start", "-W", "-n", components[0]])
    if not re.search(r"^Status:\s*ok\s*$", result, re.M):
        raise AndroidReleaseError("ADB belum mengonfirmasi aplikasi terbuka.")


def main() -> int:
    """Menyediakan daftar perangkat, inspeksi, install dan open melalui target Make."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("devices", "info", "install", "open"))
    parser.add_argument("--environment", default="production")
    parser.add_argument("--serial", default="")
    parser.add_argument("--release", default="")
    parser.add_argument("--apk", default="")
    args = parser.parse_args()
    try:
        apk = _project_file(args.apk, "APK") if args.apk else None
        if args.action == "devices":
            print(json.dumps(devices(), sort_keys=True))
        elif args.action == "info":
            print(json.dumps(device_info(args.environment, args.serial), sort_keys=True))
        elif args.action == "install":
            print(f"[adb] installed={install(args.environment, args.release, args.serial, apk).relative_to(ROOT)}")
        else:
            open_app(args.environment, args.release, args.serial, apk)
            print("[adb] status=opened")
    except (AndroidReleaseError, OSError, ValueError) as exc:
        print(str(exc) if isinstance(exc, AndroidReleaseError) else "Operasi perangkat tidak selesai.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
