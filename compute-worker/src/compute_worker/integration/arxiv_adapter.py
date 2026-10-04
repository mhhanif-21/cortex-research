"""Fasad adapter REST/XML Arxiv live untuk batas penerimaan.

Adapter hanya untuk Arxiv, memakai endpoint HTTPS allowlist, melakukan GET
terbatas dengan retry, dan mengubah hanya entri Atom tervalidasi menjadi kandidat.
"""

from __future__ import annotations

import asyncio
import threading
import time
from datetime import datetime, timezone
from random import uniform
from typing import Callable

from compute_worker.domain.arxiv import (
    ArxivFetchInput,
    ArxivMalformedDataError,
    ArxivPort,
    ArxivRateLimitError,
    ArxivTimeoutError,
    ArxivUpstreamError,
    RawCandidate,
    SearchInput,
    SearchOutput,
    SourceArtifact,
)
from compute_worker.domain.private_artifact import PrivateArtifactStore
from compute_worker.integration.arxiv_adapter_artifacts import ArxivArtifactMixin
from compute_worker.integration.arxiv_adapter_fetch import ArxivFetchMixin
from compute_worker.integration.arxiv_adapter_search import ArxivSearchMixin
from compute_worker.integration.arxiv_adapter_support import (
    ALLOWED_ARXIV_HOSTS,
    ARXIV_NAMESPACE,
    ARTIFACT_VERSION,
    ATOM_NAMESPACE,
    DEFAULT_ARXIV_API_URL,
    DEFAULT_MAX_PDF_BYTES,
    DEFAULT_MAX_TEXT_CHARACTERS,
    DEFAULT_USER_AGENT,
    EXTRACTOR_VERSION,
    MAX_METADATA_BYTES,
    MAX_RESULTS,
    _ARXIV_ID_ONLY_PATTERN,
    _ARXIV_ID_PATTERN,
    _AllowlistedRedirectHandler,
    _default_opener,
    _is_allowlisted_https_url,
)
from compute_worker.integration.arxiv_adapter_transport import ArxivTransportMixin
from compute_worker.integration.private_artifact_store import FilesystemPrivateArtifactStore


class ArxivLiveAdapter(
    ArxivArtifactMixin,
    ArxivFetchMixin,
    ArxivSearchMixin,
    ArxivTransportMixin,
    ArxivPort,
):
    """Mengambil dan mem-parsing hasil pencarian Arxiv nyata melalui port bertipe."""

    def __init__(
        self,
        *,
        api_url: str = DEFAULT_ARXIV_API_URL,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout_seconds: float = 10.0,
        max_retries: int = 1,
        min_request_interval_seconds: float = 3.0,
        opener: Callable | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        jitter: Callable[[float, float], float] = uniform,
        max_pdf_bytes: int = DEFAULT_MAX_PDF_BYTES,
        max_text_characters: int = DEFAULT_MAX_TEXT_CHARACTERS,
        artifact_store: PrivateArtifactStore | None = None,
    ) -> None:
        if not _is_allowlisted_https_url(api_url):
            raise ValueError("Arxiv API URL must use an allowlisted HTTPS host")
        if timeout_seconds <= 0 or max_retries < 0 or min_request_interval_seconds < 0:
            raise ValueError("timeout, retries, and rate interval must be non-negative bounds")
        if not user_agent.strip():
            raise ValueError("user_agent is required")
        if max_pdf_bytes <= 0 or max_text_characters <= 0:
            raise ValueError("PDF and text size limits must be positive")

        self._api_url = api_url
        self._user_agent = user_agent
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._min_request_interval_seconds = min_request_interval_seconds
        self._custom_opener = opener is not None
        self._opener = opener or _default_opener()
        self._sleep = sleeper
        self._clock = clock
        self._jitter = jitter
        self._max_pdf_bytes = max_pdf_bytes
        self._max_text_characters = max_text_characters
        self._artifact_store = artifact_store or FilesystemPrivateArtifactStore.from_environment()
        self._rate_lock = threading.Lock()
        self._last_request_at: float | None = None

    async def search_arxiv(self, request: SearchInput) -> SearchOutput:
        """Mengeksekusi satu pencarian Arxiv terbatas tanpa memblokir event loop."""

        self._validate_request(request)
        return await asyncio.to_thread(self._search_sync, request)

    async def fetch_arxiv(self, request: ArxivFetchInput) -> SourceArtifact:
        """Mengambil satu paket sumber metadata/PDF Arxiv yang immutable."""

        self._validate_fetch_request(request)
        return await asyncio.to_thread(self._fetch_sync, request)
