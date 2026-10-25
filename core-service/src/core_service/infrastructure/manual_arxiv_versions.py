"""Riwayat versi arXiv langsung untuk pratinjau input manual."""

from __future__ import annotations

import asyncio
import re
import time
import urllib.request
from collections import OrderedDict

_VERSION_HISTORY_TTL_SECONDS = 3600.0
_ARXIV_ABS_VERSION_LINK = re.compile(r'href="(?:https?://arxiv\.org)?/abs/(\d{4}\.\d{4,5})v(\d+)"')
_VERSION_HISTORY_CAPACITY = 256
_VERSION_HISTORY_CACHE: OrderedDict[str, tuple[float, tuple[str, ...]]] = OrderedDict()
_VERSION_HISTORY_INFLIGHT: dict[tuple[asyncio.AbstractEventLoop, str], asyncio.Task] = {}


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
    """Mengambil versi melalui cache LRU/TTL dan satu lookup aktif per identifier pada loop."""
    now = time.monotonic()
    for key, (stored_at, _) in list(_VERSION_HISTORY_CACHE.items()):
        if now - stored_at >= _VERSION_HISTORY_TTL_SECONDS:
            _VERSION_HISTORY_CACHE.pop(key, None)
    cached = _VERSION_HISTORY_CACHE.get(identifier)
    if cached:
        _VERSION_HISTORY_CACHE.move_to_end(identifier)
        return cached[1]
    key = (asyncio.get_running_loop(), identifier)
    task = _VERSION_HISTORY_INFLIGHT.get(key)
    if task is None:
        task = asyncio.create_task(_load_version_history(identifier))
        _VERSION_HISTORY_INFLIGHT[key] = task
        task.add_done_callback(lambda _done: _VERSION_HISTORY_INFLIGHT.pop(key, None))
    # Cancellation satu pemanggil tidak membatalkan lookup yang masih dibutuhkan pemanggil lain.
    return await asyncio.shield(task)


async def _load_version_history(identifier: str) -> tuple[str, ...]:
    """Menyimpan hanya respons upstream sukses lalu menggusur entri LRU yang berlebih."""
    try:
        versions = await asyncio.to_thread(_fetch_live_version_history, identifier)
    except Exception:
        versions = ()
    if versions:
        _VERSION_HISTORY_CACHE[identifier] = (time.monotonic(), versions)
        _VERSION_HISTORY_CACHE.move_to_end(identifier)
        while len(_VERSION_HISTORY_CACHE) > _VERSION_HISTORY_CAPACITY:
            _VERSION_HISTORY_CACHE.popitem(last=False)
    return versions


__all__ = ["_live_version_history"]
