"""Validasi bukti schema aktif dan pemulihan pasangan image release."""

from __future__ import annotations

import json
import subprocess
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from release_manifest import RELEASE_DIR, ReleaseError, load_manifest, save_manifest
import release_orchestration as orchestration
from release_state import has_immutable_pair, matches_environment


def _latest_schema_manifest(config: dict[str, str], directory: Path) -> dict[str, Any]:
    """Memilih manifest migrasi terbaru tanpa melewati execution gagal atau ambigu."""
    candidates: list[dict[str, Any]] = []
    for path in directory.glob("*.json"):
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ReleaseError("Manifest lokal rusak; kompatibilitas schema tidak dapat dibuktikan.") from exc
        if not isinstance(manifest, dict) or manifest.get("environment") != config["environment"] or manifest.get("release_id") != path.stem:
            raise ReleaseError("Identitas manifest lokal tidak valid untuk environment rollback.")
        migration = manifest.get("migration", {})
        if not isinstance(migration, dict):
            raise ReleaseError("Status migration pada manifest lokal tidak valid.")
        if migration.get("execution") or migration.get("status") == "StartUnconfirmed":
            candidates.append(manifest)
    if not candidates:
        raise ReleaseError("Tidak ada manifest lokal untuk membuktikan schema release aktif.")
    if not all(isinstance(item.get("created_at"), str) for item in candidates):
        raise ReleaseError("Waktu manifest lokal tidak valid untuk menentukan migration terbaru.")
    try:
        timestamps = [datetime.fromisoformat(item["created_at"]) for item in candidates]
        if any(stamp.tzinfo is None for stamp in timestamps) or len(set(timestamps)) != len(timestamps):
            raise ValueError
        latest = candidates[max(range(len(candidates)), key=lambda index: timestamps[index])]
    except (ValueError, TypeError) as exc:
        raise ReleaseError("Waktu manifest lokal rusak atau ambigu; rollback ditolak.") from exc
    migration = latest.get("migration", {})
    if migration.get("status") != "Succeeded" or migration.get("job") != config["migrate_job"]:
        raise ReleaseError("Migration terbaru gagal atau ambigu; rollback ditolak tanpa fallback ke manifest lama.")
    if not migration.get("execution") or latest.get("state") not in {
        "ready", "partial_rollout", "core_updated", "pair_updated"
    }:
        raise ReleaseError("Manifest migration terbaru belum membuktikan rollout Core/worker.")
    if not matches_environment(latest, config) or not has_immutable_pair(latest):
        raise ReleaseError("Identitas resource atau digest manifest aktif tidak valid.")
    revisions = latest.get("revisions", {})
    if not isinstance(revisions, dict) or not revisions.get("core"):
        raise ReleaseError("Revision Core manifest terbaru tidak tersedia.")
    schema = latest.get("schema", {})
    if not isinstance(schema, dict) or not schema.get("head"):
        raise ReleaseError("Bukti schema head pada manifest terbaru tidak valid.")
    if schema.get("applied_head") not in (None, schema.get("head")):
        raise ReleaseError("Bukti schema head pada manifest terbaru tidak valid.")
    return latest


def _active_pair_matches(config: dict[str, str], manifest: dict[str, Any], runner=subprocess.run) -> bool:
    """Mencocokkan pasangan Azure terkini dengan bukti rollout dan revision manifest."""
    registry_server = orchestration.azure_text(
        ["acr", "show", "--name", config["registry"], "--query", "loginServer"], runner
    )
    if registry_server != manifest["registry_server"]:
        return False
    actual = orchestration._read_active_pair(config, runner)
    if manifest["state"] == "ready":
        expected = {
            "core_image": manifest["images"]["core"],
            "worker_image": manifest["images"]["worker"],
            "core_revision": manifest["revisions"]["core"],
        }
        return actual == expected
    rollout = manifest.get("rollout", {})
    if not isinstance(rollout, dict):
        return False
    previous = rollout.get("previous")
    observed = rollout.get("observed")
    if not isinstance(previous, dict) or not isinstance(observed, dict):
        return False
    api_only = (
        observed.get("core_image") == manifest["images"]["core"]
        and observed.get("worker_image") == previous.get("worker_image")
        and observed.get("core_revision") == manifest["revisions"]["core"]
    )
    pair_updated = (
        observed.get("core_image") == manifest["images"]["core"]
        and observed.get("worker_image") == manifest["images"]["worker"]
        and observed.get("core_revision") == manifest["revisions"]["core"]
    )
    return (api_only or pair_updated) and actual == observed


def _rollback_manifest(target: dict[str, Any], active: dict[str, Any], previous: dict[str, str]) -> dict[str, Any]:
    """Membentuk transisi baru tanpa mengubah bukti deployment target atau mengulang migration."""
    manifest = deepcopy(target)
    now = datetime.now(timezone.utc)
    if now <= datetime.fromisoformat(active["created_at"]):
        raise ReleaseError("Waktu aktif tidak mendahului rollback; periksa clock dan histori manifest.")
    manifest.update({
        "release_id": f"rollback-{now.strftime('%Y%m%dT%H%M%S%fZ')}-{uuid4().hex[:8]}",
        "created_at": now.isoformat(),
        "operation": "rollback",
        "rollback": {"target_release": target["release_id"], "previous_release": active["release_id"]},
        "migration": deepcopy(active["migration"]),
        "revisions": {"core": None},
        "rollout": {"previous": previous, "observed": None},
        "readiness": {"status": "not_checked", "smoke": "not_checked"},
        "state": "rollback_preparing",
    })
    manifest.pop("failure_stage", None)
    return manifest


def _observe(config: dict[str, str], manifest: dict[str, Any], runner: Any) -> dict[str, str]:
    """Merekam revision dan pasangan aktual setelah setiap perubahan workload."""
    pair = orchestration._read_active_pair(config, runner)
    manifest["rollout"]["observed"] = pair
    manifest["revisions"]["core"] = pair["core_revision"]
    return pair


def rollback_pair(
    config: dict[str, str],
    release_id: str,
    directory: Path | None = None,
    runner=subprocess.run,
) -> dict[str, Any]:
    """Mengembalikan pasangan image hanya setelah pasangan aktif dan schema DB terbukti."""
    directory = directory or RELEASE_DIR / config["environment"]
    target = load_manifest(release_id, directory)
    target_schema = target.get("schema", {})
    target_migration = target.get("migration", {})
    readiness_record = target.get("readiness", {})
    target_revisions = target.get("revisions", {})
    if (
        target.get("state") != "ready"
        or not matches_environment(target, config)
        or not has_immutable_pair(target)
        or not isinstance(target_schema, dict)
        or not isinstance(target_migration, dict)
        or not isinstance(readiness_record, dict)
        or not isinstance(target_revisions, dict)
        or not target_revisions.get("core")
        or target_migration.get("job") != config["migrate_job"]
        or target_migration.get("status") != "Succeeded"
        or not target_migration.get("execution")
        or not target_schema.get("head")
        or target_schema.get("applied_head") != target_schema.get("head")
        or readiness_record.get("status") != "ready"
        or readiness_record.get("smoke") != "passed"
    ):
        raise ReleaseError("Rollback memerlukan manifest release lengkap yang pernah readiness.")
    latest = _latest_schema_manifest(config, directory)
    if not _active_pair_matches(config, latest, runner):
        raise ReleaseError("Azure image pair atau Core revision tidak cocok dengan bukti manifest terbaru.")
    readiness = orchestration.check_readiness(config)
    if readiness.get("status") != "ready":
        raise ReleaseError("Readiness aktif tidak membuktikan schema database.")
    current_head = latest["schema"].get("applied_head") or latest["schema"].get("head")
    if target_schema["head"] != current_head:
        raise ReleaseError("Rollback ditolak karena release target tidak kompatibel dengan schema aktif.")
    previous = orchestration._read_active_pair(config, runner)
    manifest = _rollback_manifest(target, latest, previous)
    save_manifest(manifest, directory)
    stage = "core_update"
    try:
        orchestration.ensure_not_suspended(config, runner)
        core_result = runner(
            ["az", "containerapp", "update", "-g", config["resource_group"], "-n", config["core_app"], "--image", target["images"]["core"], "-o", "none"],
            capture_output=True, text=True, timeout=180,
        )
        if core_result.returncode:
            raise ReleaseError("Rollback API gagal; worker tetap pada image sebelumnya.")
        observed = _observe(config, manifest, runner)
        if observed["core_image"] != target["images"]["core"] or observed["worker_image"] != previous["worker_image"]:
            raise ReleaseError("Pasangan aktual setelah rollback API tidak sesuai.")
        manifest["state"] = "core_updated"
        save_manifest(manifest, directory)
        stage = "worker_update"
        orchestration.ensure_not_suspended(config, runner)
        orchestration._set_job_image(config, config["worker_job"], target["images"]["worker"], runner)
        observed = _observe(config, manifest, runner)
        if observed["core_image"] != target["images"]["core"] or observed["worker_image"] != target["images"]["worker"]:
            raise ReleaseError("Pasangan aktual setelah rollback worker tidak sesuai.")
        manifest["state"] = "pair_updated"
        save_manifest(manifest, directory)
        stage = "readiness"
        readiness = orchestration.check_readiness(config)
        manifest["readiness"] = readiness
        if readiness.get("status") != "ready" or readiness.get("smoke") != "passed":
            raise ReleaseError("Readiness pasangan rollback belum terbukti.")
        manifest["state"] = "ready"
        save_manifest(manifest, directory)
        return manifest
    except (ReleaseError, OSError, subprocess.TimeoutExpired) as exc:
        # Simpan keadaan yang benar-benar teramati agar worker gagal tidak tampak sebagai rollback sukses.
        manifest["state"] = "partial_rollout"
        manifest["failure_stage"] = stage
        try:
            _observe(config, manifest, runner)
        except (ReleaseError, OSError, subprocess.TimeoutExpired):
            manifest["rollout"]["observed"] = None
        save_manifest(manifest, directory)
        if isinstance(exc, ReleaseError):
            raise
        raise ReleaseError("Rollback tidak selesai; periksa manifest transisi parsial.") from exc
