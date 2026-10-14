"""Membangun pasangan image release dengan cache dan waktu eksekusi yang terukur."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from time import monotonic
from typing import Callable

from release_manifest import ReleaseError


REPOSITORIES = {
    "core": ("core-service", "core-service/Dockerfile"),
    "worker": ("compute-worker", "compute-worker/Dockerfile"),
}


def build_push_pair(
    config: dict[str, str],
    release_id: str,
    registry_server: str,
    commit: str,
    run: Callable[[list[str], int], str],
    digest_lookup: Callable[[dict[str, str], str, str], str],
) -> dict[str, str]:
    """Membangun dan mendorong kedua image paralel lalu mengembalikan digest immutable."""
    started = monotonic()
    print("[release-build] phase=build-push services=core,worker concurrency=2", flush=True)
    references: dict[str, str] = {}
    digests: dict[str, str] = {}

    def build_one(service: str, repository: str, dockerfile: str) -> tuple[str, str, str]:
        """Membangun lalu mendorong satu image dan mencatat waktu tanpa membuka log mentah."""
        image_tag = f"{registry_server}/{repository}:{release_id}"
        service_started = monotonic()
        print(f"[release-build] service={service} phase=build", flush=True)
        try:
            run([
                "docker", "build", "--rm", "--build-arg", f"VCS_REF={commit}",
                "--target", "runtime", "-t", image_tag, "-f", dockerfile, ".",
            ], 600)
            print(f"[release-build] service={service} phase=push", flush=True)
            run(["docker", "push", image_tag], 600)
            image_digest = digest_lookup(config, repository, release_id)
        except Exception as exc:
            raise ReleaseError(f"Build/push image {service} gagal; keluaran mentah disembunyikan.") from exc
        elapsed = monotonic() - service_started
        print(f"[release-build] service={service} phase=complete elapsed={elapsed:.1f}s", flush=True)
        return service, f"{registry_server}/{repository}@{image_digest}", image_digest

    try:
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="release-image") as executor:
            futures = {
                executor.submit(build_one, service, repository, dockerfile): service
                for service, (repository, dockerfile) in REPOSITORIES.items()
            }
            for future in as_completed(futures):
                service, image, image_digest = future.result()
                references[service] = image
                digests[service] = image_digest
    except ReleaseError:
        raise
    except Exception as exc:
        service = next(iter(futures.values()), "unknown")
        raise ReleaseError(f"Build/push image {service} gagal; keluaran mentah disembunyikan.") from exc
    elapsed = monotonic() - started
    print(f"[release-build] phase=complete elapsed={elapsed:.1f}s", flush=True)
    return {"registry_server": registry_server, "images": references, "digests": digests}
