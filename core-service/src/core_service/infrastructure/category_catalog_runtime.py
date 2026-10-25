"""Katalog dinamis arXiv dan seleksi subkategori sistem per pengguna."""

from __future__ import annotations

import asyncio
import html as html_module
import json
import re
import time
import urllib.request
from typing import Any
from uuid import UUID, uuid4

from contracts.arxiv import (
    ARXIV_TAXONOMY,
    ArxivCategoryGroup,
    ArxivSubcategory,
    resolve_catalog_entry,
    resolve_catalog_key,
)
from contracts.arxiv_catalog import resolve_category_metadata
from core_service.domain.identifier import parse_uuid
from core_service.domain.job_queue_enqueue import enqueue_job
from contracts.arxiv_count_scheduling import lock_arxiv_count_scope, sync_arxiv_count_schedule


CATALOG_URL = "https://arxiv.org/category_taxonomy"
CATALOG_CACHE_TTL_SECONDS = 6 * 60 * 60
CATALOG_FETCH_TIMEOUT_SECONDS = 8
MAX_ACTIVE_SUBCATEGORIES = 10
_GROUP_SPLIT = re.compile(r'<h2 class="accordion-head" id="accordion-head-grp_([A-Za-z0-9_-]+)">')
_GROUP_NAME = re.compile(r'<span class="accordion-caret" aria-hidden="true"></span>\s*([^<]+?)\s*</button>')
_SUBCATEGORY = re.compile(r"<h4>([A-Za-z0-9.-]+)\s*<span>\(([^)]*)\)</span></h4>")

_CATALOG_CACHE: tuple[float, tuple[ArxivCategoryGroup, ...], str] | None = None


def parse_taxonomy_html(payload: str) -> tuple[ArxivCategoryGroup, ...]:
    """Mengurai halaman taxonomy arXiv menjadi kategori induk dan subkategorinya."""

    parts = _GROUP_SPLIT.split(payload)
    groups: list[ArxivCategoryGroup] = []
    for index in range(1, len(parts) - 1, 2):
        group_key = parts[index].strip().casefold()
        body = parts[index + 1]
        name_match = _GROUP_NAME.search(body)
        group_name = html_module.unescape(name_match.group(1)).strip() if name_match else group_key
        subcategories = tuple(
            ArxivSubcategory(
                key=resolve_catalog_key(code) or code.casefold().replace(".", "-"),
                name=html_module.unescape(display).strip(),
                arxiv_category=code,
                parent=group_key,
            )
            for code, display in _SUBCATEGORY.findall(body)
            if display.strip()
        )
        if subcategories:
            groups.append(ArxivCategoryGroup(group_key, group_name, subcategories))
    return tuple(groups)


def _fetch_taxonomy_html(url: str) -> str:
    """Mengambil halaman taxonomy resmi arXiv dengan batas waktu singkat."""

    request = urllib.request.Request(
        url, headers={"User-Agent": "cortex-research/2.0 (+category-catalog)"}
    )
    with urllib.request.urlopen(request, timeout=CATALOG_FETCH_TIMEOUT_SECONDS) as response:
        return response.read(4_000_000).decode("utf-8", errors="replace")


async def load_arxiv_catalog(*, force_refresh: bool = False) -> tuple[tuple[ArxivCategoryGroup, ...], str]:
    """Memuat katalog dinamis dengan cache TTL dan fallback taksonomi kurasi."""

    global _CATALOG_CACHE
    now = time.monotonic()
    if (
        not force_refresh
        and _CATALOG_CACHE is not None
        and now - _CATALOG_CACHE[0] < CATALOG_CACHE_TTL_SECONDS
    ):
        return _CATALOG_CACHE[1], _CATALOG_CACHE[2]
    try:
        payload = await asyncio.to_thread(_fetch_taxonomy_html, CATALOG_URL)
        groups = parse_taxonomy_html(payload)
    except Exception:
        groups = ()
    if groups:
        _CATALOG_CACHE = (now, groups, "arxiv_live")
        return groups, "arxiv_live"
    _CATALOG_CACHE = (now, ARXIV_TAXONOMY, "curated")
    return ARXIV_TAXONOMY, "curated"


def reset_arxiv_catalog_cache() -> None:
    """Mengosongkan cache katalog agar pengujian dapat memaksa pengambilan ulang."""

    global _CATALOG_CACHE
    _CATALOG_CACHE = None


class CategoryCatalogMixin:
    """Operasi seleksi subkategori sistem dan migrasi kategori lama per pengguna."""

    _pool: Any

    async def replace_selection(self, tenant_id: str, user_id: str, subcategory_keys: list[str]) -> None:
        """Mengganti seluruh slot aktif dengan pilihan subkategori sistem maksimum sepuluh."""

        tenant = parse_uuid(tenant_id, error_message="tenant_id must be a UUID")
        user = parse_uuid(user_id, error_message="user_id must be a UUID")
        groups, _ = await load_arxiv_catalog()
        entries: list[tuple[str, str, str]] = []
        seen: set[str] = set()
        for value in subcategory_keys:
            entry = resolve_catalog_entry(value, groups)
            if entry is None:
                raise ValueError(f"unknown system subcategory: {value}")
            if entry[0] in seen:
                raise ValueError(f"duplicate system subcategory: {value}")
            seen.add(entry[0])
            entries.append(entry)
        if not entries:
            raise ValueError("at least one system subcategory is required")
        if len(entries) > MAX_ACTIVE_SUBCATEGORIES:
            raise ValueError("at most 10 active subcategories are allowed")
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                await lock_arxiv_count_scope(connection, tenant, user)
                await connection.execute(
                    "SELECT pg_advisory_xact_lock(hashtext($1 || ':' || $2))",
                    str(tenant),
                    str(user),
                )
                await self._migrate_legacy_categories(connection, tenant, user)
                # Seluruh slot dinonaktifkan lebih dulu agar peringkat baru bebas bentrok indeks unik.
                await connection.execute(
                    """UPDATE topic_slots
                       SET is_active=false, temporary_pin=false, updated_at=now(), version=version+1
                       WHERE tenant_id=$1 AND user_id=$2 AND is_active=true""",
                    tenant,
                    user,
                )
                for rank, entry in enumerate(entries, start=1):
                    category_id = await self._ensure_system_category(connection, tenant, user, entry)
                    await self._upsert_active_slot(connection, tenant, user, category_id, rank)
                await sync_arxiv_count_schedule(connection, tenant, user, enqueue=enqueue_job)

    async def migrate_legacy_categories(self, tenant_id: str, user_id: str) -> dict[str, int]:
        """Memetakan kategori bebas lama ke sistem dan mengarsipkan yang tak terpetakan."""

        tenant = parse_uuid(tenant_id, error_message="tenant_id must be a UUID")
        user = parse_uuid(user_id, error_message="user_id must be a UUID")
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                return await self._migrate_legacy_categories(connection, tenant, user)

    async def _migrate_legacy_categories(self, connection: Any, tenant: UUID, user: UUID) -> dict[str, int]:
        """Menjalankan migrasi kategori lama tanpa membuka transaksi baru."""

        rows = await connection.fetch(
            """SELECT id, name, description FROM categories
               WHERE tenant_id=$1 AND user_id=$2 AND archived_at IS NULL
               ORDER BY created_at, id
               FOR UPDATE""",
            tenant,
            user,
        )
        migrated = 0
        archived = 0
        for row in rows:
            category_id = UUID(str(row["id"]))
            legacy_name = str(row["name"])
            entry = resolve_category_metadata(legacy_name, row["description"])
            if entry is None:
                await self._archive_legacy_category(connection, tenant, user, category_id, legacy_name)
                archived += 1
                continue
            key, name, code = entry
            canonical_exists = await connection.fetchval(
                """SELECT EXISTS(
                       SELECT 1 FROM categories
                       WHERE tenant_id=$1 AND user_id=$2 AND lower(name)=lower($3)
                         AND archived_at IS NULL AND id<>$4)""",
                tenant,
                user,
                name,
                category_id,
            )
            if canonical_exists:
                await self._archive_legacy_category(connection, tenant, user, category_id, legacy_name)
                archived += 1
                continue
            updated = await connection.execute(
                """UPDATE categories
                   SET name=$1, description=$2, is_locked=true, updated_at=now(), version=version+1
                   WHERE id=$3 AND tenant_id=$4 AND user_id=$5
                     AND (lower(name)<>lower($1) OR is_locked=false OR description IS DISTINCT FROM $2)""",
                name,
                f"system:{key}:{code}",
                category_id,
                tenant,
                user,
            )
            if updated.endswith("1"):
                migrated += 1
                await self._audit_category(
                    connection,
                    tenant,
                    user,
                    "category_legacy_migrated",
                    category_id,
                    {"legacy_name": legacy_name, "system_key": key, "system_code": code},
                )
        return {"migrated": migrated, "archived": archived}

    async def _ensure_system_category(
        self, connection: Any, tenant: UUID, user: UUID, entry: tuple[str, str, str]
    ) -> UUID:
        """Membuat atau mengaktifkan kembali kategori sistem untuk satu subkategori."""

        key, name, code = entry
        row = await connection.fetchrow(
            """INSERT INTO categories(id,tenant_id,user_id,name,description,is_locked)
               VALUES($1,$2,$3,$4,$5,true)
               ON CONFLICT (user_id, lower(name)) WHERE archived_at IS NULL
               DO UPDATE SET description=EXCLUDED.description, is_locked=true,
                             updated_at=now(), version=categories.version+1
               WHERE categories.tenant_id=EXCLUDED.tenant_id
               RETURNING id""",
            uuid4(),
            tenant,
            user,
            name,
            f"system:{key}:{code}",
        )
        if row is None:
            raise ValueError(f"system category conflicts with another tenant row: {name}")
        return UUID(str(row["id"]))

    async def _upsert_active_slot(
        self, connection: Any, tenant: UUID, user: UUID, category_id: UUID, rank: int
    ) -> None:
        """Mengaktifkan slot pada peringkat tertentu tanpa kehilangan pointer historis."""

        slot = await connection.fetchrow(
            """SELECT id FROM topic_slots
               WHERE tenant_id=$1 AND user_id=$2 AND category_id=$3
               ORDER BY version DESC, id
               LIMIT 1
               FOR UPDATE""",
            tenant,
            user,
            category_id,
        )
        if slot is None:
            await connection.execute(
                """INSERT INTO topic_slots(id,tenant_id,user_id,category_id,rank,is_active,temporary_pin)
                   VALUES($1,$2,$3,$4,$5,true,false)""",
                uuid4(),
                tenant,
                user,
                category_id,
                rank,
            )
            return
        await connection.execute(
            """UPDATE topic_slots
               SET rank=$1, is_active=true, temporary_pin=false, updated_at=now(), version=version+1
               WHERE id=$2 AND tenant_id=$3 AND user_id=$4""",
            rank,
            slot["id"],
            tenant,
            user,
        )

    async def _archive_legacy_category(
        self, connection: Any, tenant: UUID, user: UUID, category_id: UUID, legacy_name: str
    ) -> None:
        """Mengarsipkan kategori tanpa padanan sistem beserta audit dan slotnya."""

        await connection.execute(
            """UPDATE categories
               SET archived_at=now(), updated_at=now(), version=version+1
               WHERE id=$1 AND tenant_id=$2 AND user_id=$3""",
            category_id,
            tenant,
            user,
        )
        await connection.execute(
            """UPDATE topic_slots
               SET is_active=false, updated_at=now(), version=version+1
               WHERE tenant_id=$1 AND user_id=$2 AND category_id=$3 AND is_active=true""",
            tenant,
            user,
            category_id,
        )
        await self._audit_category(
            connection,
            tenant,
            user,
            "category_legacy_archived",
            category_id,
            {"legacy_name": legacy_name},
        )

    @staticmethod
    async def _audit_category(
        connection: Any,
        tenant: UUID,
        user: UUID,
        event_type: str,
        category_id: UUID,
        metadata: dict[str, Any],
    ) -> None:
        """Mencatat jejak audit migrasi kategori tanpa menyentuh data sensitif."""

        reason = (
            "kategori lama dipetakan ke taksonomi sistem"
            if event_type == "category_legacy_migrated"
            else "kategori lama tanpa padanan sistem diarsipkan"
        )
        await connection.execute(
            """INSERT INTO audit_log(id,tenant_id,user_id,event_type,entity_type,entity_id,reason,metadata)
               VALUES($1,$2,$3,$4,'category',$5,$6,$7::jsonb)""",
            uuid4(),
            tenant,
            user,
            event_type,
            str(category_id),
            reason,
            json.dumps(metadata),
        )
