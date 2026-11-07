"""Adapter PostgreSQL asinkron untuk pengaturan pengguna."""

from __future__ import annotations

import json
from datetime import time
from typing import Any
from uuid import UUID

from contracts.api.v1 import UserSettings, UserSettingsPatch
from contracts.report_formats import (
    PIPELINE_VERSION_SOURCE_READTHROUGH,
    SUPPORTED_PIPELINE_VERSIONS,
)
from core_service.domain.identifier import parse_uuid
from core_service.domain.settings_repository import ConflictError, SettingsRepository
from core_service.infrastructure.configuration_runtime import MAX_REPORTS, MIN_REPORTS
from core_service.infrastructure.daily_schedule_coordinator import sync_user_schedules
from contracts.arxiv_count_scheduling import lock_arxiv_count_scope


DEFAULT_TIMEZONE = "Asia/Jakarta"
DEFAULT_FETCH_TIME = "08:00"
DEFAULT_NOTIFICATION_TIME = "09:00"
DEFAULT_REMINDER_TIME = "10:00"
DEFAULT_CATEGORY = "machine-learning"
DEFAULT_PIPELINE_VERSION = PIPELINE_VERSION_SOURCE_READTHROUGH


def _parse_hhmm(value: str, field_name: str) -> time:
    """Mengubah waktu HH:MM menjadi objek waktu yang tervalidasi."""
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must use HH:MM")
    normalized = value.strip()
    try:
        hour_text, minute_text = normalized.split(":", 1)
        parsed = time(hour=int(hour_text), minute=int(minute_text))
    except (AttributeError, ValueError) as exc:
        raise ValueError(f"{field_name} must use HH:MM") from exc
    if parsed.strftime("%H:%M") != normalized:
        raise ValueError(f"{field_name} must use HH:MM")
    return parsed


def _format_time(value: Any) -> str:
    """Memformat waktu database ke representasi HH:MM untuk kontrak API."""
    if isinstance(value, time):
        return value.strftime("%H:%M")
    text = str(value).strip()
    if len(text) >= 5 and text[2] == ":":
        return text[:5]
    return text


def _json_object(value: Any) -> dict[str, Any] | None:
    """Mengurai nilai JSON konfigurasi menjadi objek pemetaan."""
    if value is None:
        return None
    if isinstance(value, str):
        value = json.loads(value)
    if not isinstance(value, dict):
        raise ValueError("settings JSON fields must be objects")
    return dict(value)


def _validated_generation_config(value: Any) -> dict[str, Any] | None:
    """Memvalidasi nilai generation_config, format laporan, dan batas jumlah report."""

    config = _json_object(value)
    if config is None:
        return None
    version = config.get("default_pipeline_version")
    if version is not None and (
        not isinstance(version, str) or version not in SUPPORTED_PIPELINE_VERSIONS
    ):
        raise ValueError("generation_config.default_pipeline_version is not supported")
    selected = config.get("default_format")
    if selected is not None:
        if not isinstance(selected, dict) or set(selected) != {"kind", "format_id"} or selected.get("kind") != "custom":
            raise ValueError("generation_config.default_format is invalid")
        if not isinstance(selected["format_id"], str):
            raise ValueError("generation_config.default_format.format_id must be a UUID")
        selected["format_id"] = str(UUID(selected["format_id"]))
    minimum = config.get("min_reports", MIN_REPORTS)
    maximum = config.get("max_reports", MAX_REPORTS)
    if (
        isinstance(minimum, bool)
        or isinstance(maximum, bool)
        or not isinstance(minimum, int)
        or not isinstance(maximum, int)
        or not MIN_REPORTS <= minimum <= maximum <= MAX_REPORTS
    ):
        raise ValueError("generation_config must satisfy 1 <= min_reports <= max_reports <= 4")
    return config


def _with_default_pipeline_version(
    config: dict[str, Any] | None, fallback: str
) -> dict[str, Any] | None:
    """Menambahkan format default bila belum tercatat pada baris lama."""

    if config is None:
        return None
    resolved = dict(config)
    resolved.setdefault("default_pipeline_version", fallback)
    return resolved


def _default_settings() -> UserSettings:
    """Membangun pengaturan awal pengguna berdasarkan nilai default kontrak."""
    return UserSettings(
        timezone=DEFAULT_TIMEZONE,
        fetch_time=DEFAULT_FETCH_TIME,
        notification_time=DEFAULT_NOTIFICATION_TIME,
        reminder_time=DEFAULT_REMINDER_TIME,
        generation_config={
            "category": DEFAULT_CATEGORY,
            "min_reports": 1,
            "max_reports": 4,
            "default_pipeline_version": DEFAULT_PIPELINE_VERSION,
        },
        personalization_config={"training_help": False},
        version=1,
    )


def _settings_from_row(row: Any) -> UserSettings:
    """Memetakan baris pengaturan PostgreSQL ke model respons pengguna."""
    return UserSettings(
        timezone=str(row["timezone"]),
        fetch_time=_format_time(row["fetch_time"]),
        notification_time=_format_time(row["notification_time"]),
        reminder_time=_format_time(row["reminder_time"]),
        generation_config=_with_default_pipeline_version(
            _validated_generation_config(row["generation_config"]),
            DEFAULT_PIPELINE_VERSION,
        ),
        personalization_config=_json_object(row["personalization_config"]),
        version=int(row["version"]),
    )


class AsyncpgSettingsRepository(SettingsRepository):
    """Persist settings with tenant/user scope and optimistic concurrency."""

    _SELECT = """
        SELECT timezone, fetch_time, notification_time,
               reminder_time, generation_config, personalization_config, version
        FROM user_settings
        WHERE tenant_id = $1 AND user_id = $2
    """

    def __init__(self, pool: Any) -> None:
        """Mengikat pool untuk operasi AsyncpgSettingsRepository."""
        self._pool = pool

    async def get_settings(self, tenant_id: str, user_id: str) -> UserSettings:
        """Mengambil pengaturan pengguna dari database, mengembalikan default bila kosong."""
        row = await self._pool.fetchrow(
            self._SELECT,
            parse_uuid(tenant_id, error_message="tenant_id must be a UUID"),
            parse_uuid(user_id, error_message="user_id must be a UUID"),
        )
        return _default_settings() if row is None else _settings_from_row(row)

    async def update_settings(
        self, tenant_id: str, user_id: str, patch: UserSettingsPatch
    ) -> UserSettings:
        """Memperbarui pengaturan pengguna secara parsial di database."""
        tenant_uuid = parse_uuid(tenant_id, error_message="tenant_id must be a UUID")
        user_uuid = parse_uuid(user_id, error_message="user_id must be a UUID")

        async with self._pool.acquire() as conn:
            async with conn.transaction():
                # Semua patch mengambil lock scope sebelum lock baris agar urutannya tidak terbalik.
                await lock_arxiv_count_scope(conn, tenant_uuid, user_uuid)
                # Materialize version-1 defaults before locking. The unique
                # constraint makes the first write safe under a race.
                await conn.execute(
                    """
                    INSERT INTO user_settings
                        (id, tenant_id, user_id, timezone, fetch_time,
                         notification_time, reminder_time, generation_config,
                         personalization_config, version)
                    VALUES (gen_random_uuid(), $1, $2, $3, $4, $5, $6, $7::jsonb, $8::jsonb, 1)
                    ON CONFLICT (tenant_id, user_id) DO NOTHING
                    """,
                    tenant_uuid,
                    user_uuid,
                    DEFAULT_TIMEZONE,
                    _parse_hhmm(DEFAULT_FETCH_TIME, "fetch_time"),
                    _parse_hhmm(DEFAULT_NOTIFICATION_TIME, "notification_time"),
                    _parse_hhmm(DEFAULT_REMINDER_TIME, "reminder_time"),
                    json.dumps({"category": DEFAULT_CATEGORY, "min_reports": 1, "max_reports": 4, "default_pipeline_version": DEFAULT_PIPELINE_VERSION}),
                    json.dumps({"training_help": False}),
                )
                row = await conn.fetchrow(
                    f"{self._SELECT} FOR UPDATE", tenant_uuid, user_uuid
                )
                if row is None:
                    raise RuntimeError("user settings row could not be materialized")

                current = _settings_from_row(row)
                if (
                    patch.base_version is not None
                    and patch.base_version != current.version
                ):
                    raise ConflictError()

                patch_generation = _validated_generation_config(patch.generation_config)
                if patch_generation is None:
                    next_generation = current.generation_config
                else:
                    # Format default dipertahankan bila patch lama belum mengirim key ini.
                    current_version = (current.generation_config or {}).get(
                        "default_pipeline_version", DEFAULT_PIPELINE_VERSION
                    )
                    patch_generation.setdefault("default_pipeline_version", current_version)
                    if "default_format" not in patch_generation:
                        patch_generation["default_format"] = (current.generation_config or {}).get("default_format")
                    selected = patch_generation.get("default_format")
                    if selected:
                        from persistence.report_admission import lock_report_account
                        from persistence.report_format_selection import resolve_report_format
                        await lock_report_account(conn, tenant_uuid, user_uuid)
                        try:
                            await resolve_report_format(conn, tenant_uuid, user_uuid, format_id=UUID(selected["format_id"]))
                        except LookupError as error:
                            raise ValueError("The selected default format is unavailable") from error
                    next_generation = patch_generation

                next_settings = UserSettings(
                    timezone=patch.timezone or current.timezone,
                    fetch_time=patch.fetch_time or current.fetch_time,
                    notification_time=patch.notification_time
                    or current.notification_time,
                    reminder_time=patch.reminder_time or current.reminder_time,
                    generation_config=next_generation,
                    personalization_config=(
                        patch.personalization_config
                        if patch.personalization_config is not None
                        else current.personalization_config
                    ),
                    version=current.version + 1,
                )
                if next_settings.model_dump(exclude={"version"}) == current.model_dump(exclude={"version"}):
                    return current
                fetch_time = _parse_hhmm(next_settings.fetch_time, "fetch_time")
                notification_time = _parse_hhmm(
                    next_settings.notification_time, "notification_time"
                )
                reminder_time = _parse_hhmm(next_settings.reminder_time, "reminder_time")
                updated = await conn.fetchrow(
                    """
                    UPDATE user_settings
                    SET timezone = $1,
                        fetch_time = $2,
                        notification_time = $3,
                        reminder_time = $4,
                        generation_config = $5::jsonb,
                        personalization_config = $6::jsonb,
                        updated_at = now(),
                        version = $7
                    WHERE tenant_id = $8 AND user_id = $9
                    RETURNING timezone, fetch_time, notification_time, reminder_time,
                              generation_config, personalization_config, version
                    """,
                    next_settings.timezone,
                    fetch_time,
                    notification_time,
                    reminder_time,
                    json.dumps(next_settings.generation_config)
                    if next_settings.generation_config is not None
                    else None,
                    json.dumps(next_settings.personalization_config)
                    if next_settings.personalization_config is not None
                    else None,
                    next_settings.version,
                    tenant_uuid,
                    user_uuid,
                )
                if updated is None:
                    raise RuntimeError("user settings update was not persisted")
                await sync_user_schedules(conn, tenant_uuid, user_uuid)
                return _settings_from_row(updated)


__all__ = [
    "AsyncpgSettingsRepository",
    "DEFAULT_CATEGORY",
    "DEFAULT_FETCH_TIME",
    "DEFAULT_NOTIFICATION_TIME",
    "DEFAULT_PIPELINE_VERSION",
    "DEFAULT_TIMEZONE",
]
