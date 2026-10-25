"""Uji orkestrasi release tanpa Azure atau Docker nyata."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import release_cli
import release_manifest
import release_orchestration


def _config() -> dict[str, str]:
    """Menyediakan identitas resource nonrahasia untuk skenario terisolasi."""
    return {
        "environment": "production",
        "resource_group": "cortex-production-rg",
        "core_app": "cortex-core",
        "worker_job": "cortex-worker",
        "migrate_job": "cortex-migrate",
        "registry": "cortexregistry",
    }


def _release_fixture(state: str = "preparing") -> dict[str, object]:
    """Membentuk manifest lengkap sesuai skema yang dihasilkan new_manifest."""
    config = _config()
    core_digest = "sha256:" + "a" * 64
    worker_digest = "sha256:" + "b" * 64
    return {
        "release_id": "fixture-release",
        "environment": config["environment"],
        "created_at": "2026-10-13T00:00:00+00:00",
        "commit": "source-commit",
        "source_marker": None,
        "source_clean": True,
        "registry": config["registry"],
        "registry_server": "registry.example",
        "resources": {key: config[key] for key in ("resource_group", "core_app", "worker_job", "migrate_job", "registry")},
        "images": {
            "core": f"registry.example/core-service@{core_digest}",
            "worker": f"registry.example/compute-worker@{worker_digest}",
        },
        "digests": {"core": core_digest, "worker": worker_digest},
        "revisions": {"core": None},
        "migration": {"job": config["migrate_job"], "execution": None, "status": "not_started"},
        "schema": {"name": "cortex", "head": "schema-head"},
        "rollout": {"previous": None, "observed": None},
        "readiness": {"status": "not_checked", "smoke": "not_checked"},
        "state": state,
    }


def test_release_lock_rejects_concurrent_release(tmp_path: Path) -> None:
    """Lock kedua pada environment sama ditolak sampai release pertama selesai."""
    with release_orchestration.release_lock("production", tmp_path):
        with pytest.raises(release_manifest.ReleaseError, match="sedang berjalan"):
            with release_orchestration.release_lock("production", tmp_path):
                pytest.fail("Lock release kedua tidak boleh masuk.")


@pytest.mark.parametrize("suspended_resource", ["cortex-core", "cortex-worker"])
def test_suspended_tag_blocks_release_before_resource_mutation(
    monkeypatch: pytest.MonkeyPatch, suspended_resource: str
) -> None:
    """Tag suspended pada Core atau worker menghentikan alur sebelum mutasi."""
    reads: list[list[str]] = []

    def read_tags(arguments: list[str], runner: object) -> dict[str, str]:
        """Mengembalikan status tag resource tanpa menjalankan Azure."""
        reads.append(arguments)
        name = arguments[arguments.index("-n") + 1]
        return {"cortexOperationState": "suspended" if name == suspended_resource else "running"}

    monkeypatch.setattr(release_orchestration, "azure_json", read_tags)
    with pytest.raises(release_manifest.ReleaseError, match="suspended"):
        release_orchestration.ensure_not_suspended(_config())
    assert len(reads) == (1 if suspended_resource == "cortex-core" else 2)
    assert suspended_resource in reads[-1]


def test_release_build_uses_immutable_digest_pair(monkeypatch: pytest.MonkeyPatch) -> None:
    """Manifest build mengikat repository Core dan worker pada digest masing-masing."""
    commands: list[list[str]] = []
    digests = {"core-service": "sha256:core-digest", "compute-worker": "sha256:worker-digest"}

    def run(command: list[str], timeout: int = 600) -> str:
        """Merekam build dan push yang diminta tanpa menjalankan Docker."""
        commands.append(command)
        return "source-commit" if command[0] == "git" else ""

    monkeypatch.setattr(release_cli, "_run", run)
    monkeypatch.setattr(release_cli, "image_digest", lambda config, repository, tag: digests[repository])
    result = release_cli._build_push(_config(), "release-42", "registry.example")
    assert result == {
        "registry_server": "registry.example",
        "images": {
            "core": "registry.example/core-service@sha256:core-digest",
            "worker": "registry.example/compute-worker@sha256:worker-digest",
        },
        "digests": {"core": digests["core-service"], "worker": digests["compute-worker"]},
    }
    assert sum(command[:2] == ["docker", "build"] for command in commands) == 2


def test_legacy_build_rejects_dirty_default_commit_tag(monkeypatch: pytest.MonkeyPatch) -> None:
    """Command legacy menolak sumber berubah sebelum memakai tag commit yang menyesatkan."""
    commands: list[list[str]] = []

    def run(command: list[str], timeout: int = 600) -> str:
        """Merekam pemeriksaan Git dan membuktikan build tidak dimulai."""
        commands.append(command)
        return " M core-service/app.py" if command[1:3] == ["status", "--porcelain"] else "commit-sha"

    monkeypatch.setattr(release_cli, "_run", run)
    monkeypatch.setattr(release_cli, "_login_registry", lambda config: pytest.fail("Login tidak boleh dimulai."))
    with pytest.raises(release_manifest.ReleaseError, match="--release ID eksplisit"):
        release_cli.legacy_command("core", _config())
    assert len(commands) == 1
    assert commands[0][:3] == ["git", "status", "--porcelain"]


def test_migration_requires_manual_trigger(monkeypatch: pytest.MonkeyPatch) -> None:
    """Job migrasi dengan trigger selain Manual ditolak sebelum update atau start."""
    monkeypatch.setattr(release_orchestration, "_job_trigger", lambda *args: "Event")
    monkeypatch.setattr(release_orchestration, "_set_job_image", lambda *args: pytest.fail("Image job tidak boleh berubah."))
    with pytest.raises(release_manifest.ReleaseError, match="Manual"):
        release_orchestration.run_migration(_config(), "registry/core@sha256:abc")


@pytest.mark.parametrize(
    ("record", "expected"),
    [({"name": "execution-other", "status": "Succeeded"}, "ExecutionMismatch"),
     ({"name": "execution-started", "status": "Failed"}, "Failed")],
)
def test_migration_polls_exact_execution_and_records_failure(
    monkeypatch: pytest.MonkeyPatch, record: dict[str, str], expected: str
) -> None:
    """Execution lain atau migration gagal menghasilkan error yang eksplisit."""
    monkeypatch.setattr(release_orchestration, "_job_trigger", lambda *args: "Manual")
    monkeypatch.setattr(release_orchestration, "_set_job_image", lambda *args: None)
    monkeypatch.setattr(release_orchestration, "azure_text", lambda *args: "execution-started")
    monkeypatch.setattr(release_orchestration, "azure_json", lambda *args: record)
    with pytest.raises(release_orchestration.MigrationExecutionError) as error:
        release_orchestration.run_migration(_config(), "registry/core@sha256:abc", poller=lambda _: None)
    assert error.value.execution == "execution-started"
    assert error.value.status == expected


def test_migration_success_polls_exact_started_execution(monkeypatch: pytest.MonkeyPatch) -> None:
    """Migration sukses hanya diterima dari execution yang baru saja dimulai."""
    queries: list[list[str]] = []
    monkeypatch.setattr(release_orchestration, "_job_trigger", lambda *args: "Manual")
    monkeypatch.setattr(release_orchestration, "_set_job_image", lambda *args: None)
    monkeypatch.setattr(release_orchestration, "azure_text", lambda *args: "execution-new")

    def execution(arguments: list[str], runner: object) -> dict[str, str]:
        """Mencatat nama execution lalu memberi status sukses."""
        queries.append(arguments)
        return {"name": "execution-new", "status": "Succeeded"}

    monkeypatch.setattr(release_orchestration, "azure_json", execution)
    assert release_orchestration.run_migration(_config(), "registry/core@sha256:abc") == ("execution-new", "Succeeded")
    assert queries[0][queries[0].index("-n") + 1] == "cortex-migrate"
    assert queries[0][queries[0].index("--job-execution-name") + 1] == "execution-new"


def test_migration_failure_stops_rollout_and_is_saved(monkeypatch: pytest.MonkeyPatch) -> None:
    """Migration gagal tersimpan pada manifest dan tidak memulai update workload."""
    manifest = _release_fixture()
    writes: list[dict[str, object]] = []
    monkeypatch.setattr(release_orchestration, "ensure_not_suspended", lambda *args: None)
    monkeypatch.setattr(release_orchestration, "save_manifest", lambda item: writes.append(dict(item)))
    monkeypatch.setattr(release_orchestration, "_read_active_pair", lambda *args: {
        "core_image": "registry.example/core-service@sha256:old",
        "worker_image": "registry.example/compute-worker@sha256:old",
        "core_revision": "core--old",
    })

    def fail_migration(*args: object) -> tuple[str, str]:
        """Menyimulasikan execution Azure yang gagal eksplisit."""
        raise release_orchestration.MigrationExecutionError("exec-failed", "Failed")

    monkeypatch.setattr(release_orchestration, "run_migration", fail_migration)
    runner = lambda *args, **kwargs: pytest.fail("Workload tidak boleh berubah setelah migration gagal.")
    with pytest.raises(release_orchestration.MigrationExecutionError):
        release_orchestration.release_pair(_config(), manifest, runner)
    assert writes[-1]["state"] == "migration_failed"
    assert writes[-1]["migration"] == {"job": "cortex-migrate", "execution": "exec-failed", "status": "Failed"}


def test_partial_rollout_records_core_success_and_worker_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """Worker gagal setelah API berubah; manifest menyimpan pasangan aktual parsial."""
    manifest = _release_fixture()
    previous = {
        "core_image": "registry.example/core-service@sha256:old",
        "worker_image": "registry.example/compute-worker@sha256:old",
        "core_revision": "core--old",
    }
    observed = {"core_image": manifest["images"]["core"], "worker_image": previous["worker_image"], "core_revision": "core--partial"}
    pairs = iter((previous, observed, observed))
    writes: list[dict[str, object]] = []
    calls: list[list[str]] = []
    monkeypatch.setattr(release_orchestration, "ensure_not_suspended", lambda *args: None)
    monkeypatch.setattr(release_orchestration, "run_migration", lambda *args: ("exec-partial", "Succeeded"))
    monkeypatch.setattr(release_orchestration, "save_manifest", lambda item: writes.append(dict(item)))
    monkeypatch.setattr(release_orchestration, "_read_active_pair", lambda *args: next(pairs))

    def runner(command: list[str], **kwargs: object) -> SimpleNamespace:
        """Menerima API update lalu mensimulasikan kegagalan update worker."""
        calls.append(command)
        failed = "job" in command and "update" in command
        return SimpleNamespace(returncode=1 if failed else 0, stdout="", stderr="")

    with pytest.raises(release_manifest.ReleaseError, match="worker gagal"):
        release_orchestration.release_pair(_config(), manifest, runner)
    assert writes[-1]["state"] == "partial_rollout"
    assert manifest["rollout"] == {"previous": previous, "observed": observed}
    assert any("containerapp" in call and "update" in call for call in calls)
