"""Pengamanan serial, kompatibilitas dan pemasangan APK melalui boundary ADB."""

import json
from types import SimpleNamespace

import pytest

import android_device
import android_release_config


@pytest.fixture
def boundary(tmp_path, monkeypatch):
    """Menyediakan APK/metadata dan state perangkat tanpa menjalankan perintah pada HP nyata."""
    monkeypatch.setattr(android_device, "ROOT", tmp_path)
    monkeypatch.setattr(android_release_config, "ROOT", tmp_path)
    apk = tmp_path / "release with spaces.apk"
    apk.write_bytes(b"verified-apk-boundary")
    apk.with_suffix(".metadata.json").write_text(json.dumps({
        "application_id": "io.example.production", "version_code": 7, "version_name": "1.2.3",
        "minimum_sdk": 23, "abis": ["arm64-v8a"],
    }))
    monkeypatch.setattr(android_device, "verify_release", lambda *_a: apk)
    monkeypatch.setattr(android_device, "_load_environment", lambda _: {"android_application_id": "io.example.production"})
    state = {"devices": "List of devices attached\nSERIAL_1 device product:phone\nSERIAL_2 device product:phone\n",
             "sdk": "34", "abi": "arm64-v8a,armeabi-v7a", "version": 6, "install": "Success\n"}
    calls = []

    def adb(command):
        """Merekam argv dan memperbarui versi hanya pada boundary install yang sukses."""
        calls.append(command)
        if command[:2] == ["devices", "-l"]:
            return state["devices"]
        if "getprop" in command:
            return state["sdk"] if command[-1] == "ro.build.version.sdk" else state["abi"]
        if "dumpsys" in command:
            return f"versionCode={state['version']} minSdk=23\nversionName=1.2.3\n"
        if "install" in command:
            if state["install"] == "Success\n":
                state["version"] = 7
            return state["install"]
        if "resolve-activity" in command:
            return "io.example.production/com.example.MainActivity\n"
        if "start" in command:
            return "Status: ok\n"
        raise AssertionError(command)

    monkeypatch.setattr(android_device, "_adb", adb)
    return apk, state, calls


def test_install_uses_explicit_serial_preserves_data_and_keeps_path_as_one_argument(boundary):
    """Memasang satu APK terverifikasi pada serial pilihan tanpa uninstall/clear-data/downgrade flag."""
    apk, _, calls = boundary
    assert android_device.install("production", "backend-001", "SERIAL_1") == apk
    install = next(command for command in calls if "install" in command)
    assert install == ["-s", "SERIAL_1", "install", "-r", str(apk)]
    assert not any("uninstall" in command or "clear" in command or "-d" in command for command in calls)
    android_device.open_app("production", "backend-001", "SERIAL_1")
    assert any("start" in command for command in calls)


@pytest.mark.parametrize("serial", ["", "SERIAL 1", "$(command)", "-serial"])
def test_serial_is_required_even_when_multiple_devices_exist(boundary, serial):
    """Menolak pemilihan otomatis dan serial yang tidak aman sebelum operasi perangkat."""
    _, _, calls = boundary
    with pytest.raises(android_device.AndroidReleaseError, match="ANDROID_SERIAL"):
        android_device.install("production", "backend-001", serial)
    assert not calls


@pytest.mark.parametrize("state", ["unauthorized", "offline", "recovery"])
def test_unavailable_or_unauthorized_device_cannot_install(boundary, state):
    """Menghentikan pemasangan bila serial belum berstatus device yang terotorisasi."""
    _, device, calls = boundary
    device["devices"] = "List of devices attached\nSERIAL_1 " + state + "\n"
    with pytest.raises(android_device.AndroidReleaseError, match="diotorisasi"):
        android_device.install("production", "backend-001", "SERIAL_1")
    assert not any("install" in command for command in calls)


@pytest.mark.parametrize("kind", ["sdk", "abi", "downgrade"])
def test_incompatible_device_or_downgrade_stops_before_install(boundary, kind):
    """Menolak ABI/API tidak cocok dan versionCode lebih rendah tanpa mencoba bypass."""
    _, state, calls = boundary
    state.update({"sdk": "22"} if kind == "sdk" else {"abi": "x86_64"} if kind == "abi" else {"version": 8})
    with pytest.raises(android_device.AndroidReleaseError):
        android_device.install("production", "backend-001", "SERIAL_1")
    assert not any("install" in command for command in calls)


def test_failed_apk_verification_prevents_any_adb_operation(boundary, monkeypatch):
    """Tidak menghubungi perangkat bila signature/provenance APK belum sah."""
    _, _, calls = boundary

    def fail(*_args):
        """Mengembalikan kegagalan verifier pada boundary sebelum ADB."""
        raise android_device.AndroidReleaseError("APK verification failed")

    monkeypatch.setattr(android_device, "verify_release", fail)
    with pytest.raises(android_device.AndroidReleaseError, match="verification"):
        android_device.install("production", "backend-001", "SERIAL_1")
    assert not calls


def test_install_failure_never_attempts_uninstall_or_clear(boundary):
    """Menjaga data aplikasi ketika ADB menolak APK atau certificate tidak cocok."""
    _, state, calls = boundary
    state["install"] = "Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE]\n"
    with pytest.raises(android_device.AndroidReleaseError, match="sukses"):
        android_device.install("production", "backend-001", "SERIAL_1")
    assert not any("uninstall" in command or "clear" in command for command in calls)


def test_apk_path_cannot_escape_project(boundary, monkeypatch):
    """Menolak APK di luar workspace sebelum membaca file atau menjalankan ADB."""
    monkeypatch.setattr("sys.argv", ["android_device.py", "install", "--apk", "../outside.apk"])
    assert android_device.main() == 2


def test_adb_subprocess_failure_is_redacted(monkeypatch):
    """Menjalankan argv tanpa shell dan tidak meneruskan stderr sensitif dari subprocess."""
    def runner(command, **kwargs):
        """Menirukan boundary command gagal tanpa akses perangkat."""
        assert command == ["adb", "devices", "-l"]
        assert "shell" not in kwargs
        return SimpleNamespace(returncode=1, stdout="", stderr="fixture-sensitive-output")

    monkeypatch.setattr(android_device.subprocess, "run", runner)
    with pytest.raises(android_device.AndroidReleaseError) as error:
        android_device._adb(["devices", "-l"])
    assert "fixture-sensitive-output" not in str(error.value)
