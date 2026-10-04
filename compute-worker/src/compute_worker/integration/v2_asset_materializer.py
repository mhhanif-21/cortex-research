"""Materialisasi aset gambar yang disetujui normalizer ke penyimpanan privat."""

from __future__ import annotations

import asyncio
import hashlib
import re
from collections.abc import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

from compute_worker.domain.private_artifact import PrivateArtifactError, PrivateArtifactStore
from compute_worker.service.html_paper_normalizer import NormalizedPaper


DEFAULT_ASSET_TIMEOUT_SECONDS = 15.0
DEFAULT_ASSET_MAX_BYTES = 4 * 1024 * 1024
_ALLOWED_ASSET_TYPES = frozenset(
    {
        "image/gif",
        "image/jpeg",
        "image/png",
        "image/svg+xml",
        "image/webp",
    }
)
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
        if timeout_seconds <= 0:
            raise ValueError("asset timeout must be positive")
        if max_bytes < 1024:
            raise ValueError("asset max bytes must be at least 1024")
        self._store = store
        self._timeout_seconds = timeout_seconds
        self._max_bytes = max_bytes
        self._opener = opener or build_opener().open

    async def materialize(self, paper: NormalizedPaper) -> dict[str, str]:
        """Mengembalikan path aset lokal; gambar opsional yang gagal diabaikan."""

        controlled: dict[str, str] = {}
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
            if asset_url is None:
                continue
            try:
                payload, content_type = await asyncio.to_thread(
                    self._fetch, asset_url, paper.source_url
                )
            except (HTTPError, OSError, URLError, TimeoutError, ValueError, PrivateArtifactError):
                # UC-004/A2 mengizinkan laporan tanpa gambar yang tidak dapat
                # diekstraksi dengan aman. Manifest sumber tetap privat.
                continue
            asset_digest = hashlib.sha256(payload).hexdigest()
            source_digest = paper.source_hash.removeprefix("sha256:")
            if not _SAFE_DIGEST.fullmatch(source_digest):
                source_digest = hashlib.sha256(paper.source_hash.encode()).hexdigest()
            key = f"assets/{source_digest}/{asset_digest}"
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
            # Endpoint aset Core akan menyelesaikan objek privat ini pada runtime
            # produksi. URL sumber mentah tidak pernah masuk ke HTML laporan.
            controlled[visual.visual_id] = f"/assets/{source_digest}/{asset_digest}"
        return controlled

    def _fetch(self, asset_url: str, source_url: str) -> tuple[bytes, str]:
        self._validate_asset_url(asset_url, source_url)
        response = self._opener(
            Request(
                asset_url,
                headers={"Accept": "image/*", "User-Agent": "cortex-research/2.0"},
                method="GET",
            ),
            timeout=self._timeout_seconds,
        )
        with response:
            status = int(getattr(response, "status", 200) or 200)
            if status != 200:
                raise OSError("asset request did not succeed")
            headers = getattr(response, "headers", None)
            get_header = getattr(headers, "get", None)
            raw_content_type = str(get_header("Content-Type", "") if callable(get_header) else "")
            content_type = raw_content_type.split(";", 1)[0].strip().lower()
            if content_type not in _ALLOWED_ASSET_TYPES:
                raise ValueError("asset content type is not allowed")
            raw_length = str(get_header("Content-Length", "") if callable(get_header) else "")
            if raw_length and int(raw_length) > self._max_bytes:
                raise ValueError("asset is too large")
            read = getattr(response, "read", None)
            if not callable(read):
                raise ValueError("asset response is invalid")
            chunks: list[bytes] = []
            total = 0
            while total <= self._max_bytes:
                chunk = read(min(64 * 1024, self._max_bytes + 1 - total))
                if not chunk:
                    break
                if not isinstance(chunk, bytes):
                    raise ValueError("asset response is invalid")
                chunks.append(chunk)
                total += len(chunk)
                if total > self._max_bytes:
                    raise ValueError("asset is too large")
            payload = b"".join(chunks)
            if not payload:
                raise ValueError("asset is empty")
            return payload, content_type

    @staticmethod
    def _validate_asset_url(asset_url: str, source_url: str) -> None:
        asset = urlsplit(asset_url)
        source = urlsplit(source_url)
        if (
            asset.scheme != "https"
            or asset.username is not None
            or asset.password is not None
            or asset.port not in (None, 443)
            or not asset.hostname
            or asset.hostname.casefold() != (source.hostname or "").casefold()
        ):
            raise ValueError("asset URL is outside the normalized source host")
