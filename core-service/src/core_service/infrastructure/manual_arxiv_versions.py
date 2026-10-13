"""Riwayat versi arXiv langsung untuk pratinjau input manual.

Cache TTL kecil menjaga pratinjau tetap responsif sekaligus membatasi panggilan
jaringan keluar pada jalur permintaan pengguna.
"""

from __future__ import annotations

import asyncio
import re
import time
import urllib.request

_VERSION_HISTORY_TTL_SECONDS = 3600.0
_ARXIV_ABS_VERSION_LINK = re.compile(r'href="(?:https?://arxiv\.org)?/abs/(\d{4}\.\d{4,5})v(\d+)"')
_VERSION_HISTORY_CACHE: dict[str, tuple[float, tuple[str, ...]]] = {}


def _fetch_live_version_history(identifier: str) -> tuple[str, ...]:
    """Mengambil riwayat versi dari halaman abstrak arXiv secara terbatas."""

    request = urllib.request.Request(f"https://arxiv.org/abs/{identifier}", headers={"User-Agent": "cortex-research/2.0", "Accept": "text/html"})
    with urllib.request.urlopen(request, timeout=10) as response:
        if response.status != 200:
            return ()
        body = response.read(262144).decode("utf-8", errors="ignore")
    versions = sorted({int(match.group(2)) for match in _ARXIV_ABS_VERSION_LINK.finditer(body) if match.group(1) == identifier}, reverse=True)
    return tuple(f"v{value}" for value in versions)


async def _live_version_history(identifier: str) -> tuple[str, ...]:
    """Mengambil riwayat versi dengan cache TTL agar pratinjau tetap responsif."""

    cached = _VERSION_HISTORY_CACHE.get(identifier)
    now = time.monotonic()
    if cached and now - cached[0] < _VERSION_HISTORY_TTL_SECONDS:
        return cached[1]
    try:
        versions = await asyncio.to_thread(_fetch_live_version_history, identifier)
    except Exception:
        versions = ()
    if versions:
        _VERSION_HISTORY_CACHE[identifier] = (now, versions)
    return versions


__all__ = ["_live_version_history"]
