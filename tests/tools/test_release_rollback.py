"""Uji pengamanan rollback release terhadap keadaan Azure yang teramati."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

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


def _manifest(release_id: str, state: str = "ready", head: str = "head-a") -> dict[str, object]:
    """Membentuk manifest pasangan image yang dipakai pengujian rollback."""
    core_digest = "sha256:" + hashlib.sha256(f"{release_id}:core".encode()).hexdigest()
    worker_digest = "sha256:" + hashlib.sha256(f"{release_id}:worker".encode()).hexdigest()
    return {
        "release_id": release_id,
        "environment": "production",
        "created_at": f"2026-10-13T00:00:{1 if release_id == 'old' else 2:02d}+00:00",
        "registry": "cortexregistry",
        "registry_server": "registry.example",
        "resources": {
            "resource_group": "cortex-production-rg",
            "core_app": "cortex-core",
            "worker_job": "cortex-worker",
            "migrate_job": "cortex-migrate",
            "registry": "cortexregistry",
        },
        "images": {
            "core": f"registry.example/core-service@{core_digest}",
            "worker": f"registry.example/compute-worker@{worker_digest}",
        },
        "digests": {"core": core_digest, "worker": worker_digest},
        "revisions": {"core": f"core--{release_id}"},
        "migration": {"job": "cortex-migrate", "execution": f"exec-{release_id}", "status": "Succeeded"},
        "schema": {"name": "cortex", "head": head, "applied_head": head},
        "readiness": {"status": "ready", "smoke": "passed"},
        "state": state,
    }


def _mock_active_pair(
    monkeypatch: pytest.MonkeyPatch,
    manifest: dict[str, object],
    pair: dict[str, str] | None = None,
) -> dict[str, str]:
    """Memproyeksikan image dan revision aktif seperti respons Azure CLI."""
    pair = pair or {
        "core_image": manifest["images"]["core"],
        "worker_image": manifest["images"]["worker"],
        "core_revision": manifest["revisions"]["core"],
    }

    def query(arguments: list[str], runner: object) -> dict[str, object]:
        """Mengembalikan metadata workload sesuai resource yang diminta."""
        if "job" in arguments:
            return {"name": "cortex-worker", "containers": [{"name": "worker", "image": pair["worker_image"]}]}
        return {
            "name": "cortex-core",
            "revision": pair["core_revision"],
            "containers": [{"name": "core", "image": pair["core_image"]}],
        }

    monkeypatch.setattr(release_orchestration, "azure_json", query)
    monkeypatch.setattr(release_orchestration, "azure_text", lambda *args: "registry.example")
    return pair


def test_rollback_refuses_schema_incompatible_release(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Rollback berhenti sebelum perubahan Azure jika schema head sudah maju."""
    directory = tmp_path / "production"
    directory.mkdir()
    (directory / "old.json").write_text(json.dumps(_manifest("old", head="head-old")))
    latest = _manifest("new", head="head-new")
    (directory / "new.json").write_text(json.dumps(latest))
    _mock_active_pair(monkeypatch, latest)
    monkeypatch.setattr(release_orchestration, "ensure_not_suspended", lambda *args: pytest.fail("Guard tidak semestinya dicapai."))
    monkeypatch.setattr(release_orchestration, "check_readiness", lambda config: {"status": "ready"})
    runner = lambda *args, **kwargs: pytest.fail("Rollback tidak kompatibel tidak boleh menulis ke Azure.")
    with pytest.raises(release_manifest.ReleaseError, match="tidak kompatibel"):
        release_orchestration.rollback_pair(_config(), "old", directory, runner)


def test_rollback_refuses_stale_local_manifest_when_azure_pair_differs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Manifest lokal stale tidak membuktikan schema bila Azure menjalankan pasangan lain."""
    directory = tmp_path / "production"
    directory.mkdir()
    old = _manifest("old", head="head-same")
    latest = _manifest("new", head="head-same")
    (directory / "old.json").write_text(json.dumps(old))
    (directory / "new.json").write_text(json.dumps(latest))
    _mock_active_pair(monkeypatch, old)
    monkeypatch.setattr(release_orchestration, "ensure_not_suspended", lambda *args: pytest.fail("Tidak boleh mencapai mutasi."))
    monkeypatch.setattr(release_orchestration, "check_readiness", lambda config: pytest.fail("Manifest stale tidak membuktikan readiness."))
    runner = lambda *args, **kwargs: pytest.fail("Pasangan stale tidak boleh ditulis ke Azure.")
    with pytest.raises(release_manifest.ReleaseError, match="tidak cocok"):
        release_orchestration.rollback_pair(_config(), "old", directory, runner)


def test_rollback_refuses_unknown_azure_pair_without_matching_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Image aktif tanpa manifest lokal yang cocok membuat rollback gagal tertutup."""
    directory = tmp_path / "production"
    directory.mkdir()
    (directory / "old.json").write_text(json.dumps(_manifest("old")))
    _mock_active_pair(monkeypatch, _manifest("external"))
    monkeypatch.setattr(release_orchestration, "ensure_not_suspended", lambda *args: pytest.fail("Tidak boleh mencapai mutasi."))
    monkeypatch.setattr(release_orchestration, "check_readiness", lambda config: pytest.fail("Pasangan tak dikenal tidak boleh diuji lanjut."))
    runner = lambda *args, **kwargs: pytest.fail("Pasangan tak dikenal tidak boleh ditulis ke Azure.")
    with pytest.raises(release_manifest.ReleaseError, match="tidak cocok"):
        release_orchestration.rollback_pair(_config(), "old", directory, runner)


def test_rollback_refuses_matching_images_with_unmatched_core_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Image sama dengan revision Core berbeda tidak membuktikan manifest aktif."""
    directory = tmp_path / "production"
    directory.mkdir()
    latest = _manifest("latest")
    (directory / "latest.json").write_text(json.dumps(latest))

    def query(arguments: list[str], runner: object) -> dict[str, object]:
        """Mengembalikan image tercatat dengan revision deployment yang berbeda."""
        if "job" in arguments:
            return {"name": "cortex-worker", "containers": [{"name": "worker", "image": latest["images"]["worker"]}]}
        return {
            "name": "cortex-core",
            "revision": "core--outside-manifest",
            "containers": [{"name": "core", "image": latest["images"]["core"]}],
        }

    monkeypatch.setattr(release_orchestration, "azure_json", query)
    monkeypatch.setattr(release_orchestration, "azure_text", lambda *args: "registry.example")
    monkeypatch.setattr(release_orchestration, "ensure_not_suspended", lambda *args: pytest.fail("Tidak boleh mencapai mutasi."))
    monkeypatch.setattr(release_orchestration, "check_readiness", lambda config: pytest.fail("Revision tidak cocok."))
    runner = lambda *args, **kwargs: pytest.fail("Revision tidak cocok tidak boleh menulis ke Azure.")
    with pytest.raises(release_manifest.ReleaseError, match="tidak cocok"):
        release_orchestration.rollback_pair(_config(), "latest", directory, runner)


def test_rollback_refuses_manifest_for_different_resource_identity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Manifest dari resource lain ditolak sebelum pembacaan atau perubahan Azure."""
    directory = tmp_path / "production"
    directory.mkdir()
    target = _manifest("old")
    target["resources"]["resource_group"] = "other-resource-group"
    (directory / "old.json").write_text(json.dumps(target))
    monkeypatch.setattr(release_orchestration, "azure_json", lambda *args: pytest.fail("Identitas harus diperiksa lokal."))
    monkeypatch.setattr(release_orchestration, "ensure_not_suspended", lambda *args: pytest.fail("Tidak boleh mencapai mutasi."))
    runner = lambda *args, **kwargs: pytest.fail("Resource mismatch tidak boleh ditulis ke Azure.")
    with pytest.raises(release_manifest.ReleaseError, match="manifest release lengkap"):
        release_orchestration.rollback_pair(_config(), "old", directory, runner)


def test_rollback_refuses_when_latest_migration_status_is_ambiguous(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Migration gagal setelah start membuat schema ambigu dan memblokir rollback."""
    directory = tmp_path / "production"
    directory.mkdir()
    (directory / "old.json").write_text(json.dumps(_manifest("old", head="head-old")))
    failed = _manifest("failed", state="migration_failed", head="head-old")
    failed["migration"] = {"job": "cortex-migrate", "execution": "exec-failed", "status": "Failed"}
    (directory / "failed.json").write_text(json.dumps(failed))
    monkeypatch.setattr(release_orchestration, "ensure_not_suspended", lambda *args: None)
    monkeypatch.setattr(release_orchestration, "check_readiness", lambda *args: pytest.fail("Schema ambigu tidak boleh rollback."))
    runner = lambda *args, **kwargs: pytest.fail("Rollback schema ambigu tidak boleh menulis ke Azure.")
    with pytest.raises(release_manifest.ReleaseError, match="Migration terbaru gagal"):
        release_orchestration.rollback_pair(_config(), "old", directory, runner)


def test_rollback_applies_both_images_for_compatible_schema(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Rollback kompatibel memperbarui API dan worker ke digest release yang sama."""
    directory = tmp_path / "production"
    directory.mkdir()
    (directory / "old.json").write_text(json.dumps(_manifest("old", head="head-same")))
    latest = _manifest("new", head="head-same")
    (directory / "new.json").write_text(json.dumps(latest))
    active = _mock_active_pair(monkeypatch, latest)
    monkeypatch.setattr(release_orchestration, "ensure_not_suspended", lambda *args: None)
    monkeypatch.setattr(release_orchestration, "check_readiness", lambda config: {"status": "ready", "smoke": "passed"})
    writes: list[tuple[str, str]] = []
    monkeypatch.setattr(release_orchestration, "_set_job_image", lambda config, job, image, runner: (writes.append((job, image)), active.update(worker_image=image)))
    calls: list[list[str]] = []

    def runner(command: list[str], **kwargs: object) -> SimpleNamespace:
        """Merekam update API tanpa memanggil Azure."""
        calls.append(command)
        active.update(core_image=command[command.index("--image") + 1], core_revision="core--rollback")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    release_orchestration.rollback_pair(_config(), "old", directory, runner)
    assert len(calls) == 1
    assert calls[0][calls[0].index("--image") + 1] == _manifest("old", head="head-same")["images"]["core"]
    assert writes == [("cortex-worker", _manifest("old")["images"]["worker"])]


def test_rollback_accepts_recorded_api_only_partial_pair_with_same_schema(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Partial rollout tercatat membolehkan rollback bila image aktif cocok persis."""
    directory = tmp_path / "production"
    directory.mkdir()
    target = _manifest("old", head="head-same")
    partial = _manifest("new", state="partial_rollout", head="head-same")
    previous = {
        "core_image": target["images"]["core"],
        "worker_image": target["images"]["worker"],
        "core_revision": target["revisions"]["core"],
    }
    observed = {
        "core_image": partial["images"]["core"],
        "worker_image": previous["worker_image"],
        "core_revision": partial["revisions"]["core"],
    }
    partial["rollout"] = {"previous": previous, "observed": observed}
    (directory / "old.json").write_text(json.dumps(target))
    (directory / "new.json").write_text(json.dumps(partial))
    active = _mock_active_pair(monkeypatch, partial, observed)
    monkeypatch.setattr(release_orchestration, "ensure_not_suspended", lambda *args: None)
    monkeypatch.setattr(release_orchestration, "check_readiness", lambda config: {"status": "ready", "smoke": "passed"})
    writes: list[tuple[str, str]] = []
    monkeypatch.setattr(release_orchestration, "_set_job_image", lambda config, job, image, runner: (writes.append((job, image)), active.update(worker_image=image)))
    calls: list[list[str]] = []

    def runner(command: list[str], **kwargs: object) -> SimpleNamespace:
        """Merekam update API untuk menguji rollback pasangan tanpa Azure."""
        calls.append(command)
        active.update(core_image=command[command.index("--image") + 1], core_revision="core--rollback")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    release_orchestration.rollback_pair(_config(), "old", directory, runner)
    assert len(calls) == 1 and target["images"]["core"] in calls[0]
    assert writes == [("cortex-worker", target["images"]["worker"])]
