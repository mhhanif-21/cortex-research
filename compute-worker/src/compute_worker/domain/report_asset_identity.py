"""Stable identities for private report visuals.

The Worker and Core share these deterministic values so rendered HTML can refer
to a Core endpoint before the report transaction publishes its asset manifest.
"""

from __future__ import annotations

from uuid import UUID, uuid5


_REPORT_NAMESPACE = UUID("4f5c9ce4-5b9d-5a90-8c6a-8462859fb72a")
_ASSET_NAMESPACE = UUID("f1c92103-69ef-5b2a-beb4-890a0be6f74d")


def report_id_for_job(job_id: UUID) -> UUID:
    """Return the immutable report identity for one idempotent queue job."""

    return uuid5(_REPORT_NAMESPACE, str(job_id))


def asset_id_for_visual(report_id: UUID, visual_id: str, asset_hash: str) -> UUID:
    """Bind a logical asset ID to exactly one report visual and byte hash."""

    return uuid5(_ASSET_NAMESPACE, f"{report_id}:{visual_id}:{asset_hash}")


def core_asset_path(report_id: UUID, asset_id: UUID) -> str:
    """Return the only relative URL accepted by the safe report renderer."""

    return f"/v1/reports/{report_id}/assets/{asset_id}"


def storage_object_key(
    *, tenant_id: UUID, user_id: UUID, report_id: UUID, asset_id: UUID, asset_hash: str
) -> str:
    """Build a private, immutable, hash-addressed Storage object key."""

    digest = asset_hash.removeprefix("sha256:")
    return (
        f"tenants/{tenant_id}/users/{user_id}/reports/{report_id}/assets/"
        f"{asset_id}-{digest}.jpg"
    )


__all__ = ["asset_id_for_visual", "core_asset_path", "report_id_for_job", "storage_object_key"]
