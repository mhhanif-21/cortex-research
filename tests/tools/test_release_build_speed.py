"""Memverifikasi cache Docker dan konkurensi pembangunan image release."""

from __future__ import annotations

from pathlib import Path
from threading import Barrier, Lock

import pytest

from release_build import build_push_pair
from release_manifest import ReleaseError


def test_revision_label_is_applied_after_cached_runtime_dependencies() -> None:
    """Label revision berada di runtime setelah base memuat dependensi dan source."""
    root = Path(__file__).resolve().parents[2]
    for relative_path in ("core-service/Dockerfile", "compute-worker/Dockerfile"):
        dockerfile = (root / relative_path).read_text(encoding="utf-8")
        runtime_start = dockerfile.index("FROM base AS runtime")
        label_position = dockerfile.index("LABEL org.opencontainers.image.revision")
        dependency_position = dockerfile.index("RUN pip install")
        source_position = dockerfile.index("COPY ", dependency_position)
        assert runtime_start < label_position
        assert label_position > dependency_position
        assert label_position > source_position


def test_build_push_pair_runs_both_builds_concurrently() -> None:
    """Barrier pada dua build membuktikan kedua service berjalan bersamaan."""
    build_barrier = Barrier(2, timeout=2)
    lock = Lock()
    commands: list[list[str]] = []

    def run(command: list[str], timeout: int = 600) -> str:
        """Merekam command Docker dan menyinkronkan dua proses build."""
        assert timeout == 600
        with lock:
            commands.append(command)
        if command[:2] == ["docker", "build"]:
            build_barrier.wait()
        return ""

    result = build_push_pair(
        {"registry": "registry"},
        "release-42",
        "registry.example",
        "commit-sha",
        run,
        lambda config, repository, tag: f"sha256:{repository}",
    )

    assert result["registry_server"] == "registry.example"
    assert result["images"] == {
        "core": "registry.example/core-service@sha256:core-service",
        "worker": "registry.example/compute-worker@sha256:compute-worker",
    }
    assert result["digests"] == {
        "core": "sha256:core-service",
        "worker": "sha256:compute-worker",
    }
    assert sum(command[:2] == ["docker", "build"] for command in commands) == 2
    assert sum(command[:2] == ["docker", "push"] for command in commands) == 2


def test_build_failure_message_hides_runner_output(capsys: pytest.CaptureFixture[str]) -> None:
    """Kegagalan build diteruskan dengan pesan aman tanpa membocorkan output runner."""

    def run(command: list[str], timeout: int = 600) -> str:
        """Memunculkan kegagalan simulasi yang berisi nilai rahasia."""
        raise RuntimeError("credential=private-value")

    with pytest.raises(ReleaseError, match="keluaran mentah disembunyikan"):
        build_push_pair(
            {}, "release-42", "registry.example", "commit-sha", run,
            lambda config, repository, tag: "sha256:unused",
        )
    assert "private-value" not in capsys.readouterr().out
