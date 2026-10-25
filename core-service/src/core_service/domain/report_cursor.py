"""Codec kursor keyset stabil untuk daftar pustaka laporan."""

from __future__ import annotations

import base64
import binascii
import json
from datetime import datetime, timezone
from uuid import UUID


class InvalidReportCursorError(ValueError):
    """The report list cursor is malformed or no longer valid."""


def encode_report_cursor(
    generated_at: datetime, report_id: UUID, *, sort: str = "newest",
    rating: int = 0, context: str | None = None,
) -> str:
    """Menyimpan posisi keyset beserta mode urutan dan konteks filter akun."""

    payload = json.dumps(
        {
            "v": 2,
            "sort": sort,
            "rating": rating,
            "context": context,
            "generated_at": generated_at.astimezone(timezone.utc).isoformat(),
            "id": str(report_id),
        },
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def decode_report_cursor(
    value: str | None, *, sort: str = "newest", context: str | None = None,
) -> tuple[datetime, UUID, int] | None:
    """Memvalidasi cursor agar tidak dipakai untuk urutan, filter, atau akun lain."""

    if value is None:
        return None
    if not value or len(value) > 512:
        raise InvalidReportCursorError("invalid report cursor")
    try:
        padding = "=" * (-len(value) % 4)
        payload = json.loads(base64.urlsafe_b64decode((value + padding).encode("ascii")))
        if payload.get("v") != 2 or payload.get("sort") != sort or payload.get("context") != context:
            raise ValueError("unsupported cursor version")
        rating = payload["rating"]
        if type(rating) is not int or not 0 <= rating <= 10:
            raise ValueError("invalid rating position")
        generated_at = datetime.fromisoformat(str(payload["generated_at"]))
        if generated_at.tzinfo is None:
            raise ValueError("cursor timestamp must include timezone")
        report_id = UUID(str(payload["id"]))
    except (
        AttributeError,
        binascii.Error,
        UnicodeError,
        TypeError,
        ValueError,
        KeyError,
        json.JSONDecodeError,
    ) as exc:
        raise InvalidReportCursorError("invalid report cursor") from exc
    return generated_at.astimezone(timezone.utc), report_id, rating
