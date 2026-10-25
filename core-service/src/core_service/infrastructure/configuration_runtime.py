"""Runtime PostgreSQL aman tenant untuk konfigurasi pengaturan."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from core_service.domain.identifier import parse_uuid
from core_service.infrastructure.runtime_bindings import get_runtime_binding, set_runtime_binding
from core_service.infrastructure.category_catalog_runtime import CategoryCatalogMixin


MAX_TOPICS = 30
ACTIVE_TOPIC_SLOTS = 10
MAX_TOPIC_PLANS = 7
MIN_REPORTS = 1
MAX_REPORTS = 4


class ConfigurationConflictError(ValueError):
    """Raised when a bounded configuration mutation conflicts."""


def _uuid(value: str | UUID) -> UUID:
    """Mengubah identifier scope konfigurasi menjadi UUID tervalidasi."""

    return parse_uuid(value, error_message="tenant, user, and category identifiers must be UUIDs")


def _generation_config(value: dict[str, Any] | None, *, strict: bool = True) -> dict[str, int]:
    """Memvalidasi batas minimum dan maksimum laporan pada konfigurasi generasi."""
    if isinstance(value, str):
        value = json.loads(value)
    value = value or {"min_reports": MIN_REPORTS, "max_reports": MAX_REPORTS}
    allowed_keys = (
        {"min_reports", "max_reports"}
        if strict
        else {"category", "min_reports", "max_reports", "default_pipeline_version"}
    )
    if set(value).difference(allowed_keys):
        raise ValueError("generation config contains unsupported keys")
    minimum, maximum = value.get("min_reports", MIN_REPORTS), value.get("max_reports", MAX_REPORTS)
    if (
        not isinstance(minimum, int)
        or not isinstance(maximum, int)
        or not MIN_REPORTS <= minimum <= maximum <= MAX_REPORTS
    ):
        raise ValueError("generation config must satisfy 1 <= min_reports <= max_reports <= 4")
    return {"min_reports": minimum, "max_reports": maximum}


class AsyncpgConfigurationRepository(CategoryCatalogMixin):
    """Persist goals, categories, ranks, pins and date-bounded plans."""

    def __init__(self, pool: Any) -> None:
        """Mengikat pool untuk operasi AsyncpgConfigurationRepository."""
        self._pool = pool

    async def get_configuration(self, tenant_id: str, user_id: str) -> dict[str, Any]:
        """Read the complete durable settings projection for one authenticated scope."""

        tenant, user = _uuid(tenant_id), _uuid(user_id)
        async with self._pool.acquire() as connection:
            goal = await connection.fetchval(
                """SELECT goal_text FROM research_goals
                   WHERE tenant_id=$1 AND user_id=$2 AND effective_to IS NULL
                   ORDER BY effective_from DESC LIMIT 1""",
                tenant,
                user,
            )
            categories = await connection.fetch(
                """SELECT id, name, description, is_locked, archived_at, version
                   FROM categories WHERE tenant_id=$1 AND user_id=$2
                   ORDER BY lower(name), id""",
                tenant,
                user,
            )
            slots = await connection.fetch(
                """SELECT category_id, rank, is_active, temporary_pin
                   FROM topic_slots WHERE tenant_id=$1 AND user_id=$2
                   ORDER BY rank""",
                tenant,
                user,
            )
            plans = await connection.fetch(
                """SELECT p.id, p.start_date, p.end_date, p.status, p.generation_config,
                          COALESCE(
                            array_agg(i.category_id ORDER BY i.rank)
                            FILTER (WHERE i.category_id IS NOT NULL),
                            ARRAY[]::uuid[]
                          ) AS category_ids
                   FROM topic_plans p
                   LEFT JOIN topic_plan_items i ON i.plan_id=p.id
                     AND i.tenant_id=p.tenant_id AND i.user_id=p.user_id
                   WHERE p.tenant_id=$1 AND p.user_id=$2
                   GROUP BY p.id, p.start_date, p.end_date, p.status, p.generation_config
                   ORDER BY p.start_date, p.id""",
                tenant,
                user,
            )
        return {
            "tenant_id": str(tenant),
            "user_id": str(user),
            "current_goal": str(goal) if goal is not None else None,
            "categories": [
                {
                    "id": str(row["id"]),
                    "name": str(row["name"]),
                    "description": str(row["description"]) if row["description"] is not None else None,
                    "is_locked": bool(row["is_locked"]),
                    "archived": row["archived_at"] is not None,
                    "version": int(row["version"]),
                }
                for row in categories
            ],
            "topic_slots": [
                {
                    "category_id": str(row["category_id"]),
                    "rank": int(row["rank"]),
                    "is_active": bool(row["is_active"]),
                    "temporary_pin": bool(row["temporary_pin"]),
                }
                for row in slots
            ],
            "plans": [
                {
                    "id": str(row["id"]),
                    "start_date": row["start_date"],
                    "end_date": row["end_date"],
                    "status": str(row["status"]),
                    "category_ids": [str(category_id) for category_id in row["category_ids"]],
                    "generation_config": _generation_config(row["generation_config"]),
                }
                for row in plans
            ],
            "limits": {
                "max_topics": MAX_TOPICS,
                "active_topic_slots": ACTIVE_TOPIC_SLOTS,
                "max_plans": MAX_TOPIC_PLANS,
                "min_reports": MIN_REPORTS,
                "max_reports": MAX_REPORTS,
            },
        }

    async def create_category(
        self, tenant_id: str, user_id: str, name: str, description: str | None
    ) -> dict[str, Any]:
        """Create a user-owned category; duplicate active names fail closed."""

        normalized_name = name.strip()
        normalized_description = description.strip() if description else None
        if not normalized_name:
            raise ValueError("category name is required")
        tenant, user = _uuid(tenant_id), _uuid(user_id)
        async with self._pool.acquire() as connection:
            row = await connection.fetchrow(
                """INSERT INTO categories(id, tenant_id, user_id, name, description)
                   VALUES($1,$2,$3,$4,$5)
                   ON CONFLICT DO NOTHING
                   RETURNING id, name, description, is_locked, archived_at, version""",
                uuid4(),
                tenant,
                user,
                normalized_name,
                normalized_description,
            )
        if row is None:
            raise ValueError("an active category with this name already exists")
        return {
            "id": str(row["id"]),
            "name": str(row["name"]),
            "description": str(row["description"]) if row["description"] is not None else None,
            "is_locked": bool(row["is_locked"]),
            "archived": row["archived_at"] is not None,
            "version": int(row["version"]),
        }

    async def replace_goal(self, tenant_id: str, user_id: str, text: str, now: datetime | None = None) -> str:
        """Mengganti teks goal riset pengguna pada penyimpanan konfigurasi."""
        normalized = text.strip()
        if not normalized:
            raise ValueError("goal text is required")
        now = now or datetime.now(timezone.utc)
        tenant, user = _uuid(tenant_id), _uuid(user_id)
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                old = await connection.fetchrow(
                    "SELECT id, version, goal_text FROM research_goals WHERE tenant_id=$1 AND user_id=$2 AND effective_to IS NULL FOR UPDATE",
                    tenant, user,
                )
                if old and old["goal_text"] == normalized:
                    return str(old["id"])
                if old:
                    await connection.execute("UPDATE research_goals SET effective_to=$1, updated_at=$1 WHERE id=$2", now, old["id"])
                goal_id = uuid4()
                await connection.execute(
                    "INSERT INTO research_goals(id,tenant_id,user_id,goal_text,effective_from,version) VALUES($1,$2,$3,$4,$5,$6)",
                    goal_id, tenant, user, normalized, now, (old["version"] + 1 if old else 1),
                )
                return str(goal_id)

    async def set_category_state(self, tenant_id: str, user_id: str, category_id: str, *, locked: bool | None = None, archived: bool | None = None) -> None:
        """Memperbarui status penguncian atau pengarsipan kategori."""
        if locked is None and archived is None:
            raise ValueError("a category state change is required")
        tenant, user, category = _uuid(tenant_id), _uuid(user_id), _uuid(category_id)
        assignments: list[str] = []
        arguments: list[Any] = []
        if locked is not None:
            arguments.append(locked)
            assignments.append(f"is_locked=${len(arguments)}")
        if archived is not None:
            assignments.append("archived_at=now()" if archived else "archived_at=NULL")
        arguments.extend([tenant, user, category])
        result = await self._pool.execute(
            f"UPDATE categories SET {', '.join(assignments)}, updated_at=now() WHERE tenant_id=${len(arguments)-2} AND user_id=${len(arguments)-1} AND id=${len(arguments)}",
            *arguments,
        )
        if result == "UPDATE 0":
            raise LookupError("category is unavailable")

    async def replace_topics(self, tenant_id: str, user_id: str, category_ids: list[str]) -> None:
        """Mengganti daftar topik kategori pengguna pada penyimpanan konfigurasi."""
        if not 1 <= len(category_ids) <= MAX_TOPICS or len(set(category_ids)) != len(category_ids):
            raise ValueError("topics must contain 1..30 unique categories")
        tenant, user = _uuid(tenant_id), _uuid(user_id)
        categories = [_uuid(category_id) for category_id in category_ids]
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                valid = await connection.fetchval(
                    "SELECT count(*) FROM categories WHERE tenant_id=$1 AND user_id=$2 AND archived_at IS NULL AND id=ANY($3::uuid[])",
                    tenant, user, categories,
                )
                if valid != len(categories):
                    raise ValueError("topic category is unavailable")
                await connection.execute("DELETE FROM topic_slots WHERE tenant_id=$1 AND user_id=$2", tenant, user)
                await connection.executemany(
                    "INSERT INTO topic_slots(id,tenant_id,user_id,category_id,rank,is_active,temporary_pin) VALUES($1,$2,$3,$4,$5,$6,false)",
                    [
                        (uuid4(), tenant, user, category, rank, rank <= ACTIVE_TOPIC_SLOTS)
                        for rank, category in enumerate(categories, 1)
                    ],
                )

    async def pin(self, tenant_id: str, user_id: str, category_id: str) -> None:
        """Activate one rank 11+ category and displace the base rank-ten slot."""
        tenant, user, category = _uuid(tenant_id), _uuid(user_id), _uuid(category_id)
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                slot = await connection.fetchrow(
                    "SELECT id, rank FROM topic_slots WHERE tenant_id=$1 AND user_id=$2 AND category_id=$3 FOR UPDATE", tenant, user, category,
                )
                if slot is None or slot["rank"] <= ACTIVE_TOPIC_SLOTS:
                    raise ValueError("only rank 11+ can be pinned")
                await connection.execute(
                    "UPDATE topic_slots SET is_active=(rank < $3), temporary_pin=false WHERE tenant_id=$1 AND user_id=$2",
                    tenant,
                    user,
                    ACTIVE_TOPIC_SLOTS,
                )
                await connection.execute("UPDATE topic_slots SET is_active=true, temporary_pin=true WHERE id=$1", slot["id"])

    async def create_plan(self, tenant_id: str, user_id: str, start: date, end: date, category_ids: list[str], generation_config: dict[str, Any] | None = None) -> str:
        """Membuat rencana topik baru pada penyimpanan konfigurasi asyncpg."""
        if start > end:
            raise ValueError("plan start date must not be after end date")
        if not 1 <= len(category_ids) <= MAX_TOPICS or len(set(category_ids)) != len(category_ids):
            raise ValueError("plan topics must contain 1..30 unique categories")
        tenant, user = _uuid(tenant_id), _uuid(user_id)
        categories, config = [_uuid(category_id) for category_id in category_ids], _generation_config(generation_config)
        async with self._pool.acquire() as connection:
            async with connection.transaction():
                await connection.execute(
                    "SELECT pg_advisory_xact_lock(hashtext($1 || ':' || $2))",
                    str(tenant),
                    str(user),
                )
                valid = await connection.fetchval(
                    "SELECT count(*) FROM categories WHERE tenant_id=$1 AND user_id=$2 AND archived_at IS NULL AND id=ANY($3::uuid[])",
                    tenant, user, categories,
                )
                if valid != len(categories):
                    raise ValueError("plan category is unavailable")
                if await connection.fetchval("SELECT count(*) FROM topic_plans WHERE tenant_id=$1 AND user_id=$2", tenant, user) >= MAX_TOPIC_PLANS:
                    raise ConfigurationConflictError("maximum 7 plans")
                overlap = await connection.fetchval(
                    "SELECT EXISTS(SELECT 1 FROM topic_plans WHERE tenant_id=$1 AND user_id=$2 AND start_date <= $4 AND end_date >= $3)",
                    tenant, user, start, end,
                )
                if overlap:
                    raise ConfigurationConflictError("plan dates overlap")
                plan_id = uuid4()
                await connection.execute(
                    "INSERT INTO topic_plans(id,tenant_id,user_id,start_date,end_date,status,generation_config) VALUES($1,$2,$3,$4,$5,'scheduled',$6::jsonb)",
                    plan_id, tenant, user, start, end, json.dumps(config),
                )
                await connection.executemany(
                    "INSERT INTO topic_plan_items(id,tenant_id,user_id,plan_id,category_id,rank) VALUES($1,$2,$3,$4,$5,$6)",
                    [(uuid4(), tenant, user, plan_id, category, rank) for rank, category in enumerate(categories, 1)],
                )
                return str(plan_id)

    async def effective_topics(self, tenant_id: str, user_id: str, local_date: date) -> dict[str, Any]:
        """Resolve a date-effective plan without changing the saved base ranks."""
        tenant, user = _uuid(tenant_id), _uuid(user_id)
        plan = await self._pool.fetchrow(
            "SELECT id, generation_config FROM topic_plans WHERE tenant_id=$1 AND user_id=$2 AND start_date <= $3 AND end_date >= $3 ORDER BY start_date DESC LIMIT 1",
            tenant, user, local_date,
        )
        if plan:
            rows = await self._pool.fetch(
                "SELECT category_id FROM topic_plan_items WHERE tenant_id=$1 AND user_id=$2 AND plan_id=$3 ORDER BY rank", tenant, user, plan["id"],
            )
            return {"source": "plan", "plan_id": str(plan["id"]), "categories": [str(row["category_id"]) for row in rows], "generation_config": _generation_config(plan["generation_config"])}
        rows = await self._pool.fetch(
            "SELECT category_id FROM topic_slots WHERE tenant_id=$1 AND user_id=$2 AND is_active=true ORDER BY rank", tenant, user,
        )
        settings = await self._pool.fetchval(
            "SELECT generation_config FROM user_settings WHERE tenant_id=$1 AND user_id=$2", tenant, user,
        )
        return {"source": "default", "plan_id": None, "categories": [str(row["category_id"]) for row in rows], "generation_config": _generation_config(settings, strict=False)}


_configuration_repo: AsyncpgConfigurationRepository | None = None


def set_configuration_repo(repo: AsyncpgConfigurationRepository | None) -> None:
    """Menetapkan repository konfigurasi yang aktif."""
    global _configuration_repo
    if set_runtime_binding("configuration_repo", repo):
        return
    _configuration_repo = repo


def get_configuration_repo() -> AsyncpgConfigurationRepository:
    """Mengambil repository konfigurasi yang aktif."""
    repository = get_runtime_binding("configuration_repo", _configuration_repo)
    if repository is None:
        raise RuntimeError("ConfigurationRepository not configured")
    return repository
