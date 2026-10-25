"""Eksekusi blocking berbatas yang mempertahankan slot sampai thread benar-benar selesai."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from threading import BoundedSemaphore

MAX_BLOCKING_TASKS = 2
_EXECUTOR = ThreadPoolExecutor(max_workers=MAX_BLOCKING_TASKS, thread_name_prefix="cortex-cpu")
_CAPACITY = BoundedSemaphore(MAX_BLOCKING_TASKS)


async def run_blocking(function, *args, **kwargs):
    """Menjalankan kerja terbatas; cancel pemanggil tidak membebaskan slot thread aktif."""
    while not _CAPACITY.acquire(blocking=False):
        await asyncio.sleep(0.01)
    try:
        future = _EXECUTOR.submit(partial(function, *args, **kwargs))
    except BaseException:
        _CAPACITY.release()
        raise
    future.add_done_callback(_release_capacity)
    return await asyncio.wrap_future(future)


def _release_capacity(future) -> None:
    """Melepas kapasitas hanya setelah operasi selesai atau benar-benar dibatalkan."""
    _CAPACITY.release()
