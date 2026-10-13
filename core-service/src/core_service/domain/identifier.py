"""Helper parsing identifier UUID dengan pesan kesalahan domain."""

from __future__ import annotations

from uuid import UUID


def parse_uuid(value: object, *, error_message: str, error_type: type[Exception] = ValueError) -> UUID:
    """Mengubah nilai menjadi UUID atau melempar error domain yang diberikan."""

    try:
        return UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise error_type(error_message) from exc
