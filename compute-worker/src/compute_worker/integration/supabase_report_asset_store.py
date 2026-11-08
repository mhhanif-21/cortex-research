"""Adapter Supabase Storage produksi untuk byte gambar PDF privat."""

from __future__ import annotations

import asyncio
import os
import re
from collections.abc import Callable

import httpx

from compute_worker.service.v2_report_persistence import PrivateReportAsset, V2ArtifactStateError


_BUCKET = re.compile(r"^[a-z0-9][a-z0-9-]{2,62}$")


class SupabasePrivateReportAssetStore:
    """Write/delete immutable report assets through the private Storage API."""

    def __init__(
        self,
        *,
        base_url: str,
        service_key: str,
        bucket: str,
        client_factory: Callable[[], httpx.AsyncClient] | None = None,
    ) -> None:
        """Mengikat base_url, service_key, bucket, client_factory untuk operasi SupabasePrivateReportAssetStore."""
        if not base_url.startswith("https://") or not service_key.strip() or not _BUCKET.fullmatch(bucket):
            raise V2ArtifactStateError("private Supabase Storage configuration is invalid")
        self._base_url = base_url.rstrip("/")
        self._service_key = service_key
        self._bucket = bucket
        self._client_factory = client_factory or (lambda: httpx.AsyncClient(timeout=20.0))

    @classmethod
    def from_environment(cls) -> "SupabasePrivateReportAssetStore":
        """Build only when production Storage configuration is complete."""

        return cls(
            base_url=os.getenv("SUPABASE_URL", "").strip(),
            service_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip(),
            bucket=os.getenv("SUPABASE_REPORT_ASSET_BUCKET", "private-report-assets").strip(),
        )

    async def put_assets(self, assets: tuple[PrivateReportAsset, ...]) -> None:
        """Upload each verified immutable object; conflict means an idempotent retry."""
        if not assets:
            return
        for asset in assets:
            asset.validate()
        semaphore = asyncio.Semaphore(4)
        async with self._client_factory() as client:
            await asyncio.gather(
                *(self._put_one(client, semaphore, asset) for asset in assets)
            )

    async def _put_one(
        self,
        client: httpx.AsyncClient,
        semaphore: asyncio.Semaphore,
        asset: PrivateReportAsset,
    ) -> None:
        """Mengunggah satu objek gambar privat dengan batas konkurensi terukur."""
        async with semaphore:
            response = await client.post(
                f"{self._base_url}/storage/v1/object/{self._bucket}/{asset.object_key}",
                content=asset.payload,
                headers={
                    "Authorization": f"Bearer {self._service_key}",
                    "apikey": self._service_key,
                    "Content-Type": asset.content_type,
                    "x-upsert": "false",
                },
            )
            if response.status_code not in {200, 201, 409}:
                raise V2ArtifactStateError("private asset upload did not succeed")

    async def delete_assets(self, assets: tuple[PrivateReportAsset, ...]) -> None:
        """Delete only deterministic keys from a failed, uncommitted publication."""
        if not assets:
            return
        semaphore = asyncio.Semaphore(4)
        async with self._client_factory() as client:
            await asyncio.gather(
                *(self._delete_one(client, semaphore, asset) for asset in assets)
            )

    async def _delete_one(
        self,
        client: httpx.AsyncClient,
        semaphore: asyncio.Semaphore,
        asset: PrivateReportAsset,
    ) -> None:
        """Menghapus satu objek gambar privat secara paralel saat kompensasi."""
        async with semaphore:
            response = await client.delete(
                f"{self._base_url}/storage/v1/object/{self._bucket}/{asset.object_key}",
                headers={"Authorization": f"Bearer {self._service_key}", "apikey": self._service_key},
            )
            if response.status_code not in {200, 204, 404}:
                raise V2ArtifactStateError("private asset cleanup did not succeed")


__all__ = ["SupabasePrivateReportAssetStore"]
