"""Validasi identitas environment dan pembacaan pasangan workload Azure."""

from __future__ import annotations

import re
from typing import Any, Callable

from release_manifest import ReleaseError


def matches_environment(manifest: dict[str, Any], config: dict[str, str]) -> bool:
    """Memastikan manifest menamai environment dan seluruh resource target yang sama."""
    resource_keys = ("resource_group", "core_app", "worker_job", "migrate_job", "registry")
    expected = {key: config[key] for key in resource_keys}
    schema = manifest.get("schema")
    return (
        manifest.get("environment") == config["environment"]
        and manifest.get("registry") == config["registry"]
        and manifest.get("resources") == expected
        and isinstance(schema, dict)
        and schema.get("name") == config.get("database_schema", "cortex")
    )


def has_immutable_pair(manifest: dict[str, Any]) -> bool:
    """Memastikan dua image manifest memakai repository kanonik dan digest SHA-256 utuh."""
    images = manifest.get("images", {})
    digests = manifest.get("digests", {})
    registry_server = manifest.get("registry_server")
    if not isinstance(registry_server, str) or not registry_server:
        return False
    for service, repository in (("core", "core-service"), ("worker", "compute-worker")):
        digest = digests.get(service) if isinstance(digests, dict) else None
        image = images.get(service) if isinstance(images, dict) else None
        if not isinstance(digest, str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
            return False
        if not isinstance(image, str) or not image.startswith(f"{registry_server}/"):
            return False
        if image.rsplit("/", 1)[-1] != f"{repository}@{digest}":
            return False
    return True


def read_active_pair(
    config: dict[str, str],
    runner: Callable[..., Any],
    azure_json: Callable[..., Any],
) -> dict[str, str]:
    """Membaca identitas, image, dan revision workload yang sedang diterapkan."""
    group = config["resource_group"]
    core = azure_json(["containerapp", "show", "-g", group, "-n", config["core_app"], "--query", "{name:name,revision:properties.latestRevisionName,containers:properties.template.containers[].{name:name,image:image}}"], runner)
    worker = azure_json(["containerapp", "job", "show", "-g", group, "-n", config["worker_job"], "--query", "{name:name,containers:properties.template.containers[].{name:name,image:image}}"], runner)
    if not isinstance(core, dict) or not isinstance(worker, dict):
        raise ReleaseError("Azure tidak memberikan identitas workload aktif yang valid.")
    core_containers = core.get("containers", [])
    worker_containers = worker.get("containers", [])
    if (
        not isinstance(core_containers, list)
        or not isinstance(worker_containers, list)
        or not all(isinstance(item, dict) for item in core_containers + worker_containers)
    ):
        raise ReleaseError("Azure tidak memberikan pasangan image aktif yang valid.")
    core_image = next((item.get("image") for item in core_containers if item.get("name") == "core"), None)
    worker_image = next((item.get("image") for item in worker_containers if item.get("name") == "worker"), None)
    revision = core.get("revision")
    if core.get("name") != config["core_app"] or worker.get("name") != config["worker_job"]:
        raise ReleaseError("Resource Azure aktif tidak cocok dengan environment deployment.")
    if not all(isinstance(value, str) and value for value in (core_image, worker_image, revision)):
        raise ReleaseError("Azure belum memiliki pasangan image dan revision aktif yang lengkap.")
    return {"core_image": core_image, "worker_image": worker_image, "core_revision": revision}
