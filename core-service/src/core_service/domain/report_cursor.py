"""Stable keyset cursor codec for the report library listing."""

from __future__ import annotations

import base64
import binascii
import json
from datetime import datetime, timezone
from uuid import UUID


class InvalidReportCursorError(ValueError):
    """The report list cursor is malformed or no longer valid."""


def encode_report_cursor(generated_at: datetime, report_id: UUID) -> str:
    """Encode the stable `(generated_at, id)` keyset position."""

    payload = json.dumps(
        {
            "v": 1,
            "generated_at": generated_at.astimezone(timezone.utc).isoformat(),
            "id": str(report_id),
        },
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def decode_report_cursor(value: str | None) -> tuple[datetime, UUID] | None:
    """Decode and validate a report list cursor without accepting SQL fragments."""

    if value is None:
        return None
    if not value or len(value) > 512:
        raise InvalidReportCursorError("invalid report cursor")
    try:
        padding = "=" * (-len(value) % 4)
        payload = json.loads(base64.urlsafe_b64decode((value + padding).encode("ascii")))
        if payload.get("v") != 1:
            raise ValueError("unsupported cursor version")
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
    return generated_at.astimezone(timezone.utc), report_id
