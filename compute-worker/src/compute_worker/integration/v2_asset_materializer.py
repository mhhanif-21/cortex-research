"""Materialisasi aset gambar yang disetujui normalizer ke penyimpanan privat."""

from __future__ import annotations

import asyncio
import hashlib
import re
from collections.abc import Callable
from urllib.error import HTTPError, URLError

from compute_worker.domain.private_artifact import PrivateArtifactError, PrivateArtifactStore
from compute_worker.service.html_paper_normalizer import NormalizedPaper
from compute_worker.integration.controlled_image_fetch import ControlledImageFetcher
from compute_worker.service.bounded_execution import run_blocking


DEFAULT_ASSET_TIMEOUT_SECONDS = 15.0
DEFAULT_ASSET_MAX_BYTES = 4 * 1024 * 1024
_SAFE_DIGEST = re.compile(r"^[0-9a-f]{64}$")


class ControlledAssetMaterializer:
    """Mengambil hanya aset gambar host sama yang disetujui normalizer."""

    def __init__(
        self,
        store: PrivateArtifactStore,
        *,
        timeout_seconds: float = DEFAULT_ASSET_TIMEOUT_SECONDS,
        max_bytes: int = DEFAULT_ASSET_MAX_BYTES,
        opener: Callable[..., object] | None = None,
    ) -> None:
        """Mengikat store, timeout_seconds, max_bytes, opener untuk operasi ControlledAssetMaterializer."""
        if timeout_seconds <= 0:
            raise ValueError("asset timeout must be positive")
        if max_bytes < 1024:
            raise ValueError("asset max bytes must be at least 1024")
        self._store = store
        self._timeout_seconds = timeout_seconds
        self._max_bytes = max_bytes
        self._opener = opener

    async def materialize(self, paper: NormalizedPaper) -> dict[str, str]:
        """Mengembalikan path aset lokal; gambar opsional yang gagal diabaikan."""

        candidates: list[tuple[object, str]] = []
        for visual in paper.visual_manifest:
            if visual.kind != "figure":
                continue
            asset_url = next(
                (
                    asset.asset_url
                    for asset in visual.assets
                    if asset.status == "approved" and asset.asset_url
                ),
                None,
            )
            if asset_url is not None:
                candidates.append((visual, asset_url))

        semaphore = asyncio.Semaphore(4)
        fetched = await asyncio.gather(
            *(
                self._fetch_candidate(semaphore, asset_url, paper.source_url)
                for _, asset_url in candidates
            )
        )

        controlled: dict[str, str] = {}
        source_digest = paper.source_hash.removeprefix("sha256:")
        if not _SAFE_DIGEST.fullmatch(source_digest):
            source_digest = hashlib.sha256(paper.source_hash.encode()).hexdigest()

        for (visual, _), item in zip(candidates, fetched):
            if item is None:
                continue
            payload, content_type = item
            asset_digest = hashlib.sha256(payload).hexdigest()
            key = f"assets/{source_digest}/{asset_digest}"
            try:
                self._store.put_immutable(
                    key=key,
                    payload=payload,
                    content_type=content_type,
                    metadata={
                        "pipeline_version": paper.pipeline_version,
                        "source_hash": paper.source_hash,
                        "visual_id_hash": hashlib.sha256(visual.visual_id.encode()).hexdigest(),
                    },
                )
            except PrivateArtifactError:
                continue
            # Endpoint aset Core akan menyelesaikan objek privat ini pada runtime
            # produksi. URL sumber mentah tidak pernah masuk ke HTML laporan.
            controlled[visual.visual_id] = f"/assets/{source_digest}/{asset_digest}"
        return controlled

    async def _fetch_candidate(
        self,
        semaphore: asyncio.Semaphore,
        asset_url: str,
        source_url: str,
    ) -> tuple[bytes, str] | None:
        """Mengambil satu gambar secara paralel berbatas tanpa menggagalkan batch."""
        async with semaphore:
            try:
                return await run_blocking(self._fetch, asset_url, source_url)
            except (HTTPError, OSError, URLError, TimeoutError, ValueError, PrivateArtifactError):
                return None

    def _fetch(self, asset_url: str, source_url: str) -> tuple[bytes, str]:
        """Menggunakan pengambil raster terlindungi yang sama dengan loader produksi."""
        return ControlledImageFetcher(
            timeout_seconds=self._timeout_seconds, max_bytes=self._max_bytes, opener=self._opener
        ).fetch(asset_url, source_url)
