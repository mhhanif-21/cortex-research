"""Penyimpanan binding runtime per aplikasi dan per konteks request."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar, Token
from typing import Any, Iterator, Mapping


_active_bindings: ContextVar[Mapping[str, Any] | None] = ContextVar(
    "core_runtime_bindings", default=None
)
_binding_capture: ContextVar[dict[str, Any] | None] = ContextVar(
    "core_runtime_binding_capture", default=None
)
_legacy_bindings: dict[str, Any] = {}


@contextmanager
def capture_runtime_bindings() -> Iterator[dict[str, Any]]:
    """Menangkap adapter yang dibuat startup tanpa mengubah binding global."""

    bindings: dict[str, Any] = {}
    token = _binding_capture.set(bindings)
    try:
        yield bindings
    finally:
        _binding_capture.reset(token)


def bind_runtime_context(bindings: Mapping[str, Any] | None) -> Token:
    """Mengikat map runtime aplikasi selama satu konteks request."""

    return _active_bindings.set(bindings)


def reset_runtime_context(token: Token) -> None:
    """Memulihkan konteks runtime sebelumnya setelah request selesai."""

    _active_bindings.reset(token)


def set_runtime_binding(name: str, value: Any) -> bool:
    """Menyimpan binding ke capture startup dan melaporkan apakah tertangkap."""

    capture = _binding_capture.get()
    if capture is None:
        _legacy_bindings[name] = value
        return False
    capture[name] = value
    return True


def legacy_runtime_bindings() -> dict[str, Any]:
    """Menyalin binding DI lokal lama untuk menanamkannya ke app saat startup."""

    return dict(_legacy_bindings)


def get_runtime_binding(name: str, fallback: Any) -> Any:
    """Mengambil binding app-scoped dengan fallback DI kompatibel untuk test."""

    bindings = _active_bindings.get()
    if bindings is not None:
        return bindings.get(name)
    return fallback


def runtime_binding_configured(name: str, fallback: Any) -> bool:
    """Memeriksa binding aktif tanpa membaca binding dari aplikasi lain."""

    bindings = _binding_capture.get()
    if bindings is not None:
        return bindings.get(name) is not None
    active = _active_bindings.get()
    if active is not None:
        return active.get(name) is not None
    return fallback is not None
