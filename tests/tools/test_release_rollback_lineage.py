"""Regresi manifest transisi rollback, revision aktual dan kegagalan parsial."""

import json
from types import SimpleNamespace

import pytest

import release_cli
import release_manifest
import release_orchestration as orchestration
import release_rollback
from test_release_rollback import _config, _manifest


@pytest.fixture
def boundary(tmp_path, monkeypatch):
    """Menyediakan manifest nyata di disk dengan Azure CLI sebagai boundary terisolasi."""
    directory = tmp_path / "production"
    directory.mkdir()
    for name in ("old", "new"):
        (directory / f"{name}.json").write_text(json.dumps(_manifest(name)))
    active = {
        "core_image": _manifest("new")["images"]["core"],
        "worker_image": _manifest("new")["images"]["worker"],
        "core_revision": "core--new",
    }
    failure = {"worker": False, "readiness": False, "core": False}
    monkeypatch.setattr(orchestration, "_read_active_pair", lambda *_: dict(active))
    monkeypatch.setattr(orchestration, "azure_text", lambda *_: "registry.example")
    monkeypatch.setattr(orchestration, "ensure_not_suspended", lambda *_: None)

    def worker(config, job, image, runner):
        """Mencatat update worker atau mengembalikan kegagalan boundary yang diminta."""
        if failure["worker"]:
            raise release_manifest.ReleaseError("Worker update failed")
        active["worker_image"] = image

    def readiness(config):
        """Mengembalikan outcome readiness tanpa melakukan koneksi jaringan."""
        failed = failure["readiness"] and active["core_revision"] != "core--new"
        return {"status": "failed" if failed else "ready", "smoke": "failed" if failed else "passed"}

    def runner(command, **kwargs):
        """Memproyeksikan image dan revision baru sesudah update API yang berhasil."""
        if failure["core"]:
            return SimpleNamespace(returncode=1)
        active["core_image"] = command[command.index("--image") + 1]
        active["core_revision"] += "-rollback"
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(orchestration, "_set_job_image", worker)
    monkeypatch.setattr(orchestration, "check_readiness", readiness)
    return directory, active, failure, runner


def test_rollback_release_check_and_next_rollback_preserve_lineage(boundary, monkeypatch):
    """Membuktikan transisi dapat diperiksa dan dipakai sebagai histori rollback berikutnya."""
    directory, active, _, runner = boundary
    original = (directory / "old.json").read_bytes()
    restored = release_rollback.rollback_pair(_config(), "old", directory, runner)
    assert restored["release_id"].startswith("rollback-")
    assert restored["rollback"] == {"target_release": "old", "previous_release": "new"}
    assert restored["migration"]["execution"] == "exec-new"
    assert restored["revisions"]["core"] == active["core_revision"] != "core--old"
    assert restored["state"] == "ready"
    assert (directory / "old.json").read_bytes() == original
    assert release_rollback._latest_schema_manifest(_config(), directory) == restored
    assert release_rollback._active_pair_matches(_config(), restored, runner)

    def query(arguments):
        """Menyediakan metadata workload dan execution migration untuk release-check nyata."""
        if "execution" in arguments:
            return {"name": "exec-new", "status": "Succeeded"}
        if "job" in arguments:
            return [active["worker_image"]]
        return {"revision": active["core_revision"], "images": [active["core_image"]]}

    monkeypatch.setattr(release_cli, "environment_release_dir", lambda _: directory)
    monkeypatch.setattr(release_cli, "azure_json", query)
    monkeypatch.setattr(release_cli, "check_readiness", lambda _: {"status": "ready", "smoke": "passed"})
    assert release_cli.release_check(_config(), restored["release_id"]) == 0
    again = release_rollback.rollback_pair(_config(), "new", directory, runner)
    assert again["rollback"]["previous_release"] == restored["release_id"]
    assert again["images"] == _manifest("new")["images"]
    assert again["revisions"]["core"] == active["core_revision"]


@pytest.mark.parametrize("stage", ["core", "worker", "readiness"])
def test_failed_rollback_records_observed_pair_without_ready_state(boundary, stage):
    """Mencatat kegagalan dan pasangan teramati tanpa menyatakan rollback berhasil."""
    directory, active, failure, runner = boundary
    failure[stage] = True
    with pytest.raises(release_manifest.ReleaseError):
        release_rollback.rollback_pair(_config(), "old", directory, runner)
    transitions = list(directory.glob("rollback-*.json"))
    assert len(transitions) == 1
    record = json.loads(transitions[0].read_text())
    assert record["state"] == "partial_rollout"
    assert record["failure_stage"] == {"core": "core_update", "worker": "worker_update", "readiness": "readiness"}[stage]
    assert record["rollout"]["observed"] == active
    assert record["readiness"]["status"] != "ready"
    if stage == "worker":
        assert active["worker_image"] == _manifest("new")["images"]["worker"]
        assert release_rollback._active_pair_matches(_config(), record, runner)


@pytest.mark.parametrize("invalid", ["duplicate_time", "invalid_time", "wrong_filename", "broken_json"])
def test_ambiguous_or_corrupt_manifest_blocks_rollback_before_mutation(boundary, invalid):
    """Menolak waktu ambigu, identitas file salah dan JSON rusak sebelum menulis workload."""
    directory, active, _, _ = boundary
    before = dict(active)
    record = _manifest("new")
    if invalid == "duplicate_time":
        record["created_at"] = _manifest("old")["created_at"]
    elif invalid == "invalid_time":
        record["created_at"] = "invalid"
    elif invalid == "wrong_filename":
        record["release_id"] = "other"
    (directory / "new.json").write_text("{" if invalid == "broken_json" else json.dumps(record))
    with pytest.raises(release_manifest.ReleaseError):
        release_rollback.rollback_pair(_config(), "old", directory, lambda *_a, **_k: pytest.fail("Mutation forbidden"))
    assert active == before
    assert list(directory.glob("rollback-*.json")) == []
