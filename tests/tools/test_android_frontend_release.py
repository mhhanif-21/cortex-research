"""Menguji batas perubahan backend untuk build APK frontend tanpa deployment baru."""
from pathlib import Path
from types import SimpleNamespace
import pytest

import android_source
from android_release_config import AndroidReleaseError


@pytest.mark.parametrize("changed", ["", "core-service/src/main.py\n", "contracts/api/v1/reports.py\n"])
def test_frontend_release_requires_identical_backend_inputs(monkeypatch, tmp_path, changed):
    """Git memeriksa semua input runtime, sedangkan perubahan frontend tidak masuk path filter."""
    calls = []

    def run(arguments, **kwargs):
        """Merekam permintaan Git pada boundary proses tanpa menjalankan deployment."""
        calls.append(arguments)
        return SimpleNamespace(returncode=0, stdout=changed)

    monkeypatch.setattr(android_source.subprocess, "run", run)
    if changed:
        with pytest.raises(AndroidReleaseError, match="Input runtime backend berubah"):
            android_source.validate_client_source(tmp_path, "b" * 40, "a" * 40)
    else:
        android_source.validate_client_source(tmp_path, "b" * 40, "a" * 40)
    assert calls[0][calls[0].index("--") + 1:] == list(android_source.BACKEND_INPUTS)
    assert not any(value.startswith("client/") for value in android_source.BACKEND_INPUTS)


def test_unknown_commit_stops_before_build(monkeypatch, tmp_path):
    """Commit yang tidak tersedia tidak dianggap perubahan frontend yang aman."""
    monkeypatch.setattr(android_source.subprocess, "run", lambda *_a, **_k:
                        SimpleNamespace(returncode=128, stdout=""))
    with pytest.raises(AndroidReleaseError, match="tidak tersedia"):
        android_source.validate_client_source(tmp_path, "b" * 40, "a" * 40)


def test_backend_input_list_covers_both_runtime_docker_copy_sources():
    """Setiap sumber COPY base runtime tercakup agar dependency baru tidak dilewatkan."""
    root = Path(__file__).resolve().parents[2]
    for file in ("core-service/Dockerfile", "compute-worker/Dockerfile"):
        source = (root / file).read_text().split("FROM base AS test")[0]
        for line in source.splitlines():
            if line.startswith("COPY "):
                path = line.split()[-2]
                assert any(path == item or path.startswith(item + "/") for item in android_source.BACKEND_INPUTS), path
